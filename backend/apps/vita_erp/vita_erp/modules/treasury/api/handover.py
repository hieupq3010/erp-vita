# ruff: noqa: E501
"""Endpoint bàn giao tiền thủ kho: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import handover_service as svc

M = "mod_treasury"


def _json(v: Any) -> Any:
    return frappe.parse_json(v) if isinstance(v, str) else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def handover_options() -> dict[str, Any]:
    return svc.options()


@frappe.whitelist()
@module_guard(M)
@map_errors
def handover_list(status: str = "") -> dict[str, Any]:
    return svc.list_handovers(status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def handover_create(
    warehouse: str, owner_party: str, items: Any, ship_advance: str, receiver: str, note: str = ""
) -> dict[str, Any]:
    return svc.create_handover(warehouse, owner_party, _json(items), ship_advance, receiver, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def handover_confirm(name: str, photo_ref: str) -> dict[str, Any]:
    return svc.confirm_handover(name, photo_ref)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def handover_cancel(name: str) -> dict[str, Any]:
    return svc.cancel_handover(name)
