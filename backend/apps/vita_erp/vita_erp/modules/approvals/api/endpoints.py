"""API duyệt: controller mỏng, quyết định ở domain/services."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, module_guard

from ..services import approval_service as svc

MOD = "mod_approvals"


def _levels(levels: Any) -> list[Any]:
    return json.loads(levels) if isinstance(levels, str) else list(levels)


@frappe.whitelist()
@module_guard(MOD)
def submit_for_approval(
    ref_doctype: str, ref_name: str, amount: str, levels: Any, sla_hours: int = 48
) -> dict[str, Any]:
    check(MOD, "create")
    name = svc.submit(
        ref_doctype,
        ref_name,
        Decimal(str(amount)),
        frappe.session.user,
        _levels(levels),
        int(sla_hours),
    )
    return {"name": name}


@frappe.whitelist()
@module_guard(MOD)
def approve(name: str) -> dict[str, Any]:
    check(MOD, "approve")
    return svc.act(name, frappe.session.user, True)


@frappe.whitelist()
@module_guard(MOD)
def reject(name: str) -> dict[str, Any]:
    check(MOD, "approve")
    return svc.act(name, frappe.session.user, False)


@frappe.whitelist()
@module_guard(MOD)
def my_queue() -> dict[str, Any]:
    check(MOD, "read")
    return {"items": svc.queue_for(frappe.session.user)}


@frappe.whitelist()
@module_guard(MOD)
def create_delegation(
    delegate: str, valid_from: str, valid_to: str, reason: str = ""
) -> dict[str, Any]:
    check(MOD, "create")
    name = svc.create_delegation(frappe.session.user, delegate, valid_from, valid_to, reason)
    return {"name": name}
