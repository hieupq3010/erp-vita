"""Endpoint Thầu/MOQ: phụ lục, Lot Inspector, lưu quy tắc Min/Max, dòng rổ + sổ mua chung."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import replenish_service
from ..services import tower_service as svc
from ..services.errors import map_errors

M = "mod_tender_moq"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_annex(tender: str, delta_qty: Any) -> dict[str, Any]:
    return svc.simulate_annex(tender, delta_qty)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_annex(
    tender: str, annex_no: str, delta_qty: Any, note: str = "", signed_on: str = ""
) -> dict[str, Any]:
    return svc.add_annex(tender, annex_no, delta_qty, note, signed_on)


@frappe.whitelist()
@module_guard(M)
@map_errors
def explain_lots(
    item: str, qty: Any, delivery_date: str, requirement: Any = None
) -> dict[str, Any]:
    return svc.explain_lots(item, qty, delivery_date, _j(requirement))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_rule(item: str, strategy: str = "MTS_MIN_MAX", reorder_level: Any = 0, max_qty: Any = 0, warehouse: str = "", lead_production: Any = 0, lead_transit_sea: Any = 0, lead_transit_air: Any = 0, lead_customs_qc: Any = 0, lead_buffer: Any = 0, required_date: str = "", moq_qty: Any = 0, supplier: str = "", service_level_z: Any = 0) -> dict[str, Any]:  # fmt: skip
    return replenish_service.save_rule(item, strategy, reorder_level, max_qty, warehouse, lead_production, lead_transit_sea, lead_transit_air, lead_customs_qc, lead_buffer, required_date, moq_qty, supplier, service_level_z)  # fmt: skip


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_pool_lines(pool: str, lines: Any) -> dict[str, Any]:
    return svc.save_pool_lines(pool, _j(lines, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_landed_cost(pool: str, amount: Any, method: str) -> dict[str, Any]:
    return svc.simulate_landed_cost(pool, amount, method)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_landed_cost(pool: str, cost_type: str, amount: Any, method: str) -> dict[str, Any]:
    return svc.post_landed_cost(pool, cost_type, amount, method)
