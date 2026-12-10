"""Endpoint báo cáo kế toán: chỉ đọc/xuất, guard module -> map_errors -> service."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import report_service as svc

M = "mod_accounting_reports"


@frappe.whitelist()
@module_guard(M)
@map_errors
def run_report(
    name: str, company: str, start: str, end: str, group: str = "item"
) -> dict[str, Any]:
    return svc.run(name, company, start, end, group)


@frappe.whitelist()
@module_guard(M)
@map_errors
def export_report(
    name: str, company: str, start: str, end: str, fmt: str = "csv", group: str = "item"
) -> dict[str, Any]:
    return svc.export(name, company, start, end, fmt, group)
