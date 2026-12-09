"""Quyết định thuần cho dịch vụ HRM (không import frappe, test được local)."""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from vita_erp.vita_core.invariants import assert_invariant

from ..domain.geofence import Geofence, validate_coord
from ..domain.leave import ChainConfig
from ..domain.leave_balance import LeaveSettings

# Chỉ "Phép năm" trừ vào quỹ phép năm; loại nghỉ có lương khác (việc riêng, ốm, thai sản)
# theo chính sách riêng, không bị chặn bởi quỹ này.
BALANCE_LEAVE_TYPES = ("Phép năm",)
MAX_ACCURACY_M = 100_000.0


def draws_balance(leave_type: str) -> bool:
    return leave_type in BALANCE_LEAVE_TYPES


def to_dec(v: Any) -> Decimal:
    return Decimal(str(v)) if v not in (None, "") else Decimal(0)


def leave_settings_from(row: Mapping[str, Any]) -> LeaveSettings:
    """Chỉ ghi đè trường có mặt và khác rỗng; phần còn lại giữ mặc định của domain."""
    d = LeaveSettings()
    carry_expiry = (d.carry_expiry_month, d.carry_expiry_day)

    def pick(key: str, default: Any) -> Any:
        v = row.get(key)
        return default if v in (None, "") else v

    return LeaveSettings(
        base_annual_leave_days=to_dec(pick("base_annual_leave_days", d.base_annual_leave_days)),
        tenure_step_years=int(pick("tenure_step_years", d.tenure_step_years)) or 1,
        tenure_bonus_days=to_dec(pick("tenure_bonus_days", d.tenure_bonus_days)),
        min_attendance_ratio=to_dec(pick("min_attendance_ratio", d.min_attendance_ratio)),
        carry_over_max=to_dec(pick("carry_over_max", d.carry_over_max)),
        carry_expiry_month=carry_expiry[0],
        carry_expiry_day=carry_expiry[1],
        include_probation_after_confirmed=bool(
            pick("include_probation_after_confirmed", d.include_probation_after_confirmed)
        ),
    )


def chain_config_from(raw: Mapping[str, Any] | None) -> ChainConfig:
    raw = raw or {}

    def tbl(key: str) -> dict[str, tuple[str, ...]]:
        t = raw.get(key) or {}
        return {str(k): tuple(str(x) for x in v) for k, v in t.items()}

    return ChainConfig(tbl("by_person"), tbl("by_profile"), tbl("by_group"))


def select_fences(rows: Iterable[Mapping[str, Any]], branch: str | None) -> list[Geofence]:
    """Hàng rào của chi nhánh nhân viên; nhân viên không có chi nhánh -> mọi hàng rào."""
    out: list[Geofence] = []
    for r in rows:
        if branch and r.get("branch") != branch:
            continue
        out.append(
            Geofence(
                str(r["geofence_name"]), float(r["lat"]), float(r["lng"]), float(r["radius_m"])
            )
        )
    return out


def validate_checkin(lat: Any, lng: Any, accuracy: Any) -> tuple[float, float, float]:
    la, ln = float(lat), float(lng)
    validate_coord(la, ln)
    acc = float(accuracy) if accuracy not in (None, "") else 0.0
    if not 0 <= acc <= MAX_ACCURACY_M:
        raise ValueError("accuracy out of range")
    return la, ln, acc


def half_code(
    day: date, from_date: date, to_date: date, from_half: bool, to_half: bool
) -> str | None:
    """Mã nghỉ của một ngày. Quy ước: from_half = ngày đầu chỉ nghỉ buổi chiều,
    to_half = ngày cuối chỉ nghỉ buổi sáng. Ngoài khoảng -> None."""
    if not from_date <= day <= to_date:
        return None
    if day == from_date and from_half:
        return "AFTERNOON"
    if day == to_date and to_half:
        return "MORNING"
    return "FULL"


def day_leave_code(day: date, requests: Iterable[Mapping[str, Any]]) -> str | None:
    """Gộp nhiều đơn đã duyệt trong ngày: FULL, hoặc sáng + chiều -> FULL."""
    codes = {
        c
        for r in requests
        if (
            c := half_code(
                day, r["from_date"], r["to_date"], bool(r["from_half"]), bool(r["to_half"])
            )
        )
    }
    if "FULL" in codes or codes == {"MORNING", "AFTERNOON"}:
        return "FULL"
    return next(iter(codes), None)


def leave_year(from_date: date, to_date: date) -> int:
    if from_date.year != to_date.year:
        raise ValueError("leave request must not span two years")
    return from_date.year


def transition_balance(
    used: Decimal, pending: Decimal, days: Decimal, action: str
) -> tuple[Decimal, Decimal]:
    """reserve | approve | reject | release_approved. Trả (approved_used, pending_reserved)."""
    if days <= 0:
        raise ValueError("days must be > 0")
    if action == "reserve":
        used2, pending2 = used, pending + days
    elif action == "approve":
        used2, pending2 = used + days, pending - days
    elif action == "reject":
        used2, pending2 = used, pending - days
    elif action == "release_approved":
        used2, pending2 = used - days, pending
    else:
        raise ValueError(f"unknown action {action}")
    assert_invariant(used2 >= 0 and pending2 >= 0, "leave_balance.non_negative")
    return used2, pending2


def cancel_action(status: str) -> str:
    if status == "Pending Approval":
        return "reject"
    if status == "Approved":
        return "release_approved"
    raise ValueError(f"cannot cancel request in status {status}")


def working_days_in_month(year: int, month: int) -> int:
    _, n = calendar.monthrange(year, month)
    return sum(1 for d in range(1, n + 1) if date(year, month, d).weekday() < 5)


def month_ratio(cong_total: Decimal, working_days: int) -> Decimal:
    if working_days <= 0:
        return Decimal(0)
    return min(Decimal(1), cong_total / Decimal(working_days))


def year_start_carry(prev_remaining: Decimal, carry_over_max: Decimal) -> Decimal:
    return min(max(prev_remaining, Decimal(0)), carry_over_max)


def carry_used_proxy(carryover: Decimal, approved_used: Decimal) -> Decimal:
    """Nghỉ dùng phép tồn trước: phần tồn đã dùng = min(đã dùng, tồn)."""
    return min(max(approved_used, Decimal(0)), max(carryover, Decimal(0)))


def tenure_years(joined: date | None, today: date) -> int:
    if joined is None or joined > today:
        return 0
    return today.year - joined.year - ((today.month, today.day) < (joined.month, joined.day))


def reverse_geocode_url(base: str, lat: float, lng: float) -> str:
    validate_coord(lat, lng)
    return f"{base.rstrip('/')}/reverse?format=jsonv2&lat={lat:.6f}&lon={lng:.6f}"


def completed_months(today: date) -> tuple[int, range]:
    """(năm, các tháng đã trọn) tính đến ngày `today`; đầu tháng 1 -> cả năm trước."""
    if today.month == 1:
        return today.year - 1, range(1, 13)
    return today.year, range(1, today.month)
