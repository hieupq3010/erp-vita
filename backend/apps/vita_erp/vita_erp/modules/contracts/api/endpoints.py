"""API hợp đồng: controller mỏng. Endpoint nhận tên hợp đồng nạp bản ghi từ DB và kiểm quyền theo
phạm vi của chính hợp đồng (chặn IDOR)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, map_errors, module_guard, record_of

from ..services import contract_service as svc

MOD = "mod_contracts"


def _check(action: str, name: str) -> None:
    check(MOD, action, record_of(svc.DOCTYPE, name))


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def create_contract(
    title: str, party: str, value: str, start_date: str, end_date: str | None = None
) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create(title, party, value, start_date, end_date)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def activate_contract(name: str) -> dict[str, Any]:
    _check("write", name)
    return svc.activate(name)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def terminate_contract(name: str) -> dict[str, Any]:
    _check("write", name)
    return svc.terminate(name)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def expire_contract_manually(name: str, reason: str) -> dict[str, Any]:
    # `lock_unlock`: kết thúc hiệu lực sớm/thủ công là thao tác khoá vòng đời, nặng hơn `write`
    # (sửa/kích hoạt/chấm dứt thường). Ghi audit trong service.
    _check("lock_unlock", name)
    return svc.expire_manually(name, reason)
