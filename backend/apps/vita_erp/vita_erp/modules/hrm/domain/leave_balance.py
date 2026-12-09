"""Quỹ phép năm theo BLLĐ 2019 Đ113-114. Mọi tham số lấy từ Vita HRM Settings."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.money import quantize

ANNUAL_LEAVE = "Phép năm"
# Vị trí ban giám đốc mặc định được miễn chấm công (ghi đè trong Vita HRM Settings).
DEFAULT_EXEMPT_DESIGNATIONS: frozenset[str] = frozenset(
    {"Giám đốc", "Tổng giám đốc", "CEO", "Phó giám đốc"}
)


class LeaveBalanceError(VitaError):
    code = "ERR_LEAVE_BALANCE"
    http_status = 409


@dataclass(frozen=True)
class LeaveSettings:
    base_annual_leave_days: Decimal = Decimal(12)
    tenure_step_years: int = 5
    tenure_bonus_days: Decimal = Decimal(1)
    min_attendance_ratio: Decimal = Decimal("0.5")
    carry_over_max: Decimal = Decimal(5)
    carry_expiry_month: int = 3
    carry_expiry_day: int = 31
    include_probation_after_confirmed: bool = True
    # loại nghỉ -> có trừ vào quỹ phép năm hay không; v1 chỉ "Phép năm"
    track_balance: Mapping[str, bool] = field(default_factory=lambda: {ANNUAL_LEAVE: True})
    exempt_designations: frozenset[str] = DEFAULT_EXEMPT_DESIGNATIONS


def tracks_balance(s: LeaveSettings, leave_type: str) -> bool:
    """Loại nghỉ có trừ quỹ không; loại không khai báo -> False (bật sau chỉ cần sửa cấu hình)."""
    return bool(s.track_balance.get(leave_type, False))


def is_exempt_designation(s: LeaveSettings, designation: str | None) -> bool:
    return bool(designation) and designation in s.exempt_designations


def month_entitled_ratio(
    checkin_days: Decimal,
    paid_leave_days: Decimal,
    holiday_days: Decimal,
    trip_days: Decimal,
    standard_days: int,
    exempt: bool = False,
    active: bool = True,
) -> Decimal:
    """Tỷ lệ công hưởng phép của tháng, trong [0, 1].

    Công hưởng = ngày chấm công + nghỉ có lương đã duyệt + lễ + công tác đã duyệt.
    Miễn chấm công và đang làm việc -> tính đủ công chuẩn (1). Công chuẩn <= 0 -> 0.
    """
    if standard_days <= 0:
        return Decimal(0)
    if exempt and active:
        return Decimal(1)
    total = sum(
        (max(Decimal(0), x) for x in (checkin_days, paid_leave_days, holiday_days, trip_days)),
        Decimal(0),
    )
    return min(Decimal(1), total / Decimal(standard_days))


@dataclass(frozen=True)
class MonthAttendance:
    ratio: Decimal  # ngày công thực / ngày công chuẩn
    probation: bool = False


def annual_entitlement(
    s: LeaveSettings, tenure_years: int, base_days: Decimal | None = None
) -> Decimal:
    if tenure_years < 0:
        raise ValueError("tenure must be >= 0")
    base = s.base_annual_leave_days if base_days is None else base_days
    return base + s.tenure_bonus_days * (tenure_years // s.tenure_step_years)


def accrued_ytd(
    s: LeaveSettings, entitlement: Decimal, months: Sequence[MonthAttendance], confirmed: bool
) -> Decimal:
    counted = 0
    for m in months:
        if m.ratio < s.min_attendance_ratio:
            continue
        if m.probation and not (confirmed and s.include_probation_after_confirmed):
            continue
        counted += 1
    return quantize(entitlement * counted / Decimal(12), 2)


def carry_over_effective(
    s: LeaveSettings, carry: Decimal, carry_used_before_expiry: Decimal, today: date, year: int
) -> Decimal:
    """Phép tồn chuyển sang: tối đa carry_over_max, hết hạn sau 31/03 (phần đã dùng vẫn tính)."""
    granted = min(max(carry, Decimal(0)), s.carry_over_max)
    expiry = date(year, s.carry_expiry_month, s.carry_expiry_day)
    if today <= expiry:
        return granted
    return min(granted, max(carry_used_before_expiry, Decimal(0)))


def remaining(carryover: Decimal, accrued: Decimal, used: Decimal, pending: Decimal) -> Decimal:
    return carryover + accrued - used - pending


def check_request(
    carryover: Decimal, accrued: Decimal, used: Decimal, pending: Decimal, requested: Decimal
) -> Decimal:
    """Chặn nghỉ có lương vượt quỹ; trả quỹ còn lại sau khi giữ chỗ."""
    if requested <= 0:
        raise ValueError("requested must be > 0")
    left = remaining(carryover, accrued, used, pending) - requested
    if left < 0:
        raise LeaveBalanceError(f"request {requested} exceeds balance")
    return left
