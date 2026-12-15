"""Dịch vụ bảng công: tổng hợp, chốt/khóa kỳ, bổ sung lần chấm, xuất bảng."""

from __future__ import annotations

import base64
import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import can, check, write_audit
from vita_erp.vita_core.rbac import Record

from ..domain import timesheet as ts
from ..domain import xlsx_export
from . import common as c


def _state(period: str, *, for_update: bool = False) -> ts.PeriodState:
    if not frappe.db.exists(c.TIMESHEET, period):
        return ts.PeriodState.OPEN
    doc = (
        frappe.get_doc(c.TIMESHEET, period, for_update=True)
        if for_update
        else frappe.get_doc(c.TIMESHEET, period)
    )
    return ts.PeriodState(str(doc.state))


def _month_summary(employee: str, year: int, month: int) -> ts.MonthSummary:
    rules = c.attendance_rules()
    ports = c.ports()
    days = ts.month_days(year, month)
    start, end = days[0], days[-1]
    checks = ports.attendance.checkins(employee, start, end)
    leaves = ports.leave.paid_leave(employee, start, end)
    trips = ports.trips.approved_trip_days(employee, start, end)
    holidays = ports.holidays.holidays(start, end)
    row = c.employee_row(employee)
    exempt = ports.exemption.is_exempt(employee, end)
    outside_positions = {str(p) for p in (frappe.conf.get("vita_outside_checkin_positions") or [])}
    allowed_outside = str(row.designation or "") in outside_positions
    inputs = {
        d: ts.DayInput(
            d, tuple(checks.get(d, ())), d in holidays, d in trips, leaves.get(d), exempt,
            allowed_outside,
        )
        for d in days
    }  # fmt: skip
    now = datetime.now()
    return ts.build_month(
        employee, year, month, inputs, rules,
        today=now.date(), now_minute=now.hour * 60 + now.minute,
    )  # fmt: skip


def _summary_dict(s: ts.MonthSummary, *, with_days: bool) -> dict[str, Any]:
    d: dict[str, Any] = {
        k: (v if isinstance(v, int | str) else str(v)) for k, v in asdict(s).items() if k != "days"
    }
    if with_days:
        d["days"] = [
            {"day": r.day.isoformat(), "status": r.status.value, "counted": str(r.counted),
             "cong_phep": str(r.cong_phep), "gio_lam": str(r.gio_lam), "phut_muon": r.phut_muon,
             "phut_som": r.phut_som, "can_giai_trinh": r.can_giai_trinh, "outside": r.outside_flag}
            for r in s.days
        ]  # fmt: skip
    return d


def _assert_can_view(employee: str) -> None:
    """Tự xem mình; trưởng phòng xem cây nhóm con; còn lại theo scope của ma trận."""
    me = c.current_employee()
    row = c.employee_row(employee)
    if me == employee:
        check(
            c.M,
            "read",
            Record(
                owner=str(row.user_id or frappe.session.user),
                department=row.department,
                branch=row.branch,
            ),
        )  # kèm phòng ban/chi nhánh: vị trí chỉ có scope DEPARTMENT/BRANCH vẫn xem công của mình
    elif me is not None and employee in c.subtree(me):
        check(c.M, "read")
    else:
        check(c.M, "read", Record(owner=str(row.user_id or ""), department=row.department))


def _snapshot(period: str) -> dict[str, Any]:
    if _state(period) is ts.PeriodState.OPEN:
        return {}
    snap: dict[str, Any] = json.loads(frappe.get_doc(c.TIMESHEET, period).snapshot or "{}")
    return snap


def month_sheet(employee: str, period: str) -> dict[str, Any]:
    _assert_can_view(employee)
    year, month = c.parse_period(period)
    state = _state(period)
    snap = _snapshot(period)
    if employee in snap:  # đã chốt: trả bản chụp, không tính lại
        return {"state": state.value, "summary": snap[employee], "frozen": True}
    s = _month_summary(employee, year, month)
    return {"state": state.value, "summary": _summary_dict(s, with_days=True), "frozen": False}


def my_month(period: str) -> dict[str, Any]:
    """Bảng công cá nhân của người đang đăng nhập (lưới tháng): thêm mã nhân viên vào kết quả."""
    me = c.current_employee()
    if me is None:
        raise InvalidArgumentError("NO_EMPLOYEE_FOR_USER")
    out = month_sheet(me, period)
    out["employee"] = me
    out["employee_name"] = str(c.employee_row(me).employee_name or me)
    return out


def day_punches(employee: str, day: str) -> dict[str, Any]:
    """Các lần chấm trong một ngày (giờ do server ghi) để bấm vào xem chi tiết."""
    _assert_can_view(employee)
    try:
        d = datetime.fromisoformat(day[:10]).date()
    except ValueError as e:
        raise InvalidArgumentError("day phải có dạng YYYY-MM-DD") from e
    got = c.ports().attendance.checkins(employee, d, d).get(d, ())
    return {
        "employee": employee,
        "day": d.isoformat(),
        "punches": [
            {"time": f"{p.minute // 60:02d}:{p.minute % 60:02d}", "outside": bool(p.outside)}
            for p in got
        ],
    }


def _visible_employees() -> list[str]:
    everyone = [
        str(n) for n in frappe.get_all("Employee", filters={"status": "Active"}, pluck="name")
    ]
    me = c.current_employee()
    if can(c.M, "export"):  # HC-NS-KT / CEO / admin: xem tất cả
        return everyone
    return ts.visible_employees(
        me or "",
        all_access=False,
        subordinates=c.subtree(me) if me else frozenset(),
        employees=everyone,
    )


def month_list(period: str) -> list[dict[str, Any]]:
    check(c.M, "read")
    year, month = c.parse_period(period)
    snap = _snapshot(period)
    return [
        snap[e] if e in snap else _summary_dict(_month_summary(e, year, month), with_days=False)
        for e in _visible_employees()
    ]


def get_state(period: str) -> dict[str, Any]:
    check(c.M, "read")
    c.parse_period(period)
    return {"period": period, "state": _state(period).value}


def _upsert_state(period: str, state: ts.PeriodState, **extra: Any) -> None:
    values = {"state": state.value, **extra}
    if frappe.db.exists(c.TIMESHEET, period):
        doc = frappe.get_doc(c.TIMESHEET, period)
        doc.update(values)
        doc.save()
    else:
        frappe.get_doc({"doctype": c.TIMESHEET, "period": period, **values}).insert()


def close_month(period: str) -> dict[str, Any]:
    """Chốt công: chụp tổng hợp mọi nhân viên đang làm việc, kỳ OPEN -> CLOSED."""
    check(c.M, "submit")
    year, month = c.parse_period(period)
    new = ts.close_period(_state(period, for_update=True))
    employees = [
        str(n) for n in frappe.get_all("Employee", filters={"status": "Active"}, pluck="name")
    ]
    snap = {e: _summary_dict(_month_summary(e, year, month), with_days=True) for e in employees}
    _upsert_state(period, new, snapshot=c.dumps(snap), closed_by=frappe.session.user)
    write_audit(c.TIMESHEET, period, "close", {"employees": len(snap)})
    return {"period": period, "state": new.value, "employees": len(snap)}


def lock_month(period: str) -> dict[str, Any]:
    check(c.M, "submit")
    c.parse_period(period)
    new = ts.lock_period(_state(period, for_update=True))
    _upsert_state(period, new, locked_by=frappe.session.user)
    write_audit(c.TIMESHEET, period, "lock", {})
    return {"period": period, "state": new.value}


def unlock_month(period: str, reason: str) -> dict[str, Any]:
    """Mở lại kỳ: cần quyền `lock_unlock` (kiểm ở server) và lý do, có audit."""
    check(c.M, "lock_unlock")
    c.parse_period(period)
    if not reason.strip():
        raise InvalidArgumentError("reason required")
    new = ts.unlock_period(_state(period, for_update=True), can_unlock=True)
    _upsert_state(period, new, unlock_reason=reason.strip(), snapshot="")
    write_audit(c.TIMESHEET, period, "unlock", {"reason": reason.strip()})
    return {"period": period, "state": new.value}


def add_supplement(employee: str, at_iso: str, reason: str) -> dict[str, Any]:
    """Bổ sung lần chấm: HC-NS-KT/CEO/admin; BẮT BUỘC lý do (trừ admin); kỳ phải OPEN."""
    row = c.employee_row(employee)
    check(c.M, "write", Record(owner=str(row.user_id or ""), department=row.department))
    at = datetime.fromisoformat(at_iso)
    period = f"{at.year:04d}-{at.month:02d}"
    text = ts.validate_supplement(
        reason, at, now=datetime.now(),
        is_admin=frappe.session.user == "Administrator", state=_state(period, for_update=True),
    )  # fmt: skip
    c.ports().attendance.add_supplement(employee, at, text, frappe.session.user)
    write_audit(
        c.TIMESHEET, period, "supplement", {"employee": employee, "at": at_iso, "reason": text}
    )
    return {"employee": employee, "at": at_iso}


def export_month(period: str) -> dict[str, Any]:
    check(c.M, "export")
    year, month = c.parse_period(period)
    rules = c.attendance_rules()
    people: list[tuple[str, str, str]] = []
    sums: dict[str, ts.MonthSummary] = {}
    for emp in _visible_employees():
        row = c.employee_row(emp)
        people.append((emp, str(row.employee_name or emp), str(row.department or "")))
        sums[emp] = _month_summary(emp, year, month)
    sheet = ts.export_rows(year, month, people, sums, rules)
    return {
        "header": list(sheet.header), "rows": [list(r) for r in sheet.rows],
        "total_row": list(sheet.total_row), "weekend_columns": list(sheet.weekend_columns),
        "signatures": list(sheet.signatures), "landscape": sheet.landscape,
        "state": _state(period).value,
    }  # fmt: skip


def export_xlsx(period: str) -> dict[str, Any]:
    """Cùng dữ liệu `export_month`, đóng gói XLSX (quyền export kiểm trong export_month)."""
    sheet = export_month(period)
    year, month = c.parse_period(period)
    data = xlsx_export.build_xlsx(
        f"BẢNG CHẤM CÔNG THÁNG {month:02d}/{year}",
        sheet["header"], sheet["rows"], sheet["total_row"], sheet["weekend_columns"],
        sheet["signatures"], bool(sheet["landscape"]),
    )  # fmt: skip
    return {
        "filename": f"bang-cong-{year}-{month:02d}.xlsx",
        "content_base64": base64.b64encode(data).decode("ascii"),
        "rows": len(sheet["rows"]),
    }
