"""Phiếu chi và đối chiếu phiếu thu (ORM Frappe). Quy tắc ở domain/voucher.py và domain/receipt_alloc.py.

Quyền kiểm ở server (ma trận + scope bản ghi); ghi sổ quỹ đi qua `treasury_service._post_entry` (khóa sổ,
idempotent, chặn chi vượt số dư). Mỗi giao dịch kiểm bất biến đầu và cuối.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import (
    InvalidArgumentError,
    InvariantViolation,
    NotFoundError,
    PermissionDeniedError,
)
from vita_erp.vita_core.frappe_api import (
    action_predicate,
    active_employee,
    apply_data_scope,
    check,
    get_setting,
    write_audit,
)
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.settings_defaults import purchase_threshold

from ..domain import allocation as al
from ..domain import cashbook as cb
from ..domain import receipt_alloc as ra
from ..domain import voucher as vc
from ..domain.errors import AllocationError
from . import treasury_service as ts

M = "mod_treasury"
VOUCHER = "Vita Payment Voucher"
ALLOC = "Vita Receipt Allocation"
ENTRY = "Vita Cash Entry"
BOOK = "Vita Cashbook"
REF_DOCTYPES = ("Sales Order", "Sales Invoice")
D = Decimal


def _money(v: Any, label: str) -> Decimal:
    try:
        d = D(str(v if v not in (None, "") else 0))
    except InvalidOperation as e:
        raise InvalidArgumentError(f"{label} không hợp lệ") from e
    if not d.is_finite():
        raise InvalidArgumentError(f"{label} không hợp lệ")
    return d


def _scope_of(user: str) -> dict[str, Any]:
    emp = active_employee(user, ["department", "branch"])
    if not emp:
        return {}
    return {"department": getattr(emp, "department", None), "branch": getattr(emp, "branch", None)}


def _record(row: Any, owner_field: str = "creator") -> rbac.Record:
    return rbac.Record(
        owner=str(row.get(owner_field) or row.get("owner") or ""),
        department=row.get("department"),
        branch=row.get("branch"),
    )


# --- Phiếu chi -------------------------------------------------------------------------------


def _voucher_row(d: Any) -> dict[str, Any]:
    return {
        "name": d["name"], "book": d["book"], "payee": d["payee"], "category": d.get("category") or "",
        "purpose": d.get("purpose") or "", "amount": str(d["amount"] or 0), "status": d["status"],
        "creator": d["creator"], "approver": d.get("approver") or "",
        "decision_note": d.get("decision_note") or "", "ship_reimbursed": bool(d.get("ship_reimbursed")),
        "paid_at": str(d.get("paid_at") or ""), "cash_entry": d.get("cash_entry") or "",
        "creation": str(d.get("creation") or ""),
    }  # fmt: skip


def _load_voucher(name: str, *, lock: bool = True) -> Any:
    if not frappe.db.exists(VOUCHER, name):
        raise NotFoundError("payment voucher")
    return frappe.get_doc(VOUCHER, name, for_update=True) if lock else frappe.get_doc(VOUCHER, name)


def _domain(d: Any) -> vc.PaymentVoucher:
    return vc.PaymentVoucher(
        d.name, D(str(d.amount)), d.creator, d.status, d.approver or None, bool(d.ship_reimbursed)
    )


def _pay(d: Any) -> None:
    """Chi tiền: ghi dòng OUT vào sổ (khóa sổ, idempotent theo tên phiếu) rồi đánh dấu đã chi."""
    amount = D(str(d.amount))
    assert_invariant(amount > 0, "voucher.pay_amount_positive")
    key = f"PV-{d.name}"
    res = ts._post_entry(d.book, "OUT", str(amount), cb.PAYMENT, d.name, key)
    if res[
        "duplicate"
    ]:  # chỉ chấp nhận dòng CHÍNH của phiếu này (retry sau sự cố); dòng khác = đặt trước khoá
        prior = frappe.db.get_value(
            ENTRY, key, ["book", "direction", "kind", "ref", "amount"], as_dict=True
        )
        own = (
            prior is not None
            and prior.book == d.book
            and prior.direction == "OUT"
            and prior.kind == cb.PAYMENT
            and prior.ref == d.name
            and ts._money(prior.amount) == amount
        )
        if not own:
            raise InvariantViolation(f"cash entry {key} exists but is not voucher {d.name}'s own")
    d.status, d.cash_entry, d.paid_at = vc.PAID, key, frappe.utils.now()
    d.save(ignore_permissions=True)
    assert_invariant(bool(frappe.db.exists(ENTRY, key)), "voucher.paid_has_cash_entry")


def voucher_options() -> dict[str, Any]:
    check(M, "create")
    books = frappe.get_all(
        BOOK, fields=["code", "kind"], order_by="code asc", limit_page_length=200
    )
    return {"books": [{"value": b["code"], "label": f"{b['code']} ({b.get('kind') or ''})".replace(" ()", "")} for b in books],
            "threshold": str(purchase_threshold(get_setting("vita_purchase_approval_threshold")))}  # fmt: skip


def voucher_create(
    book: str, payee: str, amount: str, purpose: str = "", category: str = "",
    ship_reimbursed: Any = False, idempotency_key: str = "",
) -> dict[str, Any]:  # fmt: skip
    check(M, "create")
    user = str(frappe.session.user)
    value = _money(amount, "Số tiền")
    if value <= 0:
        raise InvalidArgumentError("Số tiền phải lớn hơn 0")
    if not payee.strip():
        raise InvalidArgumentError("Cần người nhận")
    if not frappe.db.exists(BOOK, book):
        raise NotFoundError("cashbook")
    key = idempotency_key.strip()[:140] or frappe.generate_hash(length=16)
    prior = frappe.get_all(
        VOUCHER, filters={"idempotency_key": key}, fields=["name", "status"], limit_page_length=1
    )
    if prior:
        return {"name": prior[0]["name"], "status": prior[0]["status"], "duplicate": True}
    d = frappe.get_doc(
        {
            "doctype": VOUCHER, "book": book, "payee": payee.strip()[:140], "category": category.strip()[:140],
            "purpose": purpose.strip()[:500], "amount": str(value), "status": vc.DRAFT, "creator": user,
            "ship_reimbursed": 1 if ship_reimbursed in (True, 1, "1", "true", "True") else 0,
            "idempotency_key": key, **_scope_of(user),
        }
    ).insert(ignore_permissions=True)  # fmt: skip
    write_audit(VOUCHER, d.name, "create", {"amount": str(value), "book": book})
    return {"name": d.name, "status": d.status, "duplicate": False}


def voucher_submit(name: str) -> dict[str, Any]:
    """Lập xong: dưới ngưỡng chi ngay, từ ngưỡng chuyển Chờ duyệt. Chỉ người lập được gửi."""
    d = _load_voucher(name)
    check(M, "create", _record(d))
    if d.creator != frappe.session.user:
        raise PermissionDeniedError("only creator can submit")
    new = vc.submit(_domain(d), purchase_threshold(get_setting("vita_purchase_approval_threshold")))
    if new.status == vc.PAID:
        d.approver = None
        _pay(d)
    else:
        d.status = new.status
        d.save(ignore_permissions=True)
    write_audit(VOUCHER, name, "submit", {"status": d.status})
    return {"name": name, "status": d.status}


def voucher_decide(name: str, approve: Any, note: str = "") -> dict[str, Any]:
    d = _load_voucher(name)
    check(M, "approve", _record(d))
    user = str(frappe.session.user)
    # `check(M, "approve")` ở trên là thẩm quyền thật (ma trận vị trí + scope); vai trò Frappe chỉ bổ sung.
    roles = frozenset(frappe.get_roles(user)) | {"Approver"}
    if approve in (True, 1, "1", "true", "True"):
        new = vc.approve(_domain(d), user, roles)
        d.approver, d.decision_note = new.approver, note.strip()[:500]
        _pay(d)
        write_audit(VOUCHER, name, "approve", {"amount": str(d.amount)})
    else:
        if not note.strip():
            raise InvalidArgumentError("Cần nhập lý do từ chối")
        new = vc.reject(_domain(d), user, roles)
        d.status, d.approver, d.decision_note = new.status, user, note.strip()[:500]
        d.save(ignore_permissions=True)
        write_audit(VOUCHER, name, "reject", {"reason": note.strip()[:200]})
    return {"name": name, "status": d.status}


def voucher_cancel(name: str) -> dict[str, Any]:
    d = _load_voucher(name)
    check(M, "write", _record(d))
    new = vc.cancel(_domain(d))
    d.status = new.status
    d.save(ignore_permissions=True)
    write_audit(VOUCHER, name, "cancel", {})
    return {"name": name, "status": d.status}


def voucher_list(status: str = "") -> dict[str, Any]:
    check(M, "read")
    allow = action_predicate(M, "read")
    rows = frappe.get_all(
        VOUCHER, filters={"status": status} if status else {}, fields=["*"],
        order_by="creation desc", limit_page_length=200,
    )  # fmt: skip
    rows = [r for r in rows if allow(_record(r))]
    pending = [r for r in rows if r["status"] == vc.PENDING]
    paid = [r for r in rows if r["status"] == vc.PAID]
    return {
        "items": [_voucher_row(r) for r in rows],
        "summary": {
            "pending_count": len(pending), "pending_amount": str(sum((D(str(r["amount"] or 0)) for r in pending), D(0))),
            "paid_count": len(paid), "paid_amount": str(sum((D(str(r["amount"] or 0)) for r in paid), D(0))),
        },
        "threshold": str(purchase_threshold(get_setting("vita_purchase_approval_threshold"))),
    }  # fmt: skip


# --- Đối chiếu phiếu thu ---------------------------------------------------------------------


def _load_receipt(name: str, *, lock: bool = True) -> Any:
    if not frappe.db.exists(ENTRY, name):
        raise NotFoundError("receipt")
    d = frappe.get_doc(ENTRY, name, for_update=True) if lock else frappe.get_doc(ENTRY, name)
    if d.direction != "IN" or d.voided:
        raise AllocationError("not an active receipt")
    return d


def _active(entry: str) -> list[Any]:
    return frappe.get_all(
        ALLOC, filters={"entry": entry, "voided": 0},
        fields=["name", "ref_doctype", "ref_name", "amount", "allocated_by", "creation"], order_by="creation asc",
    )  # fmt: skip


def _amounts(rows: list[Any]) -> list[Decimal]:
    return [D(str(r["amount"])) for r in rows]


def _receipt_row(e: Any, allocs: list[Any]) -> dict[str, Any]:
    st = al.allocation_state(
        D(str(e["amount"])), _amounts(allocs), e.get("residual_status") or None
    )
    return {
        "name": e["name"], "book": e["book"], "amount": str(e["amount"]), "kind": e.get("kind") or "",
        "ref": e.get("ref") or "", "description": e.get("description") or "",
        "posting_date": str(e.get("posting_date") or str(e.get("creation") or "")[:10]),
        "allocated": str(st.allocated), "remaining": str(st.remaining), "status": st.status,
        "residual_status": e.get("residual_status") or "", "residual_note": e.get("residual_note") or "",
        "allocations": [{"name": a["name"], "ref_doctype": a["ref_doctype"], "ref_name": a["ref_name"], "amount": str(a["amount"])} for a in allocs],
    }  # fmt: skip


def receipt_list(book: str = "", status: str = "") -> dict[str, Any]:
    check(M, "read")
    allow = action_predicate(M, "read")
    filters: dict[str, Any] = {"direction": "IN", "voided": 0}
    if book:
        filters["book"] = book
    entries = frappe.get_all(
        ENTRY, filters=filters, fields=["*"], order_by="creation desc", limit_page_length=200
    )
    entries = [e for e in entries if allow(_record(e, "owner"))]
    by_entry: dict[str, list[Any]] = {}
    if entries:
        for a in frappe.get_all(
            ALLOC, filters={"entry": ["in", [e["name"] for e in entries]], "voided": 0},
            fields=["name", "entry", "ref_doctype", "ref_name", "amount"], order_by="creation asc",
        ):  # fmt: skip
            by_entry.setdefault(a["entry"], []).append(a)
    rows = [_receipt_row(e, by_entry.get(e["name"], [])) for e in entries]
    if status:
        rows = [r for r in rows if r["status"] == status]
    remaining = sum((D(r["remaining"]) for r in rows), D(0))
    return {"items": rows, "remaining_total": str(remaining)}


def receipt_candidates(entry: str) -> list[dict[str, Any]]:
    """Gợi ý chứng từ để đối chiếu: hóa đơn còn nợ (kèm đơn bán chưa hủy), lọc theo Data Scope."""
    check(M, "read")
    e = _load_receipt(entry, lock=False)
    check(M, "read", _record(e, "owner"))
    out: list[dict[str, Any]] = []
    invoices = frappe.get_all(
        "Sales Invoice", filters={"docstatus": 1, "outstanding_amount": [">", 0]},
        fields=["name", "owner", "customer", "grand_total", "outstanding_amount"], order_by="posting_date desc", limit_page_length=200,
    )  # fmt: skip
    for r in apply_data_scope(M, "read", [dict(x) for x in invoices], infer_org_from_owner=True)[
        :50
    ]:
        out.append(
            {
                "ref_doctype": "Sales Invoice",
                "ref_name": r["name"],
                "party": r.get("customer") or "",
                "total": str(r["grand_total"] or 0),
                "outstanding": str(r["outstanding_amount"] or 0),
            }
        )
    return out


def _on_ref(ref_doctype: str, ref_name: str, *, exclude: str = "") -> Decimal:
    rows = frappe.get_all(
        ALLOC,
        filters={"ref_doctype": ref_doctype, "ref_name": ref_name, "voided": 0},
        fields=["name", "amount"],
    )
    return sum((D(str(r["amount"])) for r in rows if r["name"] != exclude), D(0))


def _ref_total(ref_doctype: str, ref_name: str) -> Decimal:
    if ref_doctype not in REF_DOCTYPES:
        raise InvalidArgumentError("Loại chứng từ không hợp lệ")
    if not frappe.db.exists(ref_doctype, ref_name):
        raise NotFoundError(ref_doctype.lower())
    return D(str(frappe.db.get_value(ref_doctype, ref_name, "grand_total") or 0))


def _state_row(entry: Any, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    allocs = _active(entry.name)
    st = al.allocation_state(
        D(str(entry.amount)), _amounts(allocs), entry.get("residual_status") or None
    )
    assert_invariant(st.allocated >= 0 and st.remaining >= 0, "receipt.state_non_negative")
    return {
        "entry": entry.name,
        "allocated": str(st.allocated),
        "remaining": str(st.remaining),
        "status": st.status,
        **(extra or {}),
    }


def receipt_allocate(entry: str, ref_doctype: str, ref_name: str, amount: str) -> dict[str, Any]:
    e = _load_receipt(entry)
    check(M, "create", _record(e, "owner"))
    if e.get("residual_status"):
        raise AllocationError("release the remainder before allocating")
    value = _money(amount, "Số tiền")
    ra.check_ref_capacity(_ref_total(ref_doctype, ref_name), _on_ref(ref_doctype, ref_name), value)
    existing = _amounts(_active(entry))
    al.allocate(D(str(e.amount)), existing, [value])
    doc = frappe.get_doc(
        {"doctype": ALLOC, "entry": entry, "ref_doctype": ref_doctype, "ref_name": ref_name, "amount": str(value),
         "allocated_by": frappe.session.user, "department": e.get("department"), "branch": e.get("branch")}
    ).insert(ignore_permissions=True)  # fmt: skip
    write_audit(
        ENTRY, entry, "allocate", {"ref": f"{ref_doctype}:{ref_name}", "amount": str(value)}
    )
    return _state_row(e, {"allocation": doc.name})


def _load_alloc(name: str, entry_lock: bool = True) -> tuple[Any, Any]:
    if not frappe.db.exists(ALLOC, name):
        raise NotFoundError("allocation")
    a = frappe.get_doc(ALLOC, name)
    if a.voided:
        raise AllocationError("allocation already removed")
    return a, _load_receipt(a.entry, lock=entry_lock)


def receipt_update_allocation(name: str, amount: str) -> dict[str, Any]:
    a, e = _load_alloc(name)
    check(M, "write", _record(e, "owner"))
    value = _money(amount, "Số tiền")
    old = D(str(a.amount))
    ra.reallocate(D(str(e.amount)), _amounts(_active(e.name)), old, value)
    ra.check_ref_capacity(
        _ref_total(a.ref_doctype, a.ref_name),
        _on_ref(a.ref_doctype, a.ref_name, exclude=a.name),
        value,
    )
    a.amount = str(value)
    a.save(ignore_permissions=True)
    write_audit(
        ENTRY, e.name, "allocation_update", {"allocation": name, "from": str(old), "to": str(value)}
    )
    return _state_row(e)


def receipt_unallocate(name: str) -> dict[str, Any]:
    a, e = _load_alloc(name)
    check(M, "write", _record(e, "owner"))
    a.voided, a.voided_by = 1, frappe.session.user
    a.save(ignore_permissions=True)
    write_audit(ENTRY, e.name, "unallocate", {"allocation": name, "amount": str(a.amount)})
    return _state_row(e)


def receipt_hold_remainder(entry: str, residual_status: str, note: str = "") -> dict[str, Any]:
    e = _load_receipt(entry)
    check(M, "write", _record(e, "owner"))
    ra.hold_remainder(
        D(str(e.amount)),
        _amounts(_active(entry)),
        e.get("residual_status") or None,
        residual_status,
    )
    e.residual_status, e.residual_note = residual_status, note.strip()[:500]
    e.save(ignore_permissions=True)
    write_audit(ENTRY, entry, "hold_remainder", {"status": residual_status})
    return _state_row(e)


def receipt_release_remainder(entry: str) -> dict[str, Any]:
    e = _load_receipt(entry)
    check(M, "write", _record(e, "owner"))
    ra.release_remainder(
        D(str(e.amount)), _amounts(_active(entry)), e.get("residual_status") or None
    )
    e.residual_status, e.residual_note = "", ""
    e.save(ignore_permissions=True)
    write_audit(ENTRY, entry, "release_remainder", {})
    return _state_row(e)


# --- Sự kiện webhook ngân hàng ---------------------------------------------------------------


def bank_event_list(limit: int = 100) -> list[dict[str, Any]]:
    check(M, "read")
    # Sự kiện do webhook guest tạo (owner không phải người dùng): phạm vi theo SỔ nhận tiền.
    book_scope = {
        str(b["name"]): b
        for b in frappe.get_all(BOOK, fields=["name", "owner", "department", "branch"])
    }
    rows = frappe.get_all(
        "Vita Bank Webhook Event", fields=["name", "provider", "account_no", "amount", "content", "pay_code", "so_name", "book", "entry", "status", "txn_time", "creation"],
        order_by="creation desc", limit_page_length=max(1, min(int(limit), 500)),
    )  # fmt: skip
    scoped: list[dict[str, Any]] = []
    for r in rows:
        b = book_scope.get(str(r.get("book") or ""))
        scoped.append(
            {**dict(r), "owner": (b or {}).get("owner") or "", "department": (b or {}).get("department"),
             "branch": (b or {}).get("branch")}
        )  # fmt: skip
    rows = apply_data_scope(M, "read", scoped)
    return [
        {
            **{k: v for k, v in r.items() if k != "owner"},
            "amount": str(r["amount"] or 0),
            "creation": str(r.get("creation") or ""),
        }
        for r in rows
    ]
