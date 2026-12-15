"""Dịch vụ hợp đồng (Frappe ORM). Quyết định ở domain/lifecycle.py."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.audit import clean_reason
from vita_erp.vita_core.frappe_api import requested_modules, write_audit

from ..domain import lifecycle as dom

DOCTYPE = "Vita Contract"


def _date(value: Any) -> date | None:
    return frappe.utils.getdate(value) if value else None


def create(
    title: str, party: str, value: str, start_date: Any, end_date: Any = None
) -> dict[str, Any]:
    amount = Decimal(str(value))
    dom.validate_value(amount)
    dom.validate_period(_date(start_date), _date(end_date))
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "title": title,
            "party": party,
            "value": str(amount),
            "start_date": start_date,
            "end_date": end_date,
            "status": dom.DRAFT,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api
    return {"name": doc.name, "status": doc.status}


def _transition(name: str, event: str) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    doc.status = dom.next_status(doc.status, event)
    doc.save(ignore_permissions=True)
    return {"name": name, "status": doc.status}


def activate(name: str) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    dom.validate_period(_date(doc.start_date), _date(doc.end_date))
    if dom.is_expired(_date(doc.end_date), frappe.utils.getdate()):
        raise dom.InvalidContractError("cannot activate an already expired contract")
    return _transition(name, dom.ACTIVATE)


def terminate(name: str) -> dict[str, Any]:
    return _transition(name, dom.TERMINATE)


def expire_due_contracts() -> int:
    """Scheduler hằng ngày: Active quá end_date -> Expired (cùng quyết định `plan_expiry`)."""
    if not registry.effective_state(requested_modules()).get("mod_contracts", False):
        return 0
    today = frappe.utils.getdate()
    rows = frappe.get_all(
        DOCTYPE,
        filters={"status": dom.ACTIVE, "end_date": ["is", "set"]},
        fields=["name", "end_date", "status"],
    )
    count = 0
    for r in rows:
        if dom.plan_expiry(r.status, _date(r.end_date), today):
            _transition(r.name, dom.EXPIRE)
            count += 1
    return count


def expire_manually(name: str, reason: str) -> dict[str, Any]:
    """Cho hợp đồng Active hết hạn thủ công (ví dụ scheduler chậm hoặc chấm dứt sớm hết hiệu lực).

    Bắt buộc có lý do; ghi audit cùng giao dịch. Gọi lại khi đã Expired là no-op (không audit
    thêm). Hợp đồng chưa có liên kết nào sang chứng từ mở trong module này nên không có gì để đóng;
    module khác nghe sự kiện nếu cần.
    """
    why = clean_reason(reason, required=True)
    doc = frappe.get_doc(DOCTYPE, name, for_update=True)
    if not dom.plan_expiry(doc.status, _date(doc.end_date), frappe.utils.getdate(), manual=True):
        return {"name": name, "status": doc.status, "changed": False}
    previous = doc.status
    result = _transition(name, dom.EXPIRE)
    write_audit(DOCTYPE, name, "expire_contract_manually", {"reason": why, "from": previous})
    return {**result, "changed": True}
