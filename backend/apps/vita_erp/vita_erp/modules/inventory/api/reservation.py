"""API mỏng: giữ chỗ tồn. Quyền kiểm ở server trước, FE chỉ phản chiếu."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.inventory.services import reservation_service as svc
from vita_erp.vita_core.frappe_api import check, module_guard


def _out(res: Any) -> dict[str, Any]:
    return {
        "allocations": [{"lot_id": i, "qty": str(q)} for i, q in res.allocations],
        "shortage": str(res.shortage),
        "full": res.shortage == 0,
    }


@frappe.whitelist()
@module_guard("mod_inventory")
def simulate_reserve(item: str, warehouse: str, qty: str) -> dict[str, Any]:
    check("mod_inventory", "read")
    return _out(svc.simulate(item, warehouse, Decimal(qty)))


@frappe.whitelist()
@module_guard("mod_inventory")
def reserve(item: str, warehouse: str, qty: str, reserved_for: str) -> dict[str, Any]:
    check("mod_inventory", "write")
    return _out(svc.reserve(item, warehouse, Decimal(qty), reserved_for))


@frappe.whitelist()
@module_guard("mod_inventory")
def release(reserved_for: str, reason: str = "MANUAL") -> dict[str, int]:
    check("mod_inventory", "write")
    return {"released": svc.release_reservation(reserved_for, reason)}
