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
from vita_erp.vita_core.frappe_api import check, module_guard

MOD = "mod_retail"


def _allowed(action: str) -> bool:
    try:
        check(MOD, action)
    except PermissionDeniedError:
        return False
    return True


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
def price_for_order(customer: str, lines: str | list[dict[str, Any]]) -> dict[str, Any]:
    return _price(customer, lines)


@frappe.whitelist()
@module_guard(MOD)
def simulate_order(customer: str, lines: str | list[dict[str, Any]]) -> dict[str, Any]:
    """Giống price_for_order, không ghi DB."""
    return {**_price(customer, lines), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
def my_accumulation(customer: str, program: str, date_from: str, date_to: str) -> dict[str, Any]:
    check(MOD, "read")
    return accumulation_service.customer_accumulation(customer, program, (date_from, date_to))


@frappe.whitelist()
@module_guard(MOD)
def simulate_commission(order_name: str) -> dict[str, Any]:
    check(MOD, "view_cost_margin")  # hoa hồng lộ biên lợi nhuận
    return {**commission_service.simulate_commission_for(order_name), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
def compute_commission(order_name: str) -> dict[str, Any]:
    check(MOD, "write")
    check(MOD, "view_cost_margin")
    return commission_service.compute_commission_for(order_name)
