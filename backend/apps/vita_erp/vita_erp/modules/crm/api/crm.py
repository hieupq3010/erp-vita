"""Endpoint CRM: guard module -> dịch vụ (service tự kiểm quyền). Trả dict thuần."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import crm_service as svc

M = "mod_crm"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_leads(kind: str = "dang_mo", search: str = "") -> list[dict[str, Any]]:
    return svc.list_leads(kind, search)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_lead(fields: Any, auto_assign: Any = 0) -> dict[str, Any]:
    return svc.create_lead(_json(fields, {}), bool(int(auto_assign)))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_lead_status(name: str, status: str) -> dict[str, Any]:
    return svc.set_lead_status(name, status)


@frappe.whitelist()
@module_guard(M)
@map_errors
def deal_board(pipeline: str) -> dict[str, Any]:
    return svc.deal_board(pipeline)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_deal(
    title: str, customer: str, pipeline: str, lines: Any = None, manual_amount: Any = 0
) -> dict[str, Any]:
    return svc.create_deal(title, customer, pipeline, _json(lines, []), manual_amount)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def move_deal(name: str, stage: str, lost_reason: str = "", reopen: Any = 0) -> dict[str, Any]:
    return svc.move_deal(name, stage, lost_reason, bool(int(reopen)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def funnel(scope_all: Any = 0) -> dict[str, Any]:
    return svc.funnel(bool(int(scope_all)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def customer_360(customer: str) -> dict[str, Any]:
    return svc.customer_360(customer)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_convert(lead: str, opts: Any = None) -> dict[str, Any]:
    """Không ghi DB."""
    return svc.simulate_convert(lead, _json(opts, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def convert_lead(lead: str, opts: Any = None) -> dict[str, Any]:
    """Idempotent: gọi lại trả kết quả cũ, không tạo trùng."""
    return svc.convert_lead(lead, _json(opts, {}))
