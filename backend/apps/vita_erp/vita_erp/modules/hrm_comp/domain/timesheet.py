"""Bảng công tháng (hàm thuần). Công ngày KHÔNG lưu: tính lại từ chấm công + nghỉ + công tác + lễ.

Giờ tính bằng phút trong ngày (int) để không dùng float. Không gọi geocoding bên ngoài
(quyết định VITA #4): chỉ nhận cờ `outside` đã được kiểm bán kính offline ở nơi khác.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import quantize

from .errors import SupplementError, TimesheetLockedError, TimesheetStateError

ZERO = Decimal(0)
ONE = Decimal(1)
HALF = Decimal("0.5")


class DayStatus(str, Enum):
    NOT_APPLICABLE = "NOT_APPLICABLE"  # trước ngày áp dụng
    HOLIDAY = "HOLIDAY"
    WEEKEND = "WEEKEND"
    BUSINESS_TRIP = "BUSINESS_TRIP"
    LEAVE = "LEAVE"
    EXEMPT = "EXEMPT"
    NOT_YET = "NOT_YET"
    NOT_CHECKED_YET = "NOT_CHECKED_YET"
    ABSENT = "ABSENT"
    WORKING = "WORKING"
    MISSING_OUT = "MISSING_OUT"
    HALF = "HALF"
    SHORT = "SHORT"
    LATE = "LATE"
    EARLY = "EARLY"
    LATE_EARLY = "LATE_EARLY"
    FULL = "FULL"
    HALF_LEAVE = "HALF_LEAVE"


class LeavePart(str, Enum):
    FULL = "FULL"
    AM = "AM"  # nghỉ sáng: ca bắt đầu 13:30
    PM = "PM"  # nghỉ chiều: ca kết thúc 12:00


class OutsideMode(str, Enum):
    ONLY_WITH_TRIP = "ONLY_WITH_TRIP"  # chỉ khi có đơn công tác đã duyệt
    ALLOW_FLAG = "ALLOW_FLAG"  # cho phép, đánh dấu
    DENY = "DENY"  # không cho phép


@dataclass(frozen=True)
class AttendanceRules:
    shift_start: int = 8 * 60 + 30
    shift_end: int = 17 * 60 + 30
    lunch_start: int = 12 * 60
    lunch_end: int = 13 * 60 + 30
    grace_minutes: int = 15
    full_hours: Decimal = Decimal("6.5")
    half_hours: Decimal = Decimal("3.5")
    dedupe_minutes: int = 1
    workdays: frozenset[int] = frozenset({0, 1, 2, 3, 4})  # Monday=0
    effective_from: date | None = None  # ngày áp dụng
    absent_wait_minutes: int = 60
    outside_mode: OutsideMode = OutsideMode.ONLY_WITH_TRIP


@dataclass(frozen=True)
class Checkin:
    minute: int  # phút trong ngày 0..1439 (giờ do server ghi)
    outside: bool = False  # ngoài bán kính văn phòng (kiểm Haversine offline)


@dataclass(frozen=True)
class DayInput:
    day: date
    checkins: tuple[Checkin, ...] = ()
    holiday: bool = False
    business_trip: bool = False
    leave: LeavePart | None = None  # nghỉ phép có lương đã duyệt
    exempt: bool = False  # exempt_from_checkin: tính đủ công chuẩn
    outside_allowed: bool = False  # vị trí được chấm ngoài (Sale, IT)


@dataclass(frozen=True)
class DayResult:
    day: date
    status: DayStatus
    cong_lam: Decimal = ZERO
    cong_tac: Decimal = ZERO
    cong_le: Decimal = ZERO
    cong_phep: Decimal = ZERO
    gio_lam: Decimal = ZERO
    phut_muon: int = 0
    phut_som: int = 0
    can_giai_trinh: bool = False
    outside_flag: bool = False

    @property
    def counted(self) -> Decimal:
        """Công tính vào tong_cong (KHÔNG gồm cong_phep)."""
        return self.cong_lam + self.cong_tac + self.cong_le


def is_workday(rules: AttendanceRules, d: date) -> bool:
    return d.weekday() in rules.workdays


def month_days(year: int, month: int) -> list[date]:
    n = calendar.monthrange(year, month)[1]
    return [date(year, month, i) for i in range(1, n + 1)]


def standard_days(year: int, month: int, rules: AttendanceRules) -> Decimal:
    """Công chuẩn = số ngày làm việc (T2-T6) từ ngày áp dụng; ngày lễ rơi vào T2-T6 vẫn tính."""
    return Decimal(
        sum(
            1
            for d in month_days(year, month)
            if is_workday(rules, d) and (rules.effective_from is None or d >= rules.effective_from)
        )
    )


def dedupe_checkins(minutes: Sequence[int], window: int) -> list[int]:
    """Chống lặp: bỏ lần chấm cách lần giữ lại trước đó <= `window` phút."""
    out: list[int] = []
    for m in sorted(minutes):
        if not out or m - out[-1] > window:
            out.append(m)
    return out


def usable_checkins(
    checkins: Sequence[Checkin], rules: AttendanceRules, outside_allowed: bool
) -> tuple[list[int], bool]:
    """Lọc lần chấm theo chế độ ngoài văn phòng. Trả (phút đã chống lặp, có cờ ngoài VP)."""
    kept: list[int] = []
    flag = False
    for c in checkins:
        if c.outside:
            if rules.outside_mode is OutsideMode.DENY:
                continue
            if rules.outside_mode is OutsideMode.ONLY_WITH_TRIP and not outside_allowed:
                continue
            flag = True
        kept.append(c.minute)
    return dedupe_checkins(kept, rules.dedupe_minutes), flag


def _lunch_overlap(vao: int, ra: int, rules: AttendanceRules) -> int:
    return max(0, min(ra, rules.lunch_end) - max(vao, rules.lunch_start))


def worked_hours(vao: int, ra: int, rules: AttendanceRules) -> Decimal:
    """so_gio = (ra - vào - phần trùng nghỉ trưa) / 60, làm tròn 2; không âm."""
    minutes = max(0, ra - vao - _lunch_overlap(vao, ra, rules))
    return quantize(Decimal(minutes) / Decimal(60), 2)


def compute_day(  # noqa: C901
    inp: DayInput,
    rules: AttendanceRules,
    *,
    today: date,
    now_minute: int = 24 * 60,
) -> DayResult:
    """Ưu tiên: chưa áp dụng > lễ > cuối tuần > công tác > nghỉ phép cả ngày > chưa tới > chưa
    chấm/vắng > đang làm/thiếu chấm ra > nửa công/thiếu giờ > muộn/sớm > đủ công."""
    d = inp.day
    if rules.effective_from is not None and d < rules.effective_from:
        return DayResult(d, DayStatus.NOT_APPLICABLE)
    if not is_workday(rules, d):
        return DayResult(d, DayStatus.WEEKEND)  # không tính công/OT
    if inp.holiday:
        return DayResult(d, DayStatus.HOLIDAY, cong_le=ONE)
    if inp.business_trip:
        return DayResult(d, DayStatus.BUSINESS_TRIP, cong_tac=ONE)
    leave_frac = ONE if inp.leave is LeavePart.FULL else HALF if inp.leave is not None else ZERO
    phan_lam = ONE - leave_frac
    if phan_lam <= 0:
        return DayResult(d, DayStatus.LEAVE, cong_phep=ONE)
    if inp.exempt:
        return DayResult(d, DayStatus.EXEMPT, cong_lam=phan_lam, cong_phep=leave_frac)
    if d > today:
        return DayResult(d, DayStatus.NOT_YET)

    start = rules.lunch_end if inp.leave is LeavePart.AM else rules.shift_start
    end = rules.lunch_start if inp.leave is LeavePart.PM else rules.shift_end
    mins, flag = usable_checkins(inp.checkins, rules, inp.outside_allowed)
    waiting = d == today and now_minute < end + rules.absent_wait_minutes
    if not mins:
        if waiting:
            return DayResult(d, DayStatus.NOT_CHECKED_YET, cong_phep=leave_frac)
        return DayResult(d, DayStatus.ABSENT, cong_phep=leave_frac, can_giai_trinh=True)
    if len(mins) < 2:
        if waiting:
            return DayResult(d, DayStatus.WORKING, cong_phep=leave_frac, outside_flag=flag)
        return DayResult(
            d, DayStatus.MISSING_OUT, cong_phep=leave_frac, can_giai_trinh=True, outside_flag=flag
        )

    vao, ra = mins[0], mins[-1]
    hours = worked_hours(vao, ra, rules)
    late = max(0, vao - start)
    early = max(0, end - ra)
    phut_muon = late if late > rules.grace_minutes else 0
    phut_som = early if early > rules.grace_minutes else 0
    threshold = rules.full_hours * phan_lam
    if hours >= threshold:
        cong, explain = phan_lam, False
        if phut_muon and phut_som:
            status = DayStatus.LATE_EARLY
        elif phut_muon:
            status = DayStatus.LATE
        elif phut_som:
            status = DayStatus.EARLY
        else:
            status = DayStatus.HALF_LEAVE if leave_frac > 0 else DayStatus.FULL
    elif phan_lam == ONE and hours >= rules.half_hours:
        cong, explain, status = HALF, True, DayStatus.HALF
    else:
        cong, explain, status = ZERO, True, DayStatus.SHORT
    result = DayResult(
        d, status, cong_lam=cong, cong_phep=leave_frac, gio_lam=hours,
        phut_muon=phut_muon, phut_som=phut_som, can_giai_trinh=explain, outside_flag=flag,
    )  # fmt: skip
    assert_invariant(result.cong_lam + result.cong_phep <= ONE, "timesheet.day_le_1")
    return result


@dataclass(frozen=True)
class MonthSummary:
    employee: str
    days: tuple[DayResult, ...]
    standard: Decimal
    cong_lam: Decimal
    cong_tac: Decimal
    cong_le: Decimal
    cong_phep: Decimal
    tong_cong: Decimal
    lan_muon: int
    lan_som: int
    phut_muon: int
    phut_som: int
    vang: int
    thieu_cham: int
    can_giai_trinh: int
    gio_lam: Decimal


def _q(xs: Sequence[Decimal]) -> Decimal:
    return quantize(sum(xs, ZERO), 2)


def summarize_month(
    employee: str, year: int, month: int, days: Sequence[DayResult], rules: AttendanceRules
) -> MonthSummary:
    """tong_cong = cong_lam + cong_tac + cong_le (cong_phep hiển thị riêng). Làm tròn 2."""
    cong_lam = _q([x.cong_lam for x in days])
    cong_tac = _q([x.cong_tac for x in days])
    cong_le = _q([x.cong_le for x in days])
    cong_phep = _q([x.cong_phep for x in days])
    tong = quantize(cong_lam + cong_tac + cong_le, 2)
    standard = standard_days(year, month, rules)
    assert_invariant(ZERO <= tong <= standard, "timesheet.tong_in_0_standard")
    return MonthSummary(
        employee=employee,
        days=tuple(days),
        standard=standard,
        cong_lam=cong_lam,
        cong_tac=cong_tac,
        cong_le=cong_le,
        cong_phep=cong_phep,
        tong_cong=tong,
        lan_muon=sum(1 for x in days if x.phut_muon > 0),
        lan_som=sum(1 for x in days if x.phut_som > 0),
        phut_muon=sum(x.phut_muon for x in days),
        phut_som=sum(x.phut_som for x in days),
        vang=sum(1 for x in days if x.status is DayStatus.ABSENT),
        thieu_cham=sum(1 for x in days if x.status is DayStatus.MISSING_OUT),
        can_giai_trinh=sum(1 for x in days if x.can_giai_trinh),
        gio_lam=_q([x.gio_lam for x in days]),
    )


def build_month(
    employee: str,
    year: int,
    month: int,
    inputs: Mapping[date, DayInput],
    rules: AttendanceRules,
    *,
    today: date,
    now_minute: int = 24 * 60,
) -> MonthSummary:
    results = [
        compute_day(inputs.get(d, DayInput(d)), rules, today=today, now_minute=now_minute)
        for d in month_days(year, month)
    ]
    return summarize_month(employee, year, month, results, rules)


def leave_entitled_cong(s: MonthSummary) -> Decimal:
    """Công hưởng phép = công chấm + nghỉ phép có lương + lễ + công tác; không âm, <= công chuẩn.

    (Vị trí exempt_from_checkin đang Active đã được tính đủ công chuẩn ở compute_day.)
    """
    value = min(s.standard, max(ZERO, s.tong_cong + s.cong_phep))
    assert_invariant(ZERO <= value <= s.standard, "timesheet.entitled_bounds")
    return value


def meets_accrual_ratio(s: MonthSummary, ratio: Decimal = HALF) -> bool:
    """Tích luỹ phép tháng chỉ khi công hưởng phép >= `ratio` x công chuẩn."""
    return s.standard > 0 and leave_entitled_cong(s) >= s.standard * ratio


# ---- Chốt công / khóa kỳ ----


class PeriodState(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"  # đã chốt công (snapshot)
    LOCKED = "LOCKED"  # đã khóa kỳ


def assert_writable(state: PeriodState) -> None:
    """Mọi ghi (bổ sung lần chấm, sửa công) chỉ khi kỳ OPEN."""
    if state is not PeriodState.OPEN:
        raise TimesheetLockedError(f"period is {state.value}")


def close_period(state: PeriodState) -> PeriodState:
    if state is not PeriodState.OPEN:
        raise TimesheetStateError(f"cannot close from {state.value}")
    return PeriodState.CLOSED


def lock_period(state: PeriodState) -> PeriodState:
    if state is not PeriodState.CLOSED:
        raise TimesheetStateError(f"cannot lock from {state.value}")
    return PeriodState.LOCKED


def unlock_period(state: PeriodState, *, can_unlock: bool) -> PeriodState:
    """Mở lại kỳ đã chốt/khóa: cần quyền `lock_unlock` (kiểm ở server)."""
    if not can_unlock:
        raise TimesheetLockedError("lock_unlock permission required")
    if state is PeriodState.OPEN:
        raise TimesheetStateError("period already open")
    return PeriodState.OPEN


# ---- Quyền xem & bổ sung lần chấm ----


def visible_employees(
    viewer: str,
    *,
    all_access: bool,
    subordinates: frozenset[str],
    employees: Sequence[str],
) -> list[str]:
    """Tự xem mình; trưởng phòng xem cây nhóm con; HC-NS-KT/CEO/admin xem tất cả."""
    if all_access:
        return list(employees)
    allowed = subordinates | {viewer}
    return [e for e in employees if e in allowed]


def validate_supplement(
    reason: str, at: datetime, *, now: datetime, is_admin: bool, state: PeriodState
) -> str:
    """Bổ sung lần chấm: kỳ phải OPEN, không ở tương lai, BẮT BUỘC lý do (trừ admin)."""
    assert_writable(state)
    if at > now:
        raise SupplementError("supplement in the future")
    text = reason.strip()
    if not text and not is_admin:
        raise SupplementError("reason required")
    return text


# ---- Xuất bảng ----


@dataclass(frozen=True)
class ExportSheet:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    total_row: tuple[str, ...]
    weekend_columns: tuple[int, ...]  # chỉ số cột (0-based) tô xám
    signatures: tuple[str, ...] = ("Người lập", "Kế toán trưởng", "Tổng giám đốc")
    landscape: bool = True


def _fmt(x: Decimal) -> str:
    return "" if x == 0 else format(quantize(x, 2).normalize(), "f")


def export_rows(
    year: int,
    month: int,
    people: Sequence[tuple[str, str, str]],  # (mã NV, họ tên, phòng/nhóm)
    summaries: Mapping[str, MonthSummary],
    rules: AttendanceRules,
) -> ExportSheet:
    """STT, Mã NV, Họ tên, Phòng/nhóm, mỗi ngày 1 cột, Tổng; dòng Cộng = tổng từng cột."""
    days = month_days(year, month)
    header = ("STT", "Mã NV", "Họ tên", "Phòng/nhóm", *(str(d.day) for d in days), "Tổng")
    weekend = tuple(4 + i for i, d in enumerate(days) if not is_workday(rules, d))
    rows: list[tuple[str, ...]] = []
    col_sums = [ZERO] * len(days)
    grand = ZERO
    for idx, (code, name, dept) in enumerate(people, start=1):
        s = summaries[code]
        cells: list[str] = []
        for i, r in enumerate(s.days):
            col_sums[i] += r.counted
            cells.append(_fmt(r.counted))
        grand += s.tong_cong
        rows.append((str(idx), code, name, dept, *cells, _fmt(s.tong_cong)))
    total = ("", "", "Cộng", "", *(_fmt(x) for x in col_sums), _fmt(grand))
    assert_invariant(sum(col_sums, ZERO) == grand, "timesheet.export_total")
    return ExportSheet(header, tuple(rows), total, weekend)
