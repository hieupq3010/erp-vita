"""Hạn mức thầu: mô phỏng, tạo/huỷ đơn gọi hàng (khoá dòng Vita Tender trước khi đọc called_qty)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.frappe_api import check
from vita_erp.vita_core.invariants import assert_invariant

from ..domain.contract_quota import QuotaResult, check_call_off, release_quota
from .logic import can_cancel_call_off, parse_date, tender_ceiling_ok, to_dec

MODULE = "mod_tender_moq"
TENDER = "Vita Tender"
CALL_OFF = "Vita Tender Call Off"


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(owner=doc.owner, department=doc.department, branch=doc.branch)


def _lock_tender(name: str) -> Any:
    """Khoá hàng, rồi mới đọc doc (tránh đọc called_qty cũ khi 2 đơn song song)."""
    if not frappe.db.sql(f"select name from `tab{TENDER}` where name=%s for update", (name,)):  # noqa: S608
        raise ValueError(f"tender {name} not found")
    return frappe.get_doc(TENDER, name)


def _quota(t: Any, qty: Decimal) -> QuotaResult:
    return check_call_off(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
        qty,
    )


def _inv(t: Any, name: str) -> None:
    assert_invariant(
        tender_ceiling_ok(
            to_dec(t.called_qty),
            to_dec(t.won_qty),
            to_dec(t.amended_delta),
            to_dec(t.tolerance_percent),
        ),
        name,
    )


def _result(r: QuotaResult) -> dict[str, Any]:
    return {
        "effective_won_qty": str(r.effective_won_qty),
        "max_allowed_qty": str(r.max_allowed_qty),
        "total_after": str(r.total_after),
        "uses_tolerance": r.uses_tolerance,
    }


def simulate_call_off(tender: str, qty: Any) -> dict[str, Any]:
    t = frappe.get_doc(TENDER, tender)
    check(MODULE, "read", _record(t))
    return _result(_quota(t, to_dec(qty)))  # TenderQuotaExceededError -> 409


def create_call_off(tender: str, qty: Any, delivery_date: Any) -> dict[str, Any]:
    q, dd = to_dec(qty), parse_date(delivery_date)
    t0 = frappe.get_doc(TENDER, tender)
    check(MODULE, "create", _record(t0))
    t = _lock_tender(tender)
    _inv(t, "tender.called_within_ceiling.before")
    res = _quota(t, q)
    doc = frappe.get_doc(
        {
            "doctype": CALL_OFF,
            "tender": tender,
            "qty": float(q),
            "delivery_date": dd,
            "status": "Open",
            "department": t.department,
            "branch": t.branch,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở check()
    t.db_set("called_qty", float(res.total_after))
    _inv(t, "tender.called_within_ceiling.after")
    return {"name": doc.name, **_result(res)}


def cancel_call_off(name: str) -> dict[str, Any]:
    co = frappe.get_doc(CALL_OFF, name)
    check(MODULE, "cancel", _record(co))
    if not can_cancel_call_off(co.status):
        raise ValueError(f"call-off is {co.status}")
    t = _lock_tender(co.tender)
    _inv(t, "tender.called_within_ceiling.before")
    new_called = release_quota(to_dec(t.called_qty), to_dec(co.qty))
    co.db_set("status", "Cancelled")
    t.db_set("called_qty", float(new_called))
    _inv(t, "tender.called_within_ceiling.after")
    return {"name": co.name, "status": "Cancelled", "called_qty": str(new_called)}


def today() -> date:
    return frappe.utils.getdate()
