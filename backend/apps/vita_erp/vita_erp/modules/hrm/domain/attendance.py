"""Chấm công theo ngày (port từ nvm_web.cham_cong): không lưu kết quả, luôn tính lại từ dữ liệu gốc.

Ưu tiên: lễ > cuối tuần > công tác > nghỉ phép > lần chấm.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class AttendanceConfig:
    shift_in: time = time(8, 30)
    shift_out: time = time(17, 30)
    lunch_start: time = time(12, 0)
    lunch_end: time = time(13, 30)
    grace_late_min: int = 15
    grace_early_min: int = 15
    full_hours: Decimal = Decimal("6.5")
    half_hours: Decimal = Decimal("3.5")
    dedupe_min: int = 1
    absent_after: time = time(18, 30)


@dataclass(frozen=True)
class DayInput:
    day: date
    punches: tuple[datetime, ...] = ()
    holiday: bool = False
    on_trip: bool = False
    leave: str | None = None  # None | "FULL" | "MORNING" | "AFTERNOON"
    now: datetime | None = None  # None = ngày quá khứ


@dataclass(frozen=True)
class DayResult:
    status: str
    cong: Decimal = Decimal(0)
    cong_leave: Decimal = Decimal(0)
    late_min: int = 0
    early_min: int = 0
    hours: Decimal = Decimal(0)
    needs_explanation: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)


def _dedupe(p: tuple[datetime, ...], gap_min: int) -> list[datetime]:
    out: list[datetime] = []
    for t in sorted(p):
        if not out or t - out[-1] >= timedelta(minutes=gap_min):
            out.append(t)
    return out


def _worked_hours(a: datetime, b: datetime, cfg: AttendanceConfig) -> Decimal:
    ls = datetime.combine(a.date(), cfg.lunch_start)
    le = datetime.combine(a.date(), cfg.lunch_end)
    total = b - a
    overlap = max(timedelta(0), min(b, le) - max(a, ls))
    secs = max(0, int((total - overlap).total_seconds()))
    return Decimal(secs) / Decimal(3600)


def _incomplete(
    d: DayInput, punches: list[datetime], leave_half: Decimal, cfg: AttendanceConfig
) -> DayResult:
    today = d.now is not None and d.now.date() == d.day
    if not punches:
        if today and d.now is not None and d.now.time() < cfg.absent_after:
            return DayResult("Chưa chấm", cong_leave=leave_half)
        return DayResult("Vắng", cong_leave=leave_half, needs_explanation=True)
    if today:
        return DayResult("Đang làm", cong_leave=leave_half)
    return DayResult("Thiếu chấm ra", cong_leave=leave_half, needs_explanation=True)


_DEFAULT_CFG = AttendanceConfig()


def compute_day(d: DayInput, cfg: AttendanceConfig = _DEFAULT_CFG) -> DayResult:
    weekend = d.day.weekday() >= 5
    if d.holiday:
        return DayResult("Lễ", cong=Decimal(1) if not weekend else Decimal(0))
    if weekend:
        return DayResult("Làm cuối tuần" if d.punches else "Cuối tuần")
    if d.on_trip:
        return DayResult("Công tác", cong=Decimal(1))
    if d.leave == "FULL":
        return DayResult("Nghỉ phép", cong_leave=Decimal(1))
    start, end = cfg.shift_in, cfg.shift_out
    leave_half = Decimal(0)
    if d.leave == "MORNING":
        start, leave_half = cfg.lunch_end, Decimal("0.5")
    elif d.leave == "AFTERNOON":
        end, leave_half = cfg.lunch_start, Decimal("0.5")
    punches = _dedupe(d.punches, cfg.dedupe_min)
    if len(punches) < 2:
        return _incomplete(d, punches, leave_half, cfg)
    first, last = punches[0], punches[-1]
    hours = _worked_hours(first, last, cfg)
    late = max(
        0, int((first - datetime.combine(d.day, start)).total_seconds() // 60) - cfg.grace_late_min
    )
    early = max(
        0, int((datetime.combine(d.day, end) - last).total_seconds() // 60) - cfg.grace_early_min
    )
    need = Decimal(1) - leave_half
    full_needed = cfg.full_hours * need
    half_needed = cfg.half_hours * need
    if hours >= full_needed:
        status, cong, expl = "Đủ công", need, False
    elif hours >= half_needed:
        status, cong, expl = "Nửa công", need / 2, True
    else:
        status, cong, expl = "Thiếu giờ", Decimal(0), True
    return DayResult(status, cong, leave_half, late, early, hours, expl)
