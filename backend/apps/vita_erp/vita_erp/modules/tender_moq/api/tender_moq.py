"""Endpoint Thầu/MOQ: guard module -> dịch vụ (service tự `check` quyền). Trả dict thuần."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import pool_service, stock_service, tender_service
from ..services.errors import map_errors

M = "mod_tender_moq"


def _json(v: Any) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else None
    return v


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_call_off(tender: str, qty: Any) -> dict[str, Any]:
    """Không ghi DB. Vượt hạn mức -> 409 ERR_TENDER_QUOTA_EXCEEDED."""
    return tender_service.simulate_call_off(tender, qty)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_call_off(
    tender: str,
    qty: Any = None,
    delivery_date: str = "",
    lines: Any = None,
    hospital_doc_ref: str = "",
    dispatch_text: str = "",
) -> dict[str, Any]:
    return tender_service.create_call_off(
        tender, qty, delivery_date, _json(lines), hospital_doc_ref, dispatch_text
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel_call_off(name: str) -> dict[str, Any]:
    return tender_service.cancel_call_off(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def reserve_stock(
    item: str, qty: Any, delivery_date: str, requirement: Any = None
) -> dict[str, Any]:
    return stock_service.reserve_stock(item, qty, delivery_date, _json(requirement))


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_reserve_stock(
    item: str, qty: Any, delivery_date: str, requirement: Any = None
) -> dict[str, Any]:
    """Không ghi DB: cho biết lô nào được giữ và phần thiếu."""
    return stock_service.reserve_stock(item, qty, delivery_date, _json(requirement), write=False)


@frappe.whitelist()
@module_guard(M)
@map_errors
def lead_time_status(
    required_date: str,
    production: Any = 0,
    transit_sea: Any = 0,
    transit_air: Any = 0,
    customs_qc: Any = 0,
    internal_buffer: Any = 0,
) -> dict[str, Any]:
    return pool_service.lead_time_status(
        required_date, production, transit_sea, transit_air, customs_qc, internal_buffer
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def lock_pool(
    pool: str, total_qty: Any = None, total_amount: Any = None, lines: Any = None
) -> dict[str, Any]:
    return pool_service.lock_pool(pool, total_qty, total_amount, _json(lines))
