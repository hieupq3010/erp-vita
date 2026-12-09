"""Tiện ích dùng chung cho services (ORM Frappe)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import get_setting

from ..domain.timesheet import AttendanceRules, OutsideMode
from ..ports import PortSet, resolve_ports

# Composition root (ngoài modules/): adapter Frappe ORM thật, nạp bằng importlib.
DEFAULT_PORTS_FACTORY = "vita_erp.composition_hrm_comp:build_hrm_comp_ports"
M = "mod_hrm_comp"
TIMESHEET = "Vita Timesheet Month"
RULE = "Vita Comp Rule"
RUN = "Vita Comp Run"
POLICY = "Vita Policy"
POLICY_VERSION = "Vita Policy Version"
POLICY_ACK = "Vita Policy Ack"


def ports() -> PortSet:
    return resolve_ports(str(frappe.conf.get("vita_hrm_comp_ports") or "") or DEFAULT_PORTS_FACTORY)


def parse_period(period: str) -> tuple[int, int]:
    try:
        y, m = period.split("-")
        year, month = int(y), int(m)
    except ValueError as e:
        raise InvalidArgumentError("period must be YYYY-MM") from e
    if not (2000 <= year <= 2100 and 1 <= month <= 12):
        raise InvalidArgumentError("period out of range")
    return year, month


def attendance_rules() -> AttendanceRules:
    """Đọc theo Vita ERP Settings -> frappe.conf -> mặc định; thiếu cấu hình không crash."""
    eff = get_setting("timesheet_effective_from")
    mode = get_setting("timesheet_outside_mode")
    try:
        outside = OutsideMode(str(mode)) if mode else OutsideMode.ONLY_WITH_TRIP
    except ValueError:
        outside = OutsideMode.ONLY_WITH_TRIP
    return AttendanceRules(
        effective_from=date.fromisoformat(str(eff)) if eff else None, outside_mode=outside
    )


def current_employee() -> str | None:
    filters = {"user_id": frappe.session.user, "status": "Active"}
    name = frappe.db.get_value("Employee", filters, "name")
    return str(name) if name else None


def subtree(employee: str) -> frozenset[str]:
    """Cây nhóm con theo Employee.reports_to (BFS, chống vòng)."""
    seen: set[str] = set()
    frontier = [employee]
    while frontier:
        rows = frappe.get_all(
            "Employee", filters={"reports_to": ["in", frontier], "status": "Active"}, pluck="name"
        )
        frontier = [str(r) for r in rows if str(r) not in seen and str(r) != employee]
        seen.update(frontier)
    return frozenset(seen)


def employee_row(employee: str) -> Any:
    row = frappe.db.get_value(
        "Employee", employee,
        ["name", "employee_name", "department", "branch", "designation", "user_id"], as_dict=True,
    )  # fmt: skip
    if not row:
        raise NotFoundError("employee")
    return row


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def dec(v: Any) -> Decimal:
    return Decimal(str(v))
