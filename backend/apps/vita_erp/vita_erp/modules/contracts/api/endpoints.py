"""API hợp đồng: controller mỏng."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, module_guard

from ..services import contract_service as svc

MOD = "mod_contracts"


@frappe.whitelist()
@module_guard(MOD)
def create_contract(
    title: str, party: str, value: str, start_date: str, end_date: str | None = None
) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create(title, party, value, start_date, end_date)


@frappe.whitelist()
@module_guard(MOD)
def activate_contract(name: str) -> dict[str, Any]:
    check(MOD, "write")
    return svc.activate(name)


@frappe.whitelist()
@module_guard(MOD)
def terminate_contract(name: str) -> dict[str, Any]:
    check(MOD, "write")
    return svc.terminate(name)


@frappe.whitelist()
@module_guard(MOD)
def expire_contract_manually(name: str, reason: str) -> dict[str, Any]:
    # `lock_unlock`: kết thúc hiệu lực sớm/thủ công là thao tác khoá vòng đời, nặng hơn `write`
    # (sửa/kích hoạt/chấm dứt thường). Ghi audit trong service.
    check(MOD, "lock_unlock")
    return svc.expire_manually(name, reason)
