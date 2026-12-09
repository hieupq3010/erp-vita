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
    ref_doctype: str,
    ref_name: str,
    amount: str,
    levels: Any,
    sla_hours: int = 48,
    mode: str | None = None,
) -> dict[str, Any]:
    """`levels`: [["Direct Manager"], {"approvers": ["A", "B"], "quorum": 2}, ...] (quorum tuỳ chọn,
    mặc định 1). `mode`: SEQUENTIAL (mặc định) hoặc PARALLEL."""
    check(MOD, "create")
    name = svc.submit(
        ref_doctype,
        ref_name,
        Decimal(str(amount)),
        frappe.session.user,
        _levels(levels),
        int(sla_hours),
        mode,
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


@frappe.whitelist()
@module_guard(MOD)
def submit_business_trip(trip_from: str, trip_to: str, levels: Any = None) -> dict[str, Any]:
    """Tạo phiếu công tác BUSINESS_TRIP cho chính người gọi; cấp duyệt mặc định theo cấu hình."""
    from datetime import date

    from vita_erp.vita_core.frappe_api import get_setting
    from vita_erp.vita_core.settings_defaults import as_levels

    from ..services import trip_service

    check(MOD, "create")
    chosen = (
        _levels(levels)
        if levels
        else as_levels(get_setting("vita_default_approval_levels"), "vita_default_approval_levels")
    )
    sla = int(get_setting("vita_approval_sla_hours"))
    name = trip_service.submit_business_trip(
        frappe.session.user, date.fromisoformat(trip_from), date.fromisoformat(trip_to), chosen, sla
    )
    return {"name": name}
