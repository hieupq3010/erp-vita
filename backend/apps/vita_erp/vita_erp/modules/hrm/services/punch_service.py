# ruff: noqa: E501
"""Nhận dữ liệu máy chấm công: HR/quản lý có quyền ghi mod_hrm; idempotent theo (người, giờ, nguồn)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import punch_import as pi
from .common import MODULE

CHECKIN = "Vita Checkin"


def import_punches(rows: list[dict[str, Any]], source: str = pi.DEFAULT_SOURCE) -> dict[str, Any]:
    check(MODULE, "write")
    src = (source or pi.DEFAULT_SOURCE).strip()[:40]
    emps = {r.get("employee") for r in rows if r.get("employee")}
    known = frozenset(
        frappe.get_all(
            "Employee", filters={"name": ["in", sorted(str(e) for e in emps)]}, pluck="name"
        )
        if emps
        else []
    )
    times: list[datetime] = []
    for r in rows:
        try:
            times.append(pi.parse_time(r.get("time")))
        except (ValueError, TypeError):
            continue
    existing: list[tuple[str, datetime, str]] = []
    if times and known:
        lo, hi = min(times), max(times) + timedelta(seconds=1)
        for c in frappe.get_all(
            CHECKIN,
            filters={"employee": ["in", sorted(known)], "time": ["between", [lo, hi]]},
            fields=["employee", "time", "source"],
            limit_page_length=0,
        ):
            existing.append((c["employee"], pi.parse_time(c["time"]), c.get("source") or ""))
    try:
        plan = pi.plan_import(rows, existing, known, frappe.utils.now_datetime(), src)
    except ValueError as e:
        raise InvalidArgumentError(str(e)) from e
    meta = {
        e["name"]: e
        for e in frappe.get_all(
            "Employee",
            filters={"name": ["in", sorted({p.employee for p in plan.create})]},
            fields=["name", "department", "branch"],
        )
    }
    for p in plan.create:
        m = meta.get(p.employee, {})
        frappe.get_doc(
            {
                "doctype": CHECKIN,
                "employee": p.employee,
                "time": p.at,
                "source": p.source,
                "inside_geofence": 1,
                "department": m.get("department"),
                "branch": m.get("branch"),
            }
        ).insert(ignore_permissions=True)  # quyền đã kiểm ở check()
    write_audit(CHECKIN, "import", "import", {"created": len(plan.create), "source": src})
    return {
        "created": len(plan.create),
        "duplicates": plan.duplicates,
        "error_count": plan.error_count,
        "errors": plan.errors,
    }
