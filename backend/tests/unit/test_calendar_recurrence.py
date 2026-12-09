"""Lặp sự kiện, nhắc trước giờ, gộp dải bận (hàm thuần)."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from vita_erp.modules.collab.domain import calendar as cal
from vita_erp.vita_core.errors import InvalidArgumentError


def dt(d: int, h: int = 9, m: int = 0, mo: int = 12) -> datetime:
    return datetime(2026, mo, d, h, m)


def test_none_returns_self_only_if_overlapping() -> None:
    assert cal.expand_occurrences(dt(9), dt(9, 10), "NONE", None, dt(9, 0), dt(10, 0)) == (
        (dt(9), dt(9, 10)),
    )
    assert cal.expand_occurrences(dt(9), dt(9, 10), "NONE", None, dt(11, 0), dt(12, 0)) == ()


def test_daily_within_window_and_until_inclusive() -> None:
    occ = cal.expand_occurrences(dt(1), dt(1, 10), "DAILY", date(2026, 12, 4), dt(2, 0), dt(30, 0))
    assert [s.day for s, _ in occ] == [2, 3, 4]  # đến hết ngày 4 (gồm ngày until)


def test_weekly_keeps_weekday() -> None:
    occ = cal.expand_occurrences(dt(1), dt(1, 10), "WEEKLY", None, dt(1, 0), dt(31, 23))
    assert [s.day for s, _ in occ] == [1, 8, 15, 22, 29]
    assert all(s.weekday() == dt(1).weekday() for s, _ in occ)


def test_monthly_skips_missing_day() -> None:
    start = datetime(2026, 1, 31, 9)
    occ = cal.expand_occurrences(
        start,
        datetime(2026, 1, 31, 10),
        "MONTHLY",
        None,
        datetime(2026, 1, 1),
        datetime(2026, 5, 1),
    )
    assert [(s.month, s.day) for s, _ in occ] == [(1, 31), (3, 31)]  # 2/4 không có ngày 31


def test_overnight_occurrence_overlaps_window_start() -> None:
    occ = cal.expand_occurrences(dt(1, 22), dt(2, 2), "DAILY", None, dt(3, 0), dt(4, 0))
    assert occ[0][0] == dt(2, 22) and occ[0][1] == dt(3, 2)  # lần của ngày 2 kéo sang ngày 3


def test_cap_and_bad_rule() -> None:
    assert (
        len(cal.expand_occurrences(dt(1), dt(1, 10), "DAILY", None, dt(1, 0), datetime(2030, 1, 1)))
        == cal.MAX_OCCURRENCES
    )
    with pytest.raises(InvalidArgumentError):
        cal.expand_occurrences(dt(1), dt(1, 10), "YEARLY", None, dt(1, 0), dt(2, 0))


def test_validate_recurrence() -> None:
    cal.validate_recurrence("WEEKLY", dt(5), date(2026, 12, 5))
    with pytest.raises(InvalidArgumentError):
        cal.validate_recurrence("WEEKLY", dt(5), date(2026, 12, 4))
    with pytest.raises(InvalidArgumentError):
        cal.validate_recurrence("X", dt(5), None)


def test_due_reminders() -> None:
    items = [("a", dt(9, 10), 15), ("b", dt(9, 10), 5), ("c", dt(9, 10), 0), ("d", dt(9, 8), 15)]
    assert cal.due_reminders(items, dt(9, 9, 56)) == ("a", "b")  # c không nhắc, d đã bắt đầu
    assert cal.due_reminders(items, dt(9, 9, 0)) == ()
    assert cal.due_reminders(items, dt(9, 10)) == ()  # đã bắt đầu thì thôi


def test_merge_busy() -> None:
    spans = [
        (dt(9, 10), dt(9, 11)),
        (dt(9, 8), dt(9, 9)),
        (dt(9, 9), dt(9, 9, 30)),
        (dt(9, 9, 15), dt(9, 9, 45)),
    ]
    assert cal.merge_busy(spans) == ((dt(9, 8), dt(9, 9, 45)), (dt(9, 10), dt(9, 11)))
