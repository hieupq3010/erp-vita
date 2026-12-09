"""API mỏng mod_sales: kiểm module + quyền (theo phạm vi của chính báo giá) rồi gọi service."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.sales.services import quotation_service as svc
from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, map_errors, module_guard, record_of

MOD = "mod_sales"


def _can_override() -> bool:
    try:
        check(MOD, "override_price")
    except PermissionDeniedError:
        return False
    return True


def _check(action: str, name: str) -> None:
    check(MOD, action, record_of(svc.DOCTYPE, name))


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def create_quotation(
    customer: str, lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create_quotation(
        customer, lines, bool(int(tax_inclusive)), can_override_price=_can_override()
    )


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def update_quotation(
    name: str, lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    _check("write", name)
    return svc.update_quotation(
        name, lines, bool(int(tax_inclusive)), can_override_price=_can_override()
    )


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def submit_quotation(name: str) -> dict[str, Any]:
    _check("submit", name)
    return svc.submit_for_approval(name)


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def simulate_quotation(
    lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    check(MOD, "read")
    return {**svc.simulate_quotation(lines, bool(int(tax_inclusive))), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def confirm_quotation(name: str) -> dict[str, Any]:
    # xác nhận đơn là hành động cấp submit; giữ chỗ tồn đi qua StockReservationPort
    _check("submit", name)
    return svc.confirm_quotation(name)


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def cancel_quotation(name: str) -> dict[str, Any]:
    _check("cancel", name)
    return svc.cancel_quotation(name)
