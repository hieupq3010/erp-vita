# pyright: basic
"""Đọc ma trận phân quyền cho màn Cài đặt (System Manager); ghi qua upsert_position_role_matrix."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from . import default_matrix, frappe_api, rbac, registry

MATRIX = "Vita Position Role Matrix"


@frappe.whitelist()
@frappe_api.map_errors
def matrix_overview() -> dict[str, Any]:
    """Danh sách Vị trí + số dòng quyền, mẫu quyền, hằng số hành động/scope/module."""
    frappe_api.require_admin()
    positions = frappe.get_all(
        "Designation", fields=["name"], order_by="name asc", limit_page_length=500
    )
    counts: dict[str, int] = {}
    for r in frappe.get_all(MATRIX, fields=["position"], limit_page_length=20000):
        counts[r["position"]] = counts.get(r["position"], 0) + 1
    return {
        "positions": [{"name": p["name"], "grants": counts.get(p["name"], 0)} for p in positions],
        "templates": sorted(default_matrix.TEMPLATES),
        "actions": list(rbac.ACTIONS),
        "scopes": [s.value for s in rbac.Scope],
        "modules": sorted(registry.ALL_MODULES),
    }


@frappe.whitelist()
@frappe_api.map_errors
def position_matrix(position: str) -> dict[str, Any]:
    """Các dòng quyền đang lưu của một Vị trí (đọc DB thật, không đọc cache)."""
    frappe_api.require_admin()
    rows = frappe.get_all(
        MATRIX,
        filters={"position": position},
        fields=["module_id", "action", "scopes"],
        limit_page_length=5000,
    )
    grants = [
        {
            "module": r["module_id"],
            "action": r["action"],
            "scopes": [s for s in (r["scopes"] or "").replace(",", " ").split() if s],
        }
        for r in rows
    ]
    return {"position": position, "grants": grants}
