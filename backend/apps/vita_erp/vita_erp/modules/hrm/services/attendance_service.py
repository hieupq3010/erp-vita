"""Check-in offline + chấm công ngày (tính lại từ dữ liệu gốc, không lưu kết quả)."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check
from vita_erp.vita_core.ports_registry import get_ports

from ..domain.attendance import DayInput, compute_day
from ..domain.attendance_config import DEFAULT_OUTSIDE_MODE, outside_blocks
from ..domain.geofence import check_geofence
from . import geocode
from .common import MODULE, current_employee, own_record, parse_date
from .logic import day_leave_code, select_fences, validate_checkin

_FENCE_FIELDS = ["geofence_name", "lat", "lng", "radius_m", "branch"]


def _outside_mode() -> str:
    try:
        doc = frappe.get_cached_doc("Vita HRM Settings")
        return str(doc.get("outside_mode") or DEFAULT_OUTSIDE_MODE)
    except Exception:  # thiếu cấu hình không được làm hỏng chấm công
        return DEFAULT_OUTSIDE_MODE


def checkin(lat: Any, lng: Any, accuracy: Any = None) -> dict[str, Any]:
    emp = current_employee()
    check(MODULE, "create", own_record(emp))
    la, ln, acc = validate_checkin(lat, lng, accuracy)
    # Toàn bộ kiểm bán kính offline (Haversine) trên Vita Geofence; không gọi geocoder ngoài.
    fences = select_fences(frappe.get_all("Vita Geofence", fields=_FENCE_FIELDS), emp.branch)
    res = check_geofence(la, ln, fences)
    if outside_blocks(_outside_mode(), res.inside, bool(fences)):
        raise InvalidArgumentError(
            "Bạn đang ở ngoài văn phòng: cấu hình không cho chấm công ngoài vùng."
        )
    dist = res.distance_m if math.isfinite(res.distance_m) else 0.0
    doc = frappe.get_doc(
        {
            "doctype": "Vita Checkin",
            "employee": emp.name,
            "time": frappe.utils.now_datetime(),
            "lat": la,
            "lng": ln,
            "accuracy_m": acc,
            "inside_geofence": int(res.inside),
            "geofence": res.nearest or "",
            "distance_m": dist,
            "department": emp.department,
            "branch": emp.branch,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở check()
    geocoded = geocode.enqueue_reverse_geocode(doc.name, la, ln)
    return {
        "name": doc.name,
        "inside_geofence": res.inside,
        "geofence": res.nearest,
        "distance_m": round(dist, 1),
        "geocoding_queued": geocoded,
    }


def approved_leave_rows(employee: str, day: date) -> list[dict[str, Any]]:
    return frappe.get_all(
        "Vita Leave Request",
        filters={
            "employee": employee,
            "status": "Approved",
            "from_date": ["<=", day],
            "to_date": [">=", day],
        },
        fields=["from_date", "to_date", "from_half", "to_half"],
    )


def is_holiday(emp: Any, day: date) -> bool:
    if not emp.holiday_list:
        return False
    return bool(frappe.db.exists("Holiday", {"parent": emp.holiday_list, "holiday_date": day}))


def my_day(day: Any = None) -> dict[str, Any]:
    emp = current_employee()
    check(MODULE, "read", own_record(emp))
    d = parse_date(day) if day else frappe.utils.getdate()
    start = datetime.combine(d, datetime.min.time())
    punches = frappe.get_all(
        "Vita Checkin",
        filters={"employee": emp.name, "time": ["between", [start, start + timedelta(days=1)]]},
        pluck="time",
    )
    now = frappe.utils.now_datetime()
    res = compute_day(
        DayInput(
            day=d,
            punches=tuple(punches),
            holiday=is_holiday(emp, d),
            on_trip=d in get_ports().business_trip.approved_trip_days(emp.name, d, d),
            leave=day_leave_code(d, approved_leave_rows(emp.name, d)),
            now=now if d >= now.date() else None,
        )
    )
    return {
        "date": d.isoformat(),
        "status": res.status,
        "cong": str(res.cong),
        "cong_leave": str(res.cong_leave),
        "late_min": res.late_min,
        "early_min": res.early_min,
        "hours": str(res.hours.quantize(Decimal("0.01"))),
        "needs_explanation": res.needs_explanation,
        "punches": len(punches),
    }
