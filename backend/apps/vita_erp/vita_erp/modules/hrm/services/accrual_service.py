"""Scheduler hằng tháng: cộng dồn phép (accrued_ytd), chuyển phép tồn, hết hạn 31/03."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import _requested_modules
from vita_erp.vita_core.ports_registry import get_ports

from ..domain.attendance import DayInput, compute_day
from ..domain.leave_balance import (
    LeaveSettings,
    MonthAttendance,
    accrued_ytd,
    annual_entitlement,
    carry_over_effective,
    is_exempt_designation,
    month_entitled_ratio,
    remaining,
)
from .leave_service import BALANCE_DT, balance_row, load_settings
from .logic import (
    carry_used_proxy,
    completed_months,
    day_leave_code,
    tenure_years,
    to_dec,
    working_days_in_month,
    year_start_carry,
)


def _month_ratios(
    emp: Any, year: int, months: range, exempt: bool = False
) -> list[MonthAttendance]:
    """Tỷ lệ công hưởng phép từng tháng: Vita Checkin + nghỉ đã duyệt + lễ + công tác đã duyệt.

    Miễn chấm công và đang làm việc -> tháng tính đủ công chuẩn."""
    start = datetime(year, 1, 1)
    punches: dict[date, list[datetime]] = {}
    for t in frappe.get_all(
        "Vita Checkin",
        filters={"employee": emp.name, "time": ["between", [start, datetime(year + 1, 1, 1)]]},
        pluck="time",
    ):
        punches.setdefault(t.date(), []).append(t)
    leaves = frappe.get_all(
        "Vita Leave Request",
        filters={"employee": emp.name, "status": "Approved", "from_date": ["<=", f"{year}-12-31"]},
        fields=["from_date", "to_date", "from_half", "to_half"],
    )
    holidays: set[date] = set()
    if emp.holiday_list:
        holidays = set(
            frappe.get_all("Holiday", filters={"parent": emp.holiday_list}, pluck="holiday_date")
        )
    trips: frozenset[date] = frozenset()
    if len(months) > 0:
        last_day = calendar.monthrange(year, months[-1])[1]
        trips = get_ports().business_trip.approved_trip_days(
            emp.name, date(year, months[0], 1), date(year, months[-1], last_day)
        )
    confirm = emp.final_confirmation_date
    out: list[MonthAttendance] = []
    active = emp.get("status", "Active") == "Active"
    for m in months:
        checkin = paid_leave = holiday = trip = Decimal(0)
        d = date(year, m, 1)
        while d.month == m:
            if d.weekday() < 5:
                r = compute_day(
                    DayInput(
                        day=d,
                        punches=tuple(punches.get(d, ())),
                        holiday=d in holidays,
                        on_trip=d in trips,
                        leave=day_leave_code(d, leaves),
                    )
                )
                if d in holidays:
                    holiday += r.cong
                elif d in trips:
                    trip += r.cong
                else:
                    checkin += r.cong
                paid_leave += r.cong_leave
            d += timedelta(days=1)
        ratio = month_entitled_ratio(
            checkin, paid_leave, holiday, trip, working_days_in_month(year, m), exempt, active
        )
        probation = bool(confirm and date(year, m, 28) < confirm)
        out.append(MonthAttendance(ratio, probation))
    return out


def _carry_for(emp: str, year: int, s: LeaveSettings) -> Decimal:
    prev = balance_row(emp, year - 1, lock=False, create=False)
    if prev is None:
        return Decimal(0)
    rem = remaining(
        to_dec(prev.carryover),
        to_dec(prev.accrued_ytd),
        to_dec(prev.approved_used),
        to_dec(prev.pending_reserved),
    )
    return year_start_carry(rem, s.carry_over_max)


def recompute_leave_balances(today: date | None = None) -> int:
    """Hook scheduler (monthly). Trả số nhân viên đã cập nhật. Idempotent."""
    if not registry.effective_state(_requested_modules()).get("mod_hrm", False):
        return 0
    today = today or frappe.utils.getdate()
    year, months = completed_months(today)
    s = load_settings()
    n = 0
    for emp in frappe.get_all(
        "Employee",
        filters={"status": "Active"},
        fields=[
            "name",
            "date_of_joining",
            "final_confirmation_date",
            "holiday_list",
            "department",
            "branch",
            "designation",
            "status",
        ],
    ):
        ent = annual_entitlement(s, tenure_years(emp.date_of_joining, today))
        confirmed = bool(emp.final_confirmation_date and emp.final_confirmation_date <= today)
        row = balance_row(emp.name, year, lock=True, create=False)
        # cờ miễn chấm công: vị trí thuộc danh sách miễn, hoặc đã được bật tay trên dòng quỹ
        exempt = is_exempt_designation(s, emp.designation) or bool(
            row is not None and row.get("exempt_from_checkin")
        )
        accrued = accrued_ytd(s, ent, _month_ratios(emp, year, months, exempt), confirmed)
        if row is None:
            row = frappe.get_doc(
                {
                    "doctype": BALANCE_DT,
                    "employee": emp.name,
                    "year": year,
                    "carryover": float(_carry_for(emp.name, year, s)),
                    "department": emp.department,
                    "branch": emp.branch,
                    "exempt_from_checkin": int(exempt),
                }
            ).insert(ignore_permissions=True)
        raw = to_dec(row.carryover)
        # sau hạn 31/03 chỉ giữ phần tồn đã dùng; lần chạy sau vẫn cho cùng kết quả
        row.carryover = float(
            carry_over_effective(
                s, raw, carry_used_proxy(raw, to_dec(row.approved_used)), today, year
            )
        )
        row.accrued_ytd = float(accrued)
        row.exempt_from_checkin = int(exempt)
        row.save(ignore_permissions=True)
        n += 1
    return n
