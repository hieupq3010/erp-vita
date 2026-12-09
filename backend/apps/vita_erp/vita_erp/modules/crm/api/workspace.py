# ruff: noqa: E501
"""Endpoint không gian làm việc CRM: chi tiết, danh sách khách/liên hệ, thùng rác. Mỏng: guard -> service."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import import_service as imp_svc
from ..services import sla_service as sla_svc
from ..services import workspace_service as svc

M = "mod_crm"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_lead(name: str) -> dict[str, Any]:
    return svc.get_lead(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_lead(name: str, fields: Any) -> dict[str, Any]:
    return svc.update_lead(name, _json(fields, {}))


@frappe.whitelist()
@module_guard(M)
@map_errors
def pipelines() -> list[dict[str, Any]]:
    return svc.pipelines()


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_deals(
    search: str = "", pipeline: str = "", status: str = "", mine: Any = 0
) -> list[dict[str, Any]]:
    return svc.list_deals(search, pipeline, status, bool(int(mine)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_deal(name: str) -> dict[str, Any]:
    return svc.get_deal(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_customers(search: str = "") -> list[dict[str, Any]]:
    return svc.list_customers(search)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_contacts(search: str = "", customer: str = "") -> list[dict[str, Any]]:
    return svc.list_contacts(search, customer)


@frappe.whitelist()
@module_guard(M)
@map_errors
def customer_tabs(customer: str) -> dict[str, Any]:
    return svc.customer_tabs(customer)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def soft_delete(kind: str, name: str, reason: str) -> dict[str, Any]:
    return svc.soft_delete(kind, name, reason)


@frappe.whitelist()
@module_guard(M)
@map_errors
def trash_list(kind: str = "all") -> list[dict[str, Any]]:
    return svc.trash_list(kind)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def restore(kind: str, name: str) -> dict[str, Any]:
    return svc.restore(kind, name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def purge(kind: str, name: str) -> dict[str, Any]:
    return svc.purge(kind, name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def scan_overdue_deals(dry_run: Any = True) -> dict[str, Any]:
    """Quét deal quá hạn SLA (mặc định chỉ liệt kê, không ghi)."""
    flag = dry_run if isinstance(dry_run, bool) else str(dry_run).lower() not in ("0", "false", "")
    return sla_svc.scan(flag)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def import_leads(rows: Any, dry_run: Any = True) -> dict[str, Any]:
    """Nhập lead từ Bitrix/Odoo/CSV: dry-run mặc định, commit khi dry_run=0."""
    flag = dry_run if isinstance(dry_run, bool) else str(dry_run).lower() not in ("0", "false", "")
    return imp_svc.import_leads(_json(rows, []), flag)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def reopen_deal(name: str) -> dict[str, Any]:
    return sla_svc.reopen(name)
