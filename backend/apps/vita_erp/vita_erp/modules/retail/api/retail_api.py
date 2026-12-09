"""API mỏng mod_retail: kiểm module + quyền rồi gọi service."""

from __future__ import annotations

import json
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.services import (
    accumulation_service,
    commission_service,
    pricing_service,
)
from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, map_errors, module_guard, record_of

MOD = "mod_retail"


def _allowed(action: str) -> bool:
    try:
        check(MOD, action)
    except PermissionDeniedError:
        return False
    return True


def _check_record(action: str, doctype: str, name: str) -> None:
    """Kiểm quyền theo bản ghi ERPNext (Customer, Sales Order): chỉ có `owner` làm phạm vi, nên
    OWN_ONLY/COMPANY_ALL khớp còn DEPARTMENT/BRANCH_WAREHOUSE từ chối (không có cột để so)."""
    check(MOD, action, record_of(doctype, name, scope_fields=()))


def _lines(raw: str | list[dict[str, Any]]) -> list[dict[str, Any]]:
    return json.loads(raw) if isinstance(raw, str) else raw


def _price(customer: str, lines: str | list[dict[str, Any]]) -> dict[str, Any]:
    check(MOD, "read")
    return pricing_service.price_lines(
        customer,
        _lines(lines),
        can_override_price=_allowed("override_price"),
        can_view_cost=_allowed("view_cost_margin"),
    )


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def price_for_order(customer: str, lines: str | list[dict[str, Any]]) -> dict[str, Any]:
    return _price(customer, lines)


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def simulate_order(customer: str, lines: str | list[dict[str, Any]]) -> dict[str, Any]:
    """Giống price_for_order, không ghi DB."""
    return {**_price(customer, lines), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def my_accumulation(customer: str, program: str, date_from: str, date_to: str) -> dict[str, Any]:
    # Chỉ khách hàng nằm trong phạm vi đọc của người gọi (OWN_ONLY: khách do chính họ tạo)
    check(MOD, "read")
    _check_record("read", "Customer", customer)
    return accumulation_service.customer_accumulation(customer, program, (date_from, date_to))


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def simulate_commission(order_name: str) -> dict[str, Any]:
    _check_record("view_cost_margin", "Sales Order", order_name)  # hoa hồng lộ biên lợi nhuận
    return {**commission_service.simulate_commission_for(order_name), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def compute_commission(order_name: str) -> dict[str, Any]:
    _check_record("write", "Sales Order", order_name)
    _check_record("view_cost_margin", "Sales Order", order_name)
    return commission_service.compute_commission_for(order_name)
