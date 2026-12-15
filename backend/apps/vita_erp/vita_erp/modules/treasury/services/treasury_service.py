"""Dịch vụ Sổ quỹ (ORM Frappe). Logic nghiệp vụ nằm ở domain/; ở đây chỉ nạp/ghi + audit + khóa dòng."""

from __future__ import annotations

import base64
import binascii
import os
from datetime import datetime
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, InvariantViolation, NotFoundError
from vita_erp.vita_core.frappe_api import (
    active_employee,
    apply_data_scope,
    check,
    record_of,
    write_audit,
)
from vita_erp.vita_core.integration_runtime import load_config
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import bank, cash_import, payos, payos_api
from ..domain import cashbook as cb
from ..domain import shift as sh
from ..domain import statement_import as st
from ..domain.errors import InsufficientFundsError
from ..integrations.payos_http import PayOSClient

M = "mod_treasury"
ENTRY = "Vita Cash Entry"
BOOK = "Vita Cashbook"
BATCH = "Vita Cash Import Batch"
LINK = "Vita PayOS Link"
SHIFT = "Vita Warehouse Cash Shift"
D = Decimal


def _secret(env: str) -> str:
    """Secret chỉ đọc từ ENV (hoặc frappe.conf), không bao giờ từ request."""
    return os.environ.get(env) or str(frappe.conf.get(env.lower()) or "")


def _money(v: Any) -> Decimal:
    """Số tiền từ DB (MariaDB/Frappe v16 trả float '1300000.0') về Decimal nguyên khi tròn VND."""
    d = Decimal(str(v or 0))
    return d.quantize(Decimal(1)) if d == d.to_integral_value() else d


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
    book = cb.open_book(code, _money(doc.opening_balance), allow_negative=bool(doc.allow_negative))
    # Tiền vào trước, tiền ra sau: số dư cuối không phụ thuộc thứ tự ghi (các dòng import cùng một
    # thời điểm không có thứ tự tin cậy), và không bao giờ bị chặn oan bởi số dư âm giữa chừng.
    for r in sorted((x for x in rows if not x.voided), key=lambda x: x.direction != "IN"):
        book = cb.post(book, cb.Entry(r.name, r.direction, _money(r.amount), r.kind, r.ref or ""))
    return book


def book_summary(code: str) -> dict[str, Any]:
    check(M, "read", record_of(BOOK, code))
    b = _load_book(code)
    cb.assert_book(b)
    return {
        "code": b.code, "opening_balance": str(b.opening_balance), "total_in": str(b.total_in),
        "total_out": str(b.total_out), "ending_balance": str(b.ending_balance),
    }  # fmt: skip


def record_entry(
    book: str, direction: str, amount: str, kind: str, ref: str, idem: str
) -> dict[str, Any]:
    """Ghi tay một dòng sổ. `idem` là khoá của client: server đổi thành tên dòng có namespace theo user,
    từ chối tiền tố hệ thống; chỉ nhận loại dòng thủ công (không giả báo có ngân hàng/sao kê)."""
    check(M, "create", record_of(BOOK, book))
    if kind not in cb.MANUAL_KINDS:
        raise InvalidArgumentError("kind not allowed for manual entry")
    return _post_entry(
        book, direction, amount, kind, ref, cb.user_entry_key(idem, str(frappe.session.user))
    )


def _post_entry(
    book: str, direction: str, amount: str, kind: str, ref: str, idem: str
) -> dict[str, Any]:
    """Ghi sổ không kiểm quyền người dùng (webhook công khai đã xác thực bằng chữ ký HMAC).

    Idempotent theo `idem` (tên dòng = khoá, trùng thì bỏ qua); khoá hàng sổ trước khi tính lại số dư.
    """
    if direction not in ("IN", "OUT"):
        raise InvalidArgumentError("direction")
    current = _load_book(book, for_update=True)
    entry = cb.Entry(idem, direction, D(amount), kind, ref)  # type: ignore[arg-type]
    new = cb.post(current, entry)
    if new is not current:
        if frappe.db.exists(ENTRY, idem):  # khoá đã thuộc dòng của sổ khác: không ghi đè/đụng PK
            raise InvariantViolation(f"idempotency key already used by another cash entry: {idem}")
        frappe.get_doc({
            "doctype": ENTRY, "name": idem, "book": book, "direction": direction,
            "amount": amount, "kind": kind, "ref": ref, "idempotency_key": idem,
        }).insert(ignore_permissions=True)  # fmt: skip
        write_audit(ENTRY, idem, "record", {"book": book, "amount": amount, "direction": direction})
    return {"ending_balance": str(new.ending_balance), "duplicate": new is current}


def void_entry(book: str, entry: str, reason: str) -> dict[str, Any]:
    check(M, "cancel", record_of(BOOK, book))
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


def _cash_preview(kind: str, rows: list[dict[str, Any]]) -> cash_import.Preview:
    """Hai lượt như `_preview`: tính khoá trước, chỉ hỏi DB đúng các khoá đó (không quét cả bảng)."""
    first = cash_import.preview(kind, rows, frozenset())  # type: ignore[arg-type]
    existing = _existing_keys([r.key for r in first.rows if r.key])
    if not existing:
        return first
    return cash_import.preview(kind, rows, existing)  # type: ignore[arg-type]


def import_preview(kind: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    check(M, "read")
    p = _cash_preview(kind, rows)
    return {
        "ok": p.ok, "errors": p.errors, "duplicates": p.duplicates,
        "rows": [{"line": r.line, "status": r.status, "errors": list(r.errors), "key": r.key} for r in p.rows],
    }  # fmt: skip


def import_commit(book: str, kind: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    check(M, "create", record_of(BOOK, book))
    p = _cash_preview(kind, rows)
    written = 0
    for r in cash_import.rows_to_write(p):
        direction = "IN" if kind == "RECEIPT" else "OUT"
        # r.key là hash nội dung do server tính (không phải khoá client): ghi thẳng, quyền đã kiểm ở trên.
        _post_entry(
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
    """Guest được phép gọi: bảo vệ duy nhất là chữ ký HMAC. Sai chữ ký -> SignatureError (400).

    Thứ tự: (1) xác thực chữ ký; (2) khoá hàng lệnh thanh toán; (3) idempotency theo `txn` TRƯỚC khi
    ghi Sổ quỹ; (4) ghi sổ (assert_invariant trong `cb.post`) + đánh dấu lệnh PAID cùng giao dịch DB.
    Số tiền khác lệnh -> MISMATCH, không ghi sổ.
    """
    key = load_config("payos").get("VITA_PAYOS_CHECKSUM_KEY")
    payos.verify_webhook_signature(
        body, key
    )  # TRƯỚC mọi truy vấn DB: chữ ký sai không tốn đọc bảng
    raw_code = body["data"].get("orderCode")
    links: dict[int, Decimal] = {}
    if isinstance(raw_code, int) and not isinstance(raw_code, bool):
        row = frappe.db.get_value(LINK, {"order_code": raw_code}, ["name", "amount"], as_dict=True)
        if row:
            links[raw_code] = _money(row.amount)
    res = payos.process_webhook(body, key, frozenset(links), frozenset(), links)
    if res.action not in (payos.RECORD, payos.MISMATCH) or res.order_code is None:
        return {"result": res.action.lower()}
    frappe.logger().info("payos webhook %s", payos.redact(body))
    name = frappe.db.get_value(LINK, {"order_code": res.order_code}, "name")
    link = frappe.get_doc(LINK, name, for_update=True)
    decision = payos_api.decide_payment(
        link_status=link.status or payos_api.LINK_PENDING,
        link_paid_txn=link.paid_txn or "",
        txn=res.txn,
        link_amount=D(str(link.amount)),
        paid=res.amount,
    )
    if decision == payos.MISMATCH:
        frappe.db.set_value(
            LINK, name, {"status": payos_api.LINK_MISMATCH, "paid_amount": str(res.amount)}
        )
        write_audit(
            LINK, name, "payos_mismatch", {"expected": str(link.amount), "paid": str(res.amount)}
        )
    elif decision == payos.RECORD:
        _post_entry(
            link.book or _default_book(), "IN", str(res.amount), cb.BANK_CREDIT, res.txn, res.txn
        )
        frappe.db.set_value(
            LINK,
            name,
            {"status": payos_api.LINK_PAID, "paid_txn": res.txn, "paid_amount": str(res.amount)},
        )
        write_audit(LINK, name, "payos_paid", {"txn": res.txn, "amount": str(res.amount)})
    return {"result": decision.lower()}


def _payos_client() -> PayOSClient:
    return PayOSClient(load_config("payos"))


def payos_create_link(
    grand_total: str, advance_paid: str, ref_doctype: str, ref_name: str, book: str = ""
) -> dict[str, Any]:
    """Tạo link thanh toán QR cho chứng từ. Lưu lệnh PENDING TRƯỚC khi gọi PayOS (webhook về nhanh
    vẫn tìm thấy lệnh); lỗi PayOS -> lệnh chuyển CANCELLED, ném lỗi chuẩn (kèm ref)."""
    check(M, "create")
    if not ref_doctype.strip() or not ref_name.strip():
        raise InvalidArgumentError("ref_doctype and ref_name required")
    cfg = load_config("payos")
    client = PayOSClient(
        cfg
    )  # thiếu cấu hình -> 503 ERR_INTEGRATION_NOT_CONFIGURED (trước mọi truy cập sổ)
    target_book = book or _default_book()
    check(M, "create", record_of(BOOK, target_book))  # NotFoundError nếu sổ không tồn tại
    now_ms = int(datetime.now().timestamp() * 1000)
    req = payos.build_link_request(
        D(grand_total), D(advance_paid), ref_name, ref_name, now_ms,
        exists=lambda c: bool(frappe.db.exists(LINK, {"order_code": c})),
    )  # fmt: skip
    doc = frappe.get_doc({
        "doctype": LINK, "order_code": req.order_code, "amount": req.amount,
        "description": req.description, "status": payos_api.LINK_PENDING,
        "ref_doctype": ref_doctype, "ref_name": ref_name, "book": target_book,
        "expires_at": req.expired_at, "mode": cfg.mode,
    }).insert(ignore_permissions=True)  # fmt: skip
    try:
        link = client.create_payment_link(req)
    except Exception:
        frappe.db.set_value(LINK, doc.name, "status", payos_api.LINK_CANCELLED)
        raise
    frappe.db.set_value(
        LINK, doc.name,
        {"payment_link_id": link.payment_link_id, "checkout_url": link.checkout_url, "qr_code": link.qr_code},
    )  # fmt: skip
    write_audit(
        LINK, doc.name, "payos_create", {"order_code": req.order_code, "amount": req.amount}
    )
    return {
        "name": doc.name, "order_code": req.order_code, "amount": req.amount,
        "checkout_url": link.checkout_url, "qr_code": link.qr_code, "expires_at": req.expired_at,
    }  # fmt: skip


def payos_simulate_link(grand_total: str, advance_paid: str) -> dict[str, Any]:
    """Không ghi DB, không gọi PayOS: số tiền sẽ thu."""
    check(M, "read")
    amount = int((D(grand_total) - D(advance_paid)).quantize(D(1)))
    if amount <= 0:
        raise InvalidArgumentError("amount must be > 0")
    return {"amount": amount}


def payos_link_status(name: str) -> dict[str, Any]:
    """Trạng thái lệnh: bản ghi cục bộ + trạng thái PayOS (tra cứu trực tiếp khi còn PENDING).
    Không tự ghi sổ: sổ quỹ chỉ ghi từ webhook đã xác thực (một nguồn chân lý)."""
    if not frappe.db.exists(LINK, name):
        raise NotFoundError("payos link")
    check(M, "read", record_of(LINK, name))
    doc = frappe.get_doc(LINK, name)
    out: dict[str, Any] = {
        "name": name, "order_code": doc.order_code, "amount": str(doc.amount),
        "status": doc.status, "paid_txn": doc.paid_txn or "",
    }  # fmt: skip
    if doc.status == payos_api.LINK_PENDING:
        remote = PayOSClient(load_config("payos")).get_status(str(doc.order_code))
        out["remote_status"] = remote.status
        out["remote_amount_paid"] = remote.amount_paid
    return out


def bank_webhook(raw_body: bytes, signature: str | None) -> dict[str, Any]:
    bank.verify_body_signature(raw_body, signature, _secret("VITA_BANK_HMAC_SECRET"))
    txn = bank.parse_bank_body(raw_body)
    key = f"bank-{txn.txn_id}"
    seen = frozenset([txn.txn_id]) if frappe.db.exists(ENTRY, key) else frozenset[str]()
    if not bank.accept_incoming(txn, seen):
        return {"result": "ignored"}
    # Webhook guest đã xác thực bằng chữ ký HMAC: ghi không qua check() (Guest luôn bị từ chối ở đó).
    _post_entry(_default_book(), "IN", str(txn.amount), cb.BANK_CREDIT, txn.content[:140], key)
    return {"result": "recorded", "pay_code": bank.extract_pay_code(txn.content)}


def _default_book() -> str:
    code = str(frappe.conf.get("vita_treasury_bank_book") or "")
    if not code:
        raise InvalidArgumentError("vita_treasury_bank_book not configured")
    return code


# --- Quỹ tiền kho theo ca ---------------------------------------------------------------------


def _shift(name: str, *, lock: bool = False) -> sh.Shift:
    doc = frappe.get_doc(SHIFT, name, for_update=True) if lock else frappe.get_doc(SHIFT, name)
    moves = tuple(
        sh.Movement(m.name, m.kind, D(str(m.amount))) for m in (doc.get("movements") or [])
    )
    return sh.Shift(
        name, doc.warehouse, doc.keeper, D(str(doc.opening_cash)), moves,
        D(str(doc.keeper_ship_advance or 0)), doc.status,
        None if doc.counted_cash is None else D(str(doc.counted_cash)),
        None if doc.variance is None else D(str(doc.variance)), doc.variance_approver, doc.variance_reason or "",
    )  # fmt: skip


def _warehouse_record(warehouse: str) -> rbac.Record:
    """Phạm vi ca mới: chủ = người mở, chi nhánh = chi nhánh của kho (custom field `Warehouse.branch`)."""
    user = str(frappe.session.user)
    try:
        branch = frappe.db.get_value("Warehouse", warehouse, "branch")
    except Exception:  # kho/cột chưa có: không khớp scope BRANCH_WAREHOUSE (từ chối theo mặc định)
        branch = None
    emp = active_employee(user, ["department"])
    return rbac.Record(
        owner=user, department=getattr(emp, "department", None) if emp else None, branch=branch
    )


def shift_open(warehouse: str, opening_cash: str) -> dict[str, Any]:
    check(M, "create", _warehouse_record(warehouse))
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
    check(M, "write", record_of(SHIFT, name))
    s = sh.close(_shift(name, lock=True), D(counted_cash))
    frappe.db.set_value(SHIFT, name, {
        "status": s.status, "counted_cash": counted_cash, "variance": str(s.variance),
    })  # fmt: skip
    write_audit(SHIFT, name, "close", {"variance": str(s.variance), "status": s.status})
    return {"status": s.status, "variance": str(s.variance)}


def shift_approve_variance(name: str, reason: str) -> dict[str, Any]:
    check(M, "approve", record_of(SHIFT, name))
    s = sh.approve_variance(_shift(name, lock=True), frappe.session.user, reason)
    frappe.db.set_value(SHIFT, name, {
        "status": s.status, "variance_approver": s.variance_approver, "variance_reason": s.variance_reason,
    })  # fmt: skip
    write_audit(SHIFT, name, "approve_variance", {"reason": reason})
    return {"status": s.status}


# --- Import sao kê ngân hàng / sổ quỹ (wizard 3 bước) --------------------------------------------

MAX_B64 = 3 * 1024 * 1024  # ~2 MB tệp gốc


def book_list() -> list[dict[str, Any]]:
    """Danh sách sổ quỹ kèm số dư hiện tại (bộ chọn sổ ở màn Sổ quỹ và Import)."""
    check(M, "read")
    out: list[dict[str, Any]] = []
    books = frappe.get_all(
        BOOK, fields=["code", "kind", "branch", "department", "owner"], order_by="code asc"
    )
    for r in apply_data_scope(M, "read", [dict(x) for x in books]):
        b = _load_book(str(r["code"]))
        out.append({
            "code": r["code"], "kind": r.get("kind") or "CASH", "branch": r.get("branch") or "",
            "ending_balance": str(b.ending_balance), "entries": len(b.entries),
            "allow_negative": b.allow_negative,
        })  # fmt: skip
    return out


def book_entries(code: str, limit: int = 100) -> list[dict[str, Any]]:
    """Các dòng sổ mới nhất (ngày hạch toán rồi thời điểm ghi, giảm dần)."""
    check(M, "read", record_of(BOOK, code))
    rows = frappe.get_all(
        ENTRY, filters={"book": code},
        fields=["name", "direction", "amount", "kind", "ref", "description", "posting_date", "voided", "import_batch", "creation"],
        order_by="posting_date desc, creation desc", limit=max(1, min(int(limit), 500)),
    )  # fmt: skip
    return [
        {"id": r.name, "direction": r.direction, "amount": str(r.amount), "kind": r.kind,
         "ref": r.ref or "", "description": r.description or "",
         "posting_date": str(r.posting_date)[:10] if r.posting_date else "",
         "voided": bool(r.voided), "import_batch": r.import_batch or ""}
        for r in rows
    ]  # fmt: skip


def _decode(content_b64: str) -> bytes:
    if len(content_b64) > MAX_B64:
        raise InvalidArgumentError("file larger than 2 MB")
    try:
        return base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise InvalidArgumentError("file content is not valid base64") from e


def statement_parse(filename: str, content_b64: str) -> dict[str, Any]:
    """Bước 1: đọc CSV/XLSX phía máy chủ, gợi ý ánh xạ cột. Không ghi DB."""
    check(M, "create")
    content = _decode(content_b64)
    table = st.read_table(filename, content)
    mapping = st.suggest_mapping(table.headers)
    return {
        "filename": filename, "file_hash": st.file_digest(content), "headers": list(table.headers),
        "rows": [list(r) for r in table.rows], "header_row": table.header_row,
        "suggested_mapping": mapping, "suggested_mode": st.suggest_mode(mapping),
        "row_count": len(table.rows),
    }  # fmt: skip


def _existing_keys(keys: list[str]) -> frozenset[str]:
    if not keys:
        return frozenset()
    found = frappe.get_all(
        ENTRY, filters={"idempotency_key": ["in", keys]}, pluck="idempotency_key"
    )
    return frozenset(str(k) for k in found)


def _preview(
    book: str, rows: list[list[str]], mapping: dict[str, Any], mode: str, positive_is: str
) -> st.Preview:
    # Hai lượt: tính khóa trước, hỏi DB đúng các khóa đó (không quét cả sổ), rồi đánh dấu trùng.
    first = st.preview_statement(book, rows, mapping, mode=mode, positive_is=positive_is)
    existing = _existing_keys([ln.key for ln in first.lines if ln.key])
    if not existing:
        return first
    return st.preview_statement(
        book, rows, mapping, mode=mode, positive_is=positive_is, existing_keys=existing
    )


def _preview_payload(p: st.Preview) -> dict[str, Any]:
    return {
        "ok": p.ok, "errors": p.errors, "duplicates": p.duplicates,
        "total_in": str(p.total_in), "total_out": str(p.total_out),
        "date_from": p.date_from.isoformat() if p.date_from else None,
        "date_to": p.date_to.isoformat() if p.date_to else None,
        "lines": [
            {"line": ln.line, "status": ln.status, "date": ln.entry_date.isoformat() if ln.entry_date else "",
             "direction": ln.direction, "amount": str(ln.amount) if ln.amount is not None else "",
             "description": ln.description, "reference": ln.reference, "key": ln.key,
             "errors": list(ln.errors), "warnings": list(ln.warnings)}
            for ln in p.lines
        ],
    }  # fmt: skip


def statement_preview(
    book: str, rows: Any, mapping: Any, mode: str = "SPLIT", positive_is: str = "IN"
) -> dict[str, Any]:
    """Bước 2 (Dry-Run): đánh dấu dòng hợp lệ/lỗi/trùng và dự kiến số dư. Không ghi DB."""
    check(M, "create", record_of(BOOK, book))
    current = _load_book(book)
    p = _preview(book, rows, mapping, mode, positive_is)
    out = _preview_payload(p)
    out["opening_balance"] = str(current.ending_balance)
    try:
        plan = st.plan_import(current, p)
        out["closing_balance"] = str(plan.closing)
        out["insufficient_funds"] = False
    except InsufficientFundsError:
        out["closing_balance"] = str(current.ending_balance + p.total_in - p.total_out)
        out["insufficient_funds"] = True
    return out


def statement_commit(
    book: str, rows: Any, mapping: Any, mode: str = "SPLIT", positive_is: str = "IN",
    file_name: str = "", file_hash: str = "",
) -> dict[str, Any]:  # fmt: skip
    """Bước 3: ghi các dòng OK vào sổ (khóa sổ FOR UPDATE, atomic, idempotent theo hash dòng).

    Dòng trùng bị bỏ qua nên nhập lại cùng tệp không đổi số dư. Bất biến sổ được khẳng định ở đầu
    (trước khi lập kế hoạch) và cuối (sau khi ghi, tính lại từ DB phải bằng số dự kiến)."""
    check(M, "create", record_of(BOOK, book))
    current = _load_book(book, for_update=True)
    p = _preview(book, rows, mapping, mode, positive_is)
    plan = st.plan_import(current, p)  # InsufficientFundsError (409) trước khi ghi bất kỳ dòng nào
    batch_name = ""
    if plan.lines:
        batch = frappe.get_doc({
            "doctype": BATCH, "book": book, "file_name": file_name[:140], "file_hash": file_hash[:64],
            "rows_total": len(p.lines), "rows_written": len(plan.lines),
            "rows_duplicate": p.duplicates, "rows_error": p.errors,
            "total_in": str(plan.total_in), "total_out": str(plan.total_out),
            "opening_balance": str(plan.opening), "closing_balance": str(plan.closing),
            "imported_by": frappe.session.user, "imported_at": datetime.now(),
        }).insert()  # fmt: skip
        batch_name = str(batch.name)
        for ln in plan.lines:
            frappe.get_doc({
                "doctype": ENTRY, "name": ln.key, "book": book, "direction": ln.direction,
                "amount": str(ln.amount), "kind": st.entry_kind(ln.direction),
                "ref": (ln.reference or "statement")[:140], "description": ln.description,
                "posting_date": ln.entry_date, "idempotency_key": ln.key, "import_batch": batch_name,
            }).insert()  # fmt: skip
        write_audit(BATCH, batch_name, "statement_import", {
            "book": book, "written": len(plan.lines), "total_in": str(plan.total_in),
            "total_out": str(plan.total_out), "file_hash": file_hash[:64],
        })  # fmt: skip
    after = _load_book(book)
    cb.assert_book(after)
    assert_invariant(after.ending_balance == plan.closing, "statement.closing_matches_db")
    return {
        "batch": batch_name, "written": len(plan.lines), "skipped_duplicates": p.duplicates,
        "errors": p.errors, "total_in": str(plan.total_in), "total_out": str(plan.total_out),
        "opening_balance": str(plan.opening), "ending_balance": str(after.ending_balance),
    }  # fmt: skip


def statement_batches(book: str | None = None) -> list[dict[str, Any]]:
    check(M, "read")
    filters = {"book": book} if book else {}
    rows = frappe.get_all(
        BATCH, filters=filters, order_by="imported_at desc", limit=200,
        fields=["owner", "department", "branch", "name", "book", "file_name", "rows_written", "rows_duplicate", "rows_error", "total_in", "total_out", "closing_balance", "imported_by", "imported_at"],
    )  # fmt: skip
    return [
        {"name": r["name"], "book": r["book"], "file_name": r.get("file_name") or "",
         "rows_written": int(r.get("rows_written") or 0), "rows_duplicate": int(r.get("rows_duplicate") or 0),
         "rows_error": int(r.get("rows_error") or 0), "total_in": str(r.get("total_in")),
         "total_out": str(r.get("total_out")), "closing_balance": str(r.get("closing_balance")),
         "imported_by": r.get("imported_by") or "", "imported_at": str(r.get("imported_at") or "")}
        for r in apply_data_scope(M, "read", [dict(x) for x in rows])[:50]
    ]  # fmt: skip
