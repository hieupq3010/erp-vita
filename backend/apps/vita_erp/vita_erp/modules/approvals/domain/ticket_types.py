"""Loại phiếu duyệt chuẩn + quy tắc thuần cho phiếu công tác (không import frappe)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

from vita_erp.vita_core.errors import ApprovalError

BUSINESS_TRIP = "BUSINESS_TRIP"
STANDARD_TICKET_TYPES: frozenset[str] = frozenset({BUSINESS_TRIP})
MAX_TRIP_DAYS = 62


def is_standard_type(ticket_type: str) -> bool:
    return ticket_type in STANDARD_TICKET_TYPES


def validate_trip_range(trip_from: date, trip_to: date) -> None:
    if trip_to < trip_from:
        raise ApprovalError("trip_to before trip_from")
    if (trip_to - trip_from).days + 1 > MAX_TRIP_DAYS:
        raise ApprovalError(f"trip longer than {MAX_TRIP_DAYS} days")


def expand_trip_days(trips: Iterable[tuple[date, date]], start: date, end: date) -> frozenset[date]:
    """Các ngày lịch thuộc [start, end] nằm trong ít nhất một khoảng công tác."""
    out: set[date] = set()
    for t_from, t_to in trips:
        lo, hi = max(t_from, start), min(t_to, end)
        d = lo
        while d <= hi:
            out.add(d)
            d += timedelta(days=1)
    return frozenset(out)
