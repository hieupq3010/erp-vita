"""Truy cập Frappe dùng chung cho dịch vụ HRM."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import active_employee

MODULE = "mod_hrm"
_EMP_FIELDS = [
    "name",
    "branch",
    "department",
    "designation",
    "date_of_joining",
    "final_confirmation_date",
    "holiday_list",
]


def current_employee() -> Any:
    emp = active_employee(frappe.session.user, _EMP_FIELDS)  # chỉ Employee Active, chưa nghỉ việc
    if not emp:
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("no employee linked to user")
    return emp


def own_record(emp: Any) -> rbac.Record:
    return rbac.Record(owner=frappe.session.user, department=emp.department, branch=emp.branch)


def parse_date(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def to_flag(v: Any) -> bool:
    return str(v).lower() in ("1", "true", "yes")
