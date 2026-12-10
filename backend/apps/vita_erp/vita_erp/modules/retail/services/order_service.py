"""Đơn bán lẻ theo giai đoạn: tạo, hủy/lên lại, sửa qua duyệt, giao hàng, công nợ, tự hủy (ORM Frappe)."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import order_stage as os_
from vita_erp.modules.retail.domain import partner as pt
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError, VitaError
from vita_erp.vita_core.frappe_api import can, check, record_of, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from . import payout_service, pricing_service, voucher_service
from ._base import MODULE, dec, get_doc, j, need, now, record_of_doc, scope_of, setting_int, visible

ORDER = "Vita Retail Order"
PARTNER = "Vita Partner"
LIST_FIELDS = ["name", "customer", "partner", "stage", "payment_mode", "subtotal", "shipping_fee", "voucher_code", "voucher_amount", "total", "paid_amount", "debt_amount", "cancel_reason", "replaced_by", "replaces", "edit_status", "creation", "modified", "owner", "department", "branch"]  # fmt: skip


class EditStateError(VitaError):
    code = "ERR_ORDER_EDIT"
    http_status = 409


def _lines(raw: Any) -> list[dict[str, Any]]:
    lines = j(raw, [])
    if not isinstance(lines, list) or not lines:
        raise InvalidArgumentError("order needs at least one line")
    return lines


def _price(customer: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    return pricing_service.price_lines(
        customer, lines, can_override_price=can(MODULE, "override_price"), can_view_cost=False
    )


def _history(doc: Any, what: str, extra: dict[str, Any] | None = None) -> None:
    h = j(doc.history_json, [])
    h.append({"at": str(now())[:19], "by": frappe.session.user, "what": what, **(extra or {})})
    doc.history_json = json.dumps(h, ensure_ascii=False)


def _totals(subtotal: Decimal, shipping: Decimal, voucher: Decimal) -> Decimal:
    total = subtotal + shipping - voucher
    assert_invariant(total >= 0, "order.total_nonneg")
    return total


def _partner_of(ref: str) -> str:
    if not ref:
        return ""
    name = frappe.db.get_value(
        PARTNER, {"referral_code": ref.strip().upper(), "status": pt.ACTIVE}, "name"
    )
    if not name:
        raise InvalidArgumentError("referral code not found or partner not active")
    return str(name)


def _build(
    customer: str, lines: list[dict[str, Any]], shipping: Decimal, voucher_code: str
) -> dict[str, Any]:
    """Giá + voucher (xem trước, chưa ghi)."""
    if shipping < 0:
        raise InvalidArgumentError("shipping_fee must be >= 0")
    priced = _price(customer, lines)
    sub = dec(priced["total"])
    disc = Decimal(0)
    if voucher_code:
        disc = voucher_service.preview(voucher_code, customer, str(sub))["discount"]
        disc = dec(disc)
    return {
        "priced": priced,
        "subtotal": sub,
        "voucher": disc,
        "total": _totals(sub, shipping, disc),
    }


def create_order(
    customer: str, lines: Any, payment_mode: str = os_.COD, shipping_fee: str = "0", voucher_code: str = "",
    partner_ref: str = "", *, replaces: str = "", source_key: str = "", system: bool = False,
) -> dict[str, Any]:  # fmt: skip
    if not system:
        check(MODULE, "create")
        check(MODULE, "read", record_of("Customer", customer, scope_fields=()))
    if payment_mode not in os_.PAYMENT_MODES:
        raise InvalidArgumentError("unknown payment_mode")
    if source_key:
        have = frappe.db.get_value(ORDER, {"source_key": source_key}, "name")
        if have:
            return {"name": have, "existing": True}
    ship = dec(shipping_fee)
    built = _build(customer, _lines(lines), ship, voucher_code.strip())
    doc = frappe.get_doc({
        "doctype": ORDER, "customer": customer, "partner": _partner_of(partner_ref), "stage": os_.NEW,
        "payment_mode": payment_mode, "lines_json": json.dumps(built["priced"]["lines"], ensure_ascii=False),
        "subtotal": str(built["subtotal"]), "shipping_fee": str(ship), "voucher_code": voucher_code.strip().upper(),
        "voucher_amount": "0", "total": str(built["total"]), "paid_amount": "0", "debt_amount": "0",
        "replaces": replaces, "source_key": source_key or None, "history_json": "[]", **scope_of(),
    }).insert(ignore_permissions=True)  # fmt: skip
    if voucher_code.strip():
        disc = voucher_service.redeem(voucher_code, customer, built["subtotal"], doc.name)
        doc.voucher_amount, doc.total = str(disc), str(_totals(built["subtotal"], ship, disc))
    _history(doc, "create", {"replaces": replaces} if replaces else None)
    doc.save(ignore_permissions=True)
    write_audit(ORDER, doc.name, "create", {"total": str(doc.total)})
    return {
        "name": doc.name,
        "total": str(dec(doc.total)),
        "voucher_amount": str(dec(doc.voucher_amount)),
    }


def simulate(
    customer: str, lines: Any, shipping_fee: str = "0", voucher_code: str = ""
) -> dict[str, Any]:
    check(MODULE, "read")
    ship = dec(shipping_fee)
    b = _build(customer, _lines(lines), ship, voucher_code.strip())
    return {
        "lines": b["priced"]["lines"],
        "subtotal": str(b["subtotal"]),
        "voucher_amount": str(b["voucher"]),
        "shipping_fee": str(ship),
        "total": str(b["total"]),
        "simulated": True,
    }


def _row(r: Any) -> dict[str, Any]:
    out = {k: r.get(k) for k in LIST_FIELDS}
    for k in ("subtotal", "shipping_fee", "voucher_amount", "total", "paid_amount", "debt_amount"):
        out[k] = str(dec(r.get(k)))
    return out


def list_orders(
    stage: str = "", search: str = "", partner: str = "", debt_only: int = 0, limit: int = 300
) -> list[dict[str, Any]]:
    check(MODULE, "read")
    flt: dict[str, Any] = {}
    if stage:
        flt["stage"] = stage
    if partner:
        flt["partner"] = partner
    rows = visible(
        frappe.get_all(
            ORDER,
            filters=flt,
            fields=LIST_FIELDS,
            order_by="creation desc",
            limit_page_length=min(int(limit), 1000),
        )
    )
    needle = search.strip().lower()[:80]
    return [
        _row(r)
        for r in rows
        if (
            not needle
            or needle in f"{r.get('name')} {r.get('customer')} {r.get('partner')}".lower()
        )
        and (not debt_only or dec(r.get("debt_amount")) > 0)
    ]


def stage_counts() -> dict[str, int]:
    check(MODULE, "read")
    out = dict.fromkeys(os_.STAGES, 0)
    for r in visible(
        frappe.get_all(
            ORDER, fields=["stage", "owner", "department", "branch"], limit_page_length=100000
        )
    ):
        out[r.stage] = out.get(r.stage, 0) + 1
    return out


def get_order(name: str) -> dict[str, Any]:
    doc = get_doc(ORDER, name)
    check(MODULE, "read", record_of_doc(doc))
    return {
        **_row(doc), "lines": j(doc.lines_json, []), "history": j(doc.history_json, []), "cancel_note": doc.cancel_note,
        "edit_request": j(doc.edit_request_json, None), "edit_mode": os_.edit_mode(doc.stage), "delivered_on": doc.delivered_on,
    }  # fmt: skip


def _locked(name: str, action: str) -> Any:
    doc = get_doc(ORDER, name, lock=True)
    check(MODULE, action, record_of_doc(doc))
    return doc


def advance(name: str, to: str) -> dict[str, Any]:
    doc = _locked(name, "write")
    if to in (os_.DELIVERED, os_.CANCELLED, os_.RETURNED):
        raise InvalidArgumentError(
            "use confirm_delivery / cancel_order / return_order for this stage"
        )
    if doc.edit_status == "PENDING":
        raise EditStateError("order has a pending edit request")
    doc.stage = os_.transition(doc.stage, to)
    _history(doc, "stage", {"to": to})
    doc.save(ignore_permissions=True)
    return {"name": name, "stage": doc.stage}


def mark_paid(name: str) -> dict[str, Any]:
    """Xác nhận đã nhận thanh toán trước (chuyển khoản/ví) cho đơn PREPAID."""
    doc = _locked(name, "write")
    if doc.payment_mode != os_.PREPAID or doc.stage not in os_.OPEN_STAGES:
        raise EditStateError("only open PREPAID orders can be marked paid")
    doc.paid_amount = doc.total
    _history(doc, "paid", {"amount": str(dec(doc.total))})
    doc.save(ignore_permissions=True)
    return {"name": name, "paid_amount": str(dec(doc.paid_amount))}


def confirm_delivery(name: str, collected: str = "") -> dict[str, Any]:
    """SHIPPING -> DELIVERED. COD: nhập số tiền đã thu (thiếu thành công nợ). DEBT: ghi nợ cả đơn."""
    doc = _locked(name, "write")
    if doc.edit_status == "PENDING":
        raise EditStateError("order has a pending edit request")
    total = dec(doc.total)
    got = (
        dec(collected, str(total))
        if doc.payment_mode == os_.COD
        else (total if doc.payment_mode == os_.PREPAID else Decimal(0))
    )
    if doc.payment_mode == os_.PREPAID and dec(doc.paid_amount) < total:
        raise EditStateError("PREPAID order is not paid yet")
    paid, debt = os_.settle_delivery(total, doc.payment_mode, got)
    doc.stage = os_.transition(doc.stage, os_.DELIVERED)
    doc.paid_amount, doc.debt_amount, doc.delivered_on = str(paid), str(debt), now()
    _history(doc, "delivered", {"paid": str(paid), "debt": str(debt)})
    doc.save(ignore_permissions=True)
    acc = payout_service.accrue_for_order(doc) if not doc.commission_done else {"accrued": 0}
    if acc.get("accrued", 0) or not doc.partner:
        frappe.db.set_value(ORDER, name, "commission_done", 1)
    write_audit(ORDER, name, "delivered", {"debt": str(debt)})
    return {
        "name": name,
        "stage": doc.stage,
        "paid": str(paid),
        "debt": str(debt),
        "commission_entries": acc.get("accrued", 0),
    }


def record_debt_payment(name: str, amount: str) -> dict[str, Any]:
    doc = _locked(name, "write")
    if doc.stage != os_.DELIVERED:
        raise EditStateError("debt payments apply to delivered orders only")
    pay = dec(amount)
    left = os_.apply_debt_payment(dec(doc.debt_amount), pay)
    doc.debt_amount, doc.paid_amount = str(left), str(dec(doc.paid_amount) + pay)
    assert_invariant(dec(doc.paid_amount) + left == dec(doc.total), "order.paid_plus_debt")
    _history(doc, "debt_payment", {"amount": str(pay), "left": str(left)})
    doc.save(ignore_permissions=True)
    return {"name": name, "debt": str(left), "paid": str(dec(doc.paid_amount))}


def debt_summary() -> list[dict[str, Any]]:
    check(MODULE, "read")
    by: dict[str, dict[str, Any]] = {}
    for r in visible(
        frappe.get_all(
            ORDER,
            filters={"stage": os_.DELIVERED, "debt_amount": [">", 0]},
            fields=["customer", "debt_amount", "owner", "department", "branch"],
            limit_page_length=100000,
        )
    ):
        e = by.setdefault(r.customer, {"customer": r.customer, "orders": 0, "debt": Decimal(0)})
        e["orders"] += 1
        e["debt"] += dec(r.debt_amount)
    return sorted(
        ({**e, "debt": str(e["debt"])} for e in by.values()), key=lambda x: -dec(x["debt"])
    )


# ---------------------------------------------------------------- hủy / lên lại / trả
def _do_cancel(doc: Any, reason: str, note: str) -> None:
    if doc.stage not in os_.OPEN_STAGES:
        raise os_.OrderStageError(f"cannot cancel order in stage {doc.stage}")
    doc.stage = os_.transition(doc.stage, os_.CANCELLED)
    doc.cancel_reason, doc.cancel_note = reason, note
    doc.edit_status, doc.edit_request_json = "", ""
    voucher_service.release(doc.name)
    _history(doc, "cancel", {"reason": reason})
    doc.save(ignore_permissions=True)


def cancel_order(name: str, reason: str, note: str = "", reorder: int = 0) -> dict[str, Any]:
    """Hủy đơn có lý do. `reorder=1`: hủy và lên đơn lại (bản sao, giá/voucher tính lại) trong một giao dịch."""
    doc = _locked(name, "write")
    reason, note = os_.validate_cancel_reason(reason, note)
    if reorder:
        check(MODULE, "create")
    _do_cancel(doc, reason, note)
    out: dict[str, Any] = {"name": name, "stage": doc.stage}
    if reorder:
        new = create_order(
            doc.customer, [{"item": ln["item"], "qty_tui": ln["qty_tui"]} for ln in j(doc.lines_json, [])], doc.payment_mode,
            str(dec(doc.shipping_fee)), "", _ref_of(doc.partner), replaces=name,
        )  # fmt: skip
        frappe.db.set_value(ORDER, name, "replaced_by", new["name"])
        out["new_order"] = new["name"]
    write_audit(ORDER, name, "cancel", {"reason": reason, "reorder": bool(reorder)})
    return out


def _ref_of(partner: str) -> str:
    return str(frappe.db.get_value(PARTNER, partner, "referral_code") or "") if partner else ""


def return_order(name: str, note: str = "") -> dict[str, Any]:
    doc = _locked(name, "write")
    doc.stage = os_.transition(doc.stage, os_.RETURNED)
    doc.cancel_note = note.strip()[:500]
    doc.debt_amount = "0"
    voucher_service.release(name)
    payout_service.reverse_for_order(name)
    _history(doc, "returned")
    doc.save(ignore_permissions=True)
    write_audit(ORDER, name, "returned", {})
    return {"name": name, "stage": doc.stage}


def auto_cancel_job() -> dict[str, Any]:
    """Hằng giờ: tự hủy đơn trả trước chưa thanh toán quá hạn (module tắt thì không chạy)."""
    if not payout_service.module_enabled():
        return {"cancelled": 0}
    hours = setting_int("vita_retail_auto_cancel_hours", 24)
    n = 0
    t = now()
    for r in frappe.get_all(
        ORDER,
        filters={"stage": os_.NEW, "payment_mode": os_.PREPAID},
        fields=["name", "paid_amount", "creation"],
        limit_page_length=5000,
    ):
        created = (
            r.creation
            if isinstance(r.creation, datetime)
            else frappe.utils.get_datetime(r.creation)
        )
        if os_.auto_cancel_due(
            stage=os_.NEW,
            payment_mode=os_.PREPAID,
            paid=dec(r.paid_amount),
            created=created,
            now=t,
            timeout_hours=hours,
        ):
            doc = get_doc(ORDER, r.name, lock=True)
            _do_cancel(doc, "UNPAID_TIMEOUT", "Tự hủy: quá hạn thanh toán")
            n += 1
    return {"cancelled": n}


# ---------------------------------------------------------------- sửa đơn
def _apply_edit(doc: Any, lines: list[dict[str, Any]], shipping: Decimal) -> None:
    code = doc.voucher_code or ""
    if code:
        voucher_service.release(doc.name)
    priced = _price(doc.customer, lines)
    sub = dec(priced["total"])
    disc = voucher_service.redeem(code, doc.customer, sub, doc.name) if code else Decimal(0)
    doc.lines_json = json.dumps(priced["lines"], ensure_ascii=False)
    doc.subtotal, doc.shipping_fee, doc.voucher_amount = str(sub), str(shipping), str(disc)
    doc.total = str(_totals(sub, shipping, disc))


def request_edit(name: str, lines: Any, shipping_fee: str = "", reason: str = "") -> dict[str, Any]:
    """Mới tạo: sửa thẳng. Đã xác nhận: gửi đề nghị, chờ người có quyền duyệt. Từ giao hàng trở đi: khoá."""
    doc = _locked(name, "write")
    mode = os_.edit_mode(doc.stage)
    if mode == "LOCKED":
        raise EditStateError(f"order in stage {doc.stage} cannot be edited")
    if doc.edit_status == "PENDING":
        raise EditStateError("an edit request is already pending")
    new_lines = _lines(lines)
    ship = (
        dec(shipping_fee, str(dec(doc.shipping_fee)))
        if shipping_fee != ""
        else dec(doc.shipping_fee)
    )
    if ship < 0:
        raise InvalidArgumentError("shipping_fee must be >= 0")
    if mode == "DIRECT":
        _apply_edit(doc, new_lines, ship)
        _history(doc, "edit", {"mode": "direct"})
        doc.save(ignore_permissions=True)
        return {"name": name, "mode": "DIRECT", "total": str(dec(doc.total))}
    need(reason, "reason")
    preview = _price(doc.customer, new_lines)
    doc.edit_request_json = json.dumps(
        {
            "lines": new_lines,
            "shipping_fee": str(ship),
            "reason": reason.strip()[:500],
            "requested_by": frappe.session.user,
            "preview_total": preview["total"],
        },
        ensure_ascii=False,
    )
    doc.edit_status = "PENDING"
    _history(doc, "edit_requested", {"reason": reason.strip()[:200]})
    doc.save(ignore_permissions=True)
    write_audit(ORDER, name, "edit_requested", {})
    return {"name": name, "mode": "APPROVAL", "edit_status": "PENDING"}


def decide_edit(name: str, approve: int, note: str = "") -> dict[str, Any]:
    doc = get_doc(ORDER, name, lock=True)
    check(MODULE, "approve", record_of_doc(doc))
    req = j(doc.edit_request_json, None)
    if doc.edit_status != "PENDING" or not req:
        raise EditStateError("no pending edit request")
    if req.get("requested_by") == frappe.session.user:
        raise PermissionDeniedError("requester cannot approve own edit request")
    if approve:
        if os_.edit_mode(doc.stage) == "LOCKED":
            raise EditStateError(f"order in stage {doc.stage} cannot be edited")
        _apply_edit(doc, req["lines"], dec(req["shipping_fee"]))
        doc.edit_status = "APPROVED"
    else:
        doc.edit_status = "REJECTED"
    doc.edit_request_json = ""
    _history(doc, "edit_approved" if approve else "edit_rejected", {"note": note.strip()[:200]})
    doc.save(ignore_permissions=True)
    write_audit(ORDER, name, "edit_decided", {"approve": bool(approve)})
    return {"name": name, "edit_status": doc.edit_status, "total": str(dec(doc.total))}
