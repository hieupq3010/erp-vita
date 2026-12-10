"""Gói định kỳ: lịch giao theo tuần / 2 tuần / tháng / N ngày, bỏ qua kỳ."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from vita_erp.vita_core.errors import VitaError

WEEKLY, BIWEEKLY, MONTHLY, EVERY_N = "WEEKLY", "BIWEEKLY", "MONTHLY", "EVERY_N_DAYS"
FREQUENCIES = (WEEKLY, BIWEEKLY, MONTHLY, EVERY_N)
ACTIVE, PAUSED, ENDED = "ACTIVE", "PAUSED", "ENDED"


class SubscriptionError(VitaError):
    code = "ERR_SUBSCRIPTION_INVALID"
    http_status = 422


def validate(frequency: str, every_n: int, start: date, end: date | None) -> None:
    if frequency not in FREQUENCIES:
        raise SubscriptionError("unknown frequency")
    if frequency == EVERY_N and not 1 <= every_n <= 365:
        raise SubscriptionError("every_n_days must be 1..365")
    if end is not None and end < start:
        raise SubscriptionError("end before start")


def next_after(d: date, frequency: str, every_n: int = 1, anchor_day: int | None = None) -> date:
    """Ngày giao kế tiếp (> d). Tháng: giữ ngày neo, kẹp về cuối tháng khi tháng ngắn hơn."""
    if frequency == WEEKLY:
        return d + timedelta(days=7)
    if frequency == BIWEEKLY:
        return d + timedelta(days=14)
    if frequency == EVERY_N:
        return d + timedelta(days=max(every_n, 1))
    if frequency == MONTHLY:
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        day = min(anchor_day or d.day, calendar.monthrange(y, m)[1])
        return date(y, m, day)
    raise SubscriptionError("unknown frequency")


def is_due(status: str, next_run: date, end: date | None, today: date) -> bool:
    return status == ACTIVE and next_run <= today and (end is None or next_run <= end)
