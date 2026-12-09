"""Golden test công ngày: ca 08:30-17:30, trừ trưa 12:00-13:30, ân hạn 15 phút, ưu tiên Lễ > cuối tuần > công tác > phép."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from vita_erp.modules.hrm.domain.attendance import DayInput, compute_day

WED = date(2026, 12, 9)  # thứ Tư
SAT = date(2026, 12, 12)


def _p(h: int, m: int, day: date = WED) -> datetime:
    return datetime(day.year, day.month, day.day, h, m)


def _day(*punches: datetime, **kw: object):  # type: ignore[no-untyped-def]
    return compute_day(DayInput(day=kw.pop("day", WED), punches=tuple(punches), **kw))  # type: ignore[arg-type]


def test_holiday_beats_everything() -> None:
    r = _day(_p(8, 0), _p(18, 0), holiday=True, on_trip=True, leave="FULL")
    assert (r.status, r.cong) == ("Lễ", Decimal(1))


def test_holiday_on_weekend_is_zero() -> None:
    assert _day(day=SAT, holiday=True).cong == Decimal(0)


def test_weekend_with_and_without_punches() -> None:
    assert _day(day=SAT).status == "Cuối tuần"
    assert _day(_p(9, 0, SAT), _p(12, 0, SAT), day=SAT).status == "Làm cuối tuần"


def test_trip_beats_leave_and_punches() -> None:
    r = _day(on_trip=True, leave="FULL")
    assert (r.status, r.cong) == ("Công tác", Decimal(1))


def test_full_leave() -> None:
    r = _day(leave="FULL")
    assert (r.status, r.cong, r.cong_leave) == ("Nghỉ phép", Decimal(0), Decimal(1))


def test_full_day_within_grace() -> None:
    r = _day(_p(8, 44), _p(17, 16))
    assert (r.status, r.cong, r.late_min, r.early_min) == ("Đủ công", Decimal(1), 0, 0)
    assert round(r.hours, 2) == Decimal("7.03")  # 8h32 trừ 1h30 nghỉ trưa


def test_late_beyond_grace_counts_minutes() -> None:
    r = _day(_p(9, 5), _p(17, 30))
    assert r.late_min == 20 and r.status == "Đủ công"


def test_half_day() -> None:
    r = _day(_p(8, 30), _p(12, 0))  # 3.5 giờ
    assert (r.status, r.cong, r.needs_explanation) == ("Nửa công", Decimal("0.5"), True)


def test_too_short() -> None:
    r = _day(_p(8, 30), _p(10, 0))
    assert (r.status, r.cong) == ("Thiếu giờ", Decimal(0))


def test_morning_leave_needs_half_day() -> None:
    r = _day(_p(13, 30), _p(17, 30), leave="MORNING")
    assert (r.status, r.cong, r.cong_leave, r.late_min) == (
        "Đủ công",
        Decimal("0.5"),
        Decimal("0.5"),
        0,
    )


def test_afternoon_leave_needs_morning() -> None:
    r = _day(_p(8, 30), _p(12, 0), leave="AFTERNOON")
    assert (r.status, r.cong, r.cong_leave) == ("Đủ công", Decimal("0.5"), Decimal("0.5"))


def test_duplicate_punch_within_one_minute_is_ignored() -> None:
    r = _day(_p(8, 30), datetime(2026, 12, 9, 8, 30, 30), _p(17, 30))
    assert r.status == "Đủ công"


def test_missing_checkout_and_absent_in_the_past() -> None:
    assert _day(_p(8, 30)).status == "Thiếu chấm ra"
    r = _day()
    assert (r.status, r.needs_explanation) == ("Vắng", True)


def test_today_states() -> None:
    now = _p(10, 0)
    assert _day(now=now).status == "Chưa chấm"
    assert _day(_p(8, 30), now=now).status == "Đang làm"
    assert _day(now=_p(19, 0)).status == "Vắng"
