"""Endpoint hồ sơ gói thầu (tạo, chi tiết 2 mức, sửa, người phụ trách/quan sát, giao việc)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import package_service as svc

M = "mod_tender_kanban"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_package(fields: Any) -> dict[str, Any]:
    return svc.create_package(_j(fields, {}))


@frappe.whitelist()
@module_guard(M)
@map_errors
def package_detail(name: str) -> dict[str, Any]:
    return svc.package_detail(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_package(name: str, fields: Any) -> dict[str, Any]:
    return svc.update_package(name, _j(fields, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_people(
    name: str, phu_trach: str = "", handler: str = "", watchers: Any = None
) -> dict[str, Any]:
    return svc.set_people(name, phu_trach, handler, _j(watchers, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def task_templates(name: str) -> list[dict[str, str]]:
    return svc.task_templates(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_tasks(name: str, rows: Any) -> dict[str, Any]:
    return svc.create_tasks(name, _j(rows, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def packages_for_customer(customer: str) -> list[dict[str, Any]]:
    return svc.packages_for_customer(customer)
