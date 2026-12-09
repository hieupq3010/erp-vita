"""API mỏng mod_sales: kiểm module + quyền rồi gọi service."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.sales.services import quotation_service as svc
from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, module_guard

MOD = "mod_sales"


def _can_override() -> bool:
    try:
        check(MOD, "override_price")
    except PermissionDeniedError:
        return False
    return True


@frappe.whitelist()
@module_guard(MOD)
def create_quotation(
    customer: str, lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create_quotation(
        customer, lines, bool(int(tax_inclusive)), can_override_price=_can_override()
    )


@frappe.whitelist()
@module_guard(MOD)
def update_quotation(
    name: str, lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    check(MOD, "write")
    return svc.update_quotation(
        name, lines, bool(int(tax_inclusive)), can_override_price=_can_override()
    )


@frappe.whitelist()
@module_guard(MOD)
def submit_quotation(name: str) -> dict[str, Any]:
    check(MOD, "submit")
    return svc.submit_for_approval(name)


@frappe.whitelist()
@module_guard(MOD)
def simulate_quotation(
    lines: str | list[dict[str, Any]], tax_inclusive: int | bool = 0
) -> dict[str, Any]:
    check(MOD, "read")
    return {**svc.simulate_quotation(lines, bool(int(tax_inclusive))), "simulated": True}


@frappe.whitelist()
@module_guard(MOD)
def confirm_quotation(name: str) -> dict[str, Any]:
    check(
        MOD, "submit"
    )  # xác nhận đơn là hành động cấp submit; giữ chỗ tồn đi qua StockReservationPort
    return svc.confirm_quotation(name)


@frappe.whitelist()
@module_guard(MOD)
def cancel_quotation(name: str) -> dict[str, Any]:
    check(MOD, "cancel")
    return svc.cancel_quotation(name)
