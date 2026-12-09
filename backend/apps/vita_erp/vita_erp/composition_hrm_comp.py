"""Adapter Frappe ORM cho Port của `hrm_comp` (bảng công) — thuộc composition root.

`hrm_comp` không import `hrm`/`approvals`; file này (ngoài `modules/`) đọc bảng DocType thật và gắn
vào `PortSet`. `modules.hrm_comp.services.common.ports()` dùng làm mặc định khi không có factory
đăng ký hay `frappe.conf["vita_hrm_comp_ports"]`. Chỉ nạp dữ liệu; tính công do `hrm_comp.domain`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

DEFAULT_FACTORY = "vita_erp.composition_hrm_comp:build_hrm_comp_ports"


def _d(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


class FrappeAttendance:
    def checkins(self, employee: str, start: date, end: date) -> Mapping[date, Sequence[Any]]:
        import frappe

        from vita_erp.modules.hrm_comp.domain.timesheet import Checkin

        rows = frappe.get_all(
            "Vita Checkin",
            filters={
                "employee": employee,
                "time": ["between", [start, datetime.combine(end, datetime.max.time())]],
            },
            fields=["time", "inside_geofence"],
            order_by="time asc",
            limit_page_length=100000,
            ignore_permissions=True,
        )
        out: dict[date, list[Any]] = {}
        for r in rows:
            t = r.time if isinstance(r.time, datetime) else datetime.fromisoformat(str(r.time))
            out.setdefault(t.date(), []).append(
                Checkin(t.hour * 60 + t.minute, not bool(r.inside_geofence))
            )
        return out

    def add_supplement(self, employee: str, at: datetime, reason: str, _added_by: str) -> None:
        import frappe

        frappe.get_doc(
            {
                "doctype": "Vita Checkin",
                "employee": employee,
                "time": at,
                "inside_geofence": 1,
                "geofence": f"Bổ sung: {reason}"[:140],
            }
        ).insert(ignore_permissions=True)


class FrappeLeave:
    def paid_leave(self, employee: str, start: date, end: date) -> Mapping[date, Any]:
        import frappe

        from vita_erp.modules.hrm_comp.domain.timesheet import LeavePart

        rows = frappe.get_all(
            "Vita Leave Request",
            filters={"employee": employee, "status": "Approved"},
            fields=["leave_type", "from_date", "to_date", "from_half", "to_half"],
            ignore_permissions=True,
        )
        out: dict[date, Any] = {}
        for r in rows:
            if "không lương" in (r.leave_type or "").lower():
                continue
            a, b = _d(r.from_date), _d(r.to_date)
            d = a
            while d <= b:
                if start <= d <= end:
                    if d == a and r.from_half:
                        out[d] = LeavePart.PM
                    elif d == b and r.to_half:
                        out[d] = LeavePart.AM
                    else:
                        out[d] = LeavePart.FULL
                d += timedelta(days=1)
        return out


class FrappeHolidays:
    def holidays(self, start: date, end: date) -> frozenset[date]:
        import frappe

        rows = frappe.get_all(
            "Holiday",
            filters={"holiday_date": ["between", [start, end]]},
            pluck="holiday_date",
            parent_doctype="Holiday List",
            ignore_permissions=True,
        )
        return frozenset(_d(x) for x in rows)


class FrappeExemption:
    def is_exempt(self, employee: str, on: date) -> bool:
        import frappe

        status = frappe.db.get_value("Employee", employee, "status")
        flag = frappe.db.get_value(
            "Vita Leave Balance", {"employee": employee, "year": on.year}, "exempt_from_checkin"
        )
        return status == "Active" and bool(flag)


def build_hrm_comp_ports() -> Any:
    from vita_erp.modules.approvals.services.trip_service import business_trip_port
    from vita_erp.modules.hrm_comp.ports import PortSet

    return PortSet(
        attendance=FrappeAttendance(),
        leave=FrappeLeave(),
        trips=business_trip_port(),
        holidays=FrappeHolidays(),
        exemption=FrappeExemption(),
    )
