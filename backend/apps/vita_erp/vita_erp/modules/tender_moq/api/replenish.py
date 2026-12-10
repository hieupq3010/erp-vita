"""Endpoint Bổ sung hàng: hàng đợi Nhu cầu Mua hợp nhất + cấu hình Min/Max và gợi ý (G072)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import demand_service, replenish_service
from ..services.errors import map_errors

M = "mod_tender_moq"


@frappe.whitelist()
@module_guard(M)
@map_errors
def demand_queue() -> dict[str, Any]:
    return demand_service.queue()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def verify_stock(demand: str, actual_qty: Any = None) -> dict[str, Any]:
    return demand_service.verify_stock(demand, actual_qty)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_po(demand: str) -> dict[str, Any]:
    return demand_service.create_po(demand)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_to_pool(demand: str, pool: str = "") -> dict[str, Any]:
    return demand_service.add_to_pool(demand, pool)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def submit_air(demand: str) -> dict[str, Any]:
    return demand_service.submit_air(demand)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def approve_air(demand: str) -> dict[str, Any]:
    return demand_service.approve_air(demand)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def run_auto_reorder() -> dict[str, Any]:
    return demand_service.run_auto_reorder()


@frappe.whitelist()
@module_guard(M)
@map_errors
def rules_board() -> dict[str, Any]:
    return replenish_service.board()


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_suggestion(rule: str) -> dict[str, Any]:
    return replenish_service.simulate_suggestion(rule)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def apply_suggestion(rule: str) -> dict[str, Any]:
    return replenish_service.apply_suggestion(rule)
