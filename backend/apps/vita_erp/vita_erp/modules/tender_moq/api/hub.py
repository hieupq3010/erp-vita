"""Endpoint Trung tâm Gom hàng MOQ và Phiên Mua chung (G072)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import pool_hub_service
from ..services.errors import map_errors

M = "mod_tender_moq"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def pool_board() -> dict[str, Any]:
    return pool_hub_service.board()


@frappe.whitelist()
@module_guard(M)
@map_errors
def pool_detail(pool: str) -> dict[str, Any]:
    return pool_hub_service.detail(pool)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_pool(
    title: str,
    pool_type: str = "INTERNAL",
    supplier: str = "",
    item: str = "",
    shipping_mode: str = "",
    importer_entity_name: str = "",
    loa_holder_ref: str = "",
    deadline: str = "",
    moq_qty: Any = 0,
    mov_amount: Any = 0,
    monthly_demand_qty: Any = 0,
    shelf_life_months: Any = 0,
    unit_fob_price: Any = 0,
) -> dict[str, Any]:
    return pool_hub_service.create_pool(
        title=title,
        pool_type=pool_type,
        supplier=supplier,
        item=item,
        shipping_mode=shipping_mode,
        importer_entity_name=importer_entity_name,
        loa_holder_ref=loa_holder_ref,
        deadline=deadline,
        moq_qty=moq_qty,
        mov_amount=mov_amount,
        monthly_demand_qty=monthly_demand_qty,
        shelf_life_months=shelf_life_months,
        unit_fob_price=unit_fob_price,
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_pool(pool: str, fields: Any) -> dict[str, Any]:
    return pool_hub_service.update_pool(pool, **_j(fields, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_commitment(pool: str, line: str, status: str) -> dict[str, Any]:
    return pool_hub_service.set_commitment(pool, line, status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_partner(
    pool: str,
    participant: str,
    qty: Any,
    fob_value: Any,
    customer: str = "",
    weight_kg: Any = 0,
    volume_cbm: Any = 0,
    status: str = "PROPOSED",
) -> dict[str, Any]:
    return pool_hub_service.add_partner(
        pool, participant, qty, fob_value, customer, weight_kg, volume_cbm, status
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_exception(pool: str) -> dict[str, Any]:
    return pool_hub_service.request_exception(pool)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def approve_exception(pool: str) -> dict[str, Any]:
    return pool_hub_service.approve_exception(pool)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def lock_and_create_po(pool: str) -> dict[str, Any]:
    return pool_hub_service.lock_and_create_po(pool)
