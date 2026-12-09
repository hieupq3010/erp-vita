"""Endpoint màn Thầu/MOQ (Control Tower, hợp đồng + phụ lục, Lot Inspector, Min/Max, rổ + sổ mua chung)."""

# ruff: noqa: E501
from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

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
def control_tower() -> dict[str, Any]:
    return svc.control_tower()


@frappe.whitelist()
@module_guard(M)
@map_errors
def contract_detail(tender: str) -> dict[str, Any]:
    return svc.contract_detail(tender)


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
def call_off_workspace() -> dict[str, Any]:
    return svc.call_off_workspace()


@frappe.whitelist()
@module_guard(M)
@map_errors
def explain_lots(
    item: str, qty: Any, delivery_date: str, requirement: Any = None
) -> dict[str, Any]:
    return svc.explain_lots(item, qty, delivery_date, _j(requirement))


@frappe.whitelist()
@module_guard(M)
@map_errors
def minmax_board() -> list[dict[str, Any]]:
    return svc.minmax_board()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_rule(item: str, strategy: str = "MTS_MIN_MAX", reorder_level: Any = 0, max_qty: Any = 0, warehouse: str = "", lead_production: Any = 0, lead_transit_sea: Any = 0, lead_transit_air: Any = 0, lead_customs_qc: Any = 0, lead_buffer: Any = 0, required_date: str = "") -> dict[str, Any]:  # fmt: skip
    return svc.save_rule(item, strategy, reorder_level, max_qty, warehouse, int(lead_production), int(lead_transit_sea), int(lead_transit_air), int(lead_customs_qc), int(lead_buffer), required_date)  # fmt: skip


@frappe.whitelist()
@module_guard(M)
@map_errors
def pool_list() -> list[dict[str, Any]]:
    return svc.pool_list()


@frappe.whitelist()
@module_guard(M)
@map_errors
def pool_basket(pool: str) -> dict[str, Any]:
    return svc.pool_basket(pool)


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


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def lock_pool_saved(pool: str) -> dict[str, Any]:
    return svc.lock_pool_saved(pool)
