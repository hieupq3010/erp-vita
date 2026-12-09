"""Endpoint Kanban gói thầu (mỏng): guard module -> dịch vụ."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import kanban_service as svc

M = "mod_tender_kanban"


@frappe.whitelist()
@module_guard(M)
@map_errors
def board(
    kind: str = "tat_ca", search: str = "", hospital: str = "", sla: str = "", owner: str = ""
) -> dict[str, Any]:
    return svc.board(kind, search, hospital, sla, owner)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def move(name: str, column: str, ket_qua: str = "", trang_thai: str = "") -> dict[str, Any]:
    return svc.move(name, column, ket_qua, trang_thai)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_move(
    name: str, column: str, ket_qua: str = "", trang_thai: str = ""
) -> dict[str, Any]:
    """Không ghi DB."""
    return svc.simulate_move(name, column, ket_qua, trang_thai)
