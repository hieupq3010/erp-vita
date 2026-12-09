# ruff: noqa: E501
"""Dịch vụ Sổ quỹ (ORM Frappe). Logic nghiệp vụ nằm ở domain/; ở đây chỉ nạp/ghi + audit + khóa dòng."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import bank, cash_import, payos
from ..domain import cashbook as cb
from ..domain import shift as sh

M = "mod_treasury"
ENTRY = "Vita Cash Entry"
BOOK = "Vita Cashbook"
SHIFT = "Vita Warehouse Cash Shift"
D = Decimal


def _secret(env: str) -> str:
    """Secret chỉ đọc từ ENV (hoặc frappe.conf), không bao giờ từ request."""
    return os.environ.get(env) or str(frappe.conf.get(env.lower()) or "")


def _load_book(code: str, *, for_update: bool = False) -> cb.Book:
    if not frappe.db.exists(BOOK, code):
        raise NotFoundError("cashbook")
    doc = (
        frappe.get_doc(BOOK, code, for_update=for_update)
        if for_update
        else frappe.get_doc(BOOK, code)
    )
    rows = frappe.get_all(
        ENTRY, filters={"book": code},
        fields=["name", "direction", "amount", "kind", "ref", "voided"], order_by="creation asc",
    )  # fmt: skip
    book = cb.open_book(code, D(str(doc.opening_balance)), allow_negative=bool(doc.allow_negative))
    for r in rows:
        if r.voided:
            continue  # dòng đã hủy không tác động số dư
        book = cb.post(book, cb.Entry(r.name, r.direction, D(str(r.amount)), r.kind, r.ref or ""))
    return book


def book_summary(code: str) -> dict[str, Any]:
    check(M, "read")
    b = _load_book(code)
    cb.assert_book(b)
    return {
        "code": b.code, "opening_balance": str(b.opening_balance), "total_in": str(b.total_in),
        "total_out": str(b.total_out), "ending_balance": str(b.ending_balance),
    }  # fmt: skip


def record_entry(
    book: str, direction: str, amount: str, kind: str, ref: str, idem: str
) -> dict[str, Any]:
    check(M, "create")
    if direction not in ("IN", "OUT"):
        raise InvalidArgumentError("direction")
    current = _load_book(book, for_update=True)
    entry = cb.Entry(idem, direction, D(amount), kind, ref)  # type: ignore[arg-type]
    new = cb.post(current, entry)
    if new is not current:
        frappe.get_doc({
            "doctype": ENTRY, "name": idem, "book": book, "direction": direction,
            "amount": amount, "kind": kind, "ref": ref, "idempotency_key": idem,
        }).insert()  # fmt: skip
        write_audit(ENTRY, idem, "record", {"book": book, "amount": amount, "direction": direction})
    return {"ending_balance": str(new.ending_balance), "duplicate": new is current}


def void_entry(book: str, entry: str, reason: str) -> dict[str, Any]:
    check(M, "cancel")
    if not reason.strip():
        raise InvalidArgumentError("reason required")
    new = cb.void(_load_book(book, for_update=True), entry)
    frappe.db.set_value(ENTRY, entry, "voided", 1)
    write_audit(ENTRY, entry, "void", {"reason": reason})
    return {"ending_balance": str(new.ending_balance)}


def simulate_entry(book: str, direction: str, amount: str) -> dict[str, Any]:
    """Không ghi DB."""
    check(M, "read")
    e = cb.Entry("simulate", direction, D(amount), cb.PAYMENT)  # type: ignore[arg-type]
    return {"ending_balance": str(cb.simulate_post(_load_book(book), e))}


def import_preview(kind: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    check(M, "read")
    existing = frozenset(
        r.idempotency_key
        for r in frappe.get_all(ENTRY, fields=["idempotency_key"])
        if r.idempotency_key
    )
    p = cash_import.preview(kind, rows, existing)  # type: ignore[arg-type]
    return {
        "ok": p.ok, "errors": p.errors, "duplicates": p.duplicates,
        "rows": [{"line": r.line, "status": r.status, "errors": list(r.errors), "key": r.key} for r in p.rows],
    }  # fmt: skip


def import_commit(book: str, kind: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    check(M, "create")
    existing = frozenset(
        r.idempotency_key
        for r in frappe.get_all(ENTRY, fields=["idempotency_key"])
        if r.idempotency_key
    )
    p = cash_import.preview(kind, rows, existing)  # type: ignore[arg-type]
    written = 0
    for r in cash_import.rows_to_write(p):
        direction = "IN" if kind == "RECEIPT" else "OUT"
        record_entry(
            book,
            direction,
            str(r.amount),
            cb.CASH_RECEIPT if kind == "RECEIPT" else cb.PAYMENT,
            "import",
            r.key,
        )
        written += 1
    return {"written": written, "skipped_duplicates": p.duplicates, "errors": p.errors}


def payos_webhook(body: dict[str, Any]) -> dict[str, Any]:
    """Guest được phép gọi: bảo vệ duy nhất là chữ ký HMAC. Sai chữ ký -> SignatureError (400)."""
    key = _secret("VITA_PAYOS_CHECKSUM_KEY")
    known = frozenset(
        int(r.order_code)
        for r in frappe.get_all(ENTRY, filters={"kind": "PAYOS_PENDING"}, fields=["order_code"])
        if r.order_code
    )
    seen = frozenset(r.name for r in frappe.get_all(ENTRY, fields=["name"]))
    res = payos.process_webhook(body, key, known, seen)
    if res.action == payos.RECORD:
        frappe.logger().info("payos webhook %s", payos.redact(body))
        record_entry(_default_book(), "IN", str(res.amount), cb.BANK_CREDIT, res.txn, res.txn)
    return {"result": res.action.lower()}


def bank_webhook(raw_body: bytes, signature: str | None) -> dict[str, Any]:
    bank.verify_body_signature(raw_body, signature, _secret("VITA_BANK_HMAC_SECRET"))
    txn = bank.parse_bank_body(raw_body)
    seen = frozenset(r.name for r in frappe.get_all(ENTRY, fields=["name"]))
    if not bank.accept_incoming(txn, seen):
        return {"result": "ignored"}
    record_entry(
        _default_book(), "IN", str(txn.amount), cb.BANK_CREDIT, txn.content[:140], txn.txn_id
    )
    return {"result": "recorded", "pay_code": bank.extract_pay_code(txn.content)}


def _default_book() -> str:
    code = str(frappe.conf.get("vita_treasury_bank_book") or "")
    if not code:
        raise InvalidArgumentError("vita_treasury_bank_book not configured")
    return code


# --- Quỹ tiền kho theo ca ---------------------------------------------------------------------


def _shift(name: str) -> sh.Shift:
    doc = frappe.get_doc(SHIFT, name)
    moves = tuple(
        sh.Movement(m.name, m.kind, D(str(m.amount))) for m in (doc.get("movements") or [])
    )
    return sh.Shift(
        name, doc.warehouse, doc.keeper, D(str(doc.opening_cash)), moves,
        D(str(doc.keeper_ship_advance or 0)), doc.status,
        None if doc.counted_cash is None else D(str(doc.counted_cash)),
        None if doc.variance is None else D(str(doc.variance)), doc.variance_approver, doc.variance_reason or "",
    )  # fmt: skip


def shift_open(warehouse: str, opening_cash: str) -> dict[str, Any]:
    check(M, "create")
    s = sh.open_shift(
        frappe.generate_hash(length=10), warehouse, frappe.session.user, D(opening_cash)
    )
    frappe.get_doc({
        "doctype": SHIFT, "name": s.id, "warehouse": warehouse, "keeper": s.keeper,
        "opening_cash": opening_cash, "status": s.status,
    }).insert()  # fmt: skip
    write_audit(SHIFT, s.id, "open", {"opening_cash": opening_cash})
    return {"name": s.id}


def shift_close(name: str, counted_cash: str) -> dict[str, Any]:
    check(M, "write")
    s = sh.close(_shift(name), D(counted_cash))
    frappe.db.set_value(SHIFT, name, {
        "status": s.status, "counted_cash": counted_cash, "variance": str(s.variance),
    })  # fmt: skip
    write_audit(SHIFT, name, "close", {"variance": str(s.variance), "status": s.status})
    return {"status": s.status, "variance": str(s.variance)}


def shift_approve_variance(name: str, reason: str) -> dict[str, Any]:
    check(M, "approve")
    s = sh.approve_variance(_shift(name), frappe.session.user, reason)
    frappe.db.set_value(SHIFT, name, {
        "status": s.status, "variance_approver": s.variance_approver, "variance_reason": s.variance_reason,
    })  # fmt: skip
    write_audit(SHIFT, name, "approve_variance", {"reason": reason})
    return {"status": s.status}
