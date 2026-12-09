"""Loại phiếu duyệt chuẩn + quy tắc thuần cho phiếu công tác (không import frappe)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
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


@dataclass(frozen=True)
class RefRule:
    """Quy tắc gửi duyệt một chứng từ có sẵn qua API (người gọi không được tự chọn các giá trị
    này)."""

    module: str  # module sở hữu chứng từ (phải đang bật)
    amount_field: str  # cột tiền/số lượng lấy làm `amount` của phiếu
    pending_status: str  # trạng thái chứng từ khi đang chờ phiếu duyệt
    levels_key: str  # khoá cấu hình chứa danh sách cấp duyệt


# Danh sách cho phép (BUSINESS_TRIP đi đường riêng vì không có DocType chứng từ).
REF_RULES: dict[str, RefRule] = {
    "Vita Purchase Request": RefRule(
        "mod_purchase", "total", "Pending Approval", "vita_default_approval_levels"
    ),
    "Vita Sales Quotation": RefRule(
        "mod_sales", "total", "Pending Approval", "vita_default_approval_levels"
    ),
    "Vita Leave Request": RefRule("mod_hrm", "days", "Pending Approval", "vita_leave_chain"),
}


def parse_trip_ref(ref_name: str) -> tuple[str, date, date]:
    """`<user>:<from>:<to>` -> (user, from, to); sai hình dạng/ngày -> ApprovalError."""
    user, sep, rest = ref_name.partition(":")
    first, sep2, last = rest.partition(":")
    if not (user and sep and sep2):
        raise ApprovalError("invalid business trip reference")
    try:
        trip_from, trip_to = date.fromisoformat(first), date.fromisoformat(last)
    except ValueError as e:
        raise ApprovalError("invalid business trip reference") from e
    validate_trip_range(trip_from, trip_to)
    return user, trip_from, trip_to
