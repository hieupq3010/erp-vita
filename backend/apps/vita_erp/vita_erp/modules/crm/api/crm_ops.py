"""Endpoint vận hành CRM (gap M): mục tiêu phễu, lead (kết quả/tag/trực/leo thang), khách (nhóm/sở hữu/đề nghị), phiếu kỹ thuật.

Mỏng: guard module -> service (service tự kiểm quyền + Data Scope từng bản ghi)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import customer_ops_service as cust
from ..services import funnel_service as fun
from ..services import lead_ops_service as lead
from ..services import ticket_service as tick

M = "mod_crm"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


def _flag(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).lower() not in ("0", "false", "", "none")


# ---------------------------------------------------------------- mục tiêu
@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_sales_target(
    sales_person: str, period_type: str, year: Any, index: Any, amount: Any
) -> dict[str, Any]:
    return fun.set_sales_target(sales_person, period_type, int(year), int(index or 0), amount)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_sales_targets(year: Any = None) -> list[dict[str, Any]]:
    return fun.list_sales_targets(int(year) if year else None)


# ---------------------------------------------------------------- lead
@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_lead_tags(name: str, tags: Any) -> dict[str, Any]:
    return lead.set_tags(name, _json(tags, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def log_lead_outcome(
    name: str, channel: str, result: str, note: str = "", next_action_date: str = ""
) -> dict[str, Any]:
    return lead.log_outcome(name, channel, result, note, next_action_date)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_lead_outcomes(name: str) -> list[dict[str, Any]]:
    return lead.list_outcomes(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_duty() -> dict[str, Any]:
    return lead.my_duty()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_duty(on_duty: Any) -> dict[str, Any]:
    return lead.set_duty(_flag(on_duty))


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_on_duty() -> list[dict[str, Any]]:
    return lead.list_on_duty()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def auto_assign_lead(name: str) -> dict[str, Any]:
    return lead.auto_assign(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def reassign_lead(name: str, to_user: str) -> dict[str, Any]:
    return lead.reassign(name, to_user)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def escalate_unanswered(dry_run: Any = True) -> dict[str, Any]:
    """Leo thang lead chưa phản hồi (mặc định chỉ liệt kê). Cùng logic với job 5 phút."""
    return lead.escalate(_flag(dry_run))


# ---------------------------------------------------------------- khách
@frappe.whitelist()
@module_guard(M)
@map_errors
def customers_by_tab(tab: str = "all", search: str = "") -> list[dict[str, Any]]:
    return cust.list_customers(tab, search)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_segments() -> list[dict[str, Any]]:
    return cust.list_segments()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_segment(
    segment_name: str, rules: Any, description: str = "", is_shared: Any = 0, name: str = ""
) -> dict[str, Any]:
    return cust.save_segment(segment_name, _json(rules, []), description, is_shared, name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_segment(name: str) -> dict[str, Any]:
    return cust.delete_segment(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def preview_segment(rules: Any) -> dict[str, Any]:
    """Không ghi DB."""
    return cust.preview_segment(_json(rules, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def segment_customers(name: str) -> dict[str, Any]:
    return cust.segment_customers(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def assign_customer_owner(
    customer: str, owner_user: str = "", days: Any = None, note: str = ""
) -> dict[str, Any]:
    return cust.assign_owner(customer, owner_user, days, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def extend_customer_owner(customer: str, days: Any = None) -> dict[str, Any]:
    return cust.extend_owner(customer, days)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def release_customer_owner(customer: str) -> dict[str, Any]:
    return cust.release_owner(customer)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_customer_change(
    customer: str, field: str, new_value: str, reason: str = ""
) -> dict[str, Any]:
    return cust.request_change(customer, field, new_value, reason)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_customer_changes(status: str = "") -> list[dict[str, Any]]:
    return cust.list_changes(status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_customer_change(name: str, approve: Any, note: str = "") -> dict[str, Any]:
    return cust.decide_change(name, approve, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_customer_inline(fields: Any, force: Any = 0) -> dict[str, Any]:
    return cust.create_customer(_json(fields, {}), _flag(force))


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_provinces() -> list[str]:
    """34 tỉnh, thành sau sáp nhập (chọn khi tạo khách mới trong form deal)."""
    return cust.list_provinces()


# ---------------------------------------------------------------- phiếu kỹ thuật
@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_ticket(fields: Any) -> dict[str, Any]:
    return tick.create(_json(fields, {}))


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_tickets(scope: str = "all", status: str = "", customer: str = "") -> list[dict[str, Any]]:
    return tick.list_tickets(scope, status, customer)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_ticket(name: str) -> dict[str, Any]:
    return tick.get_ticket(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_ticket_status(
    name: str, status: str, technician: str = "", resolution: str = ""
) -> dict[str, Any]:
    return tick.set_status(name, status, technician, resolution)
