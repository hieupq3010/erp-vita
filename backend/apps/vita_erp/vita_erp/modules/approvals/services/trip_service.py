"""Phiếu công tác = Vita Approval Request loại BUSINESS_TRIP (không có DocType riêng)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import PermissionDeniedError

from ..domain import serialization as ser
from ..domain import ticket_types as tt
from .approval_service import REQUEST, default_levels, sla_hours_setting, submit


def submit_business_trip(
    requester: str, trip_from: date, trip_to: date, levels: list[Any], sla_hours: int
) -> str:
    """Tạo phiếu công tác qua dịch vụ duyệt chuẩn rồi gắn loại phiếu + ngày đi/về."""
    tt.validate_trip_range(trip_from, trip_to)
    name = submit(
        tt.BUSINESS_TRIP,
        f"{requester}:{trip_from.isoformat()}:{trip_to.isoformat()}",
        Decimal(0),
        requester,
        levels,
        sla_hours,
    )
    frappe.db.set_value(
        REQUEST,
        name,
        {"ticket_type": tt.BUSINESS_TRIP, "trip_from": trip_from, "trip_to": trip_to},
    )
    return name


def submit_own_trip(requester: str, trip_from: date, trip_to: date) -> str:
    """Đường API: cấp duyệt và SLA lấy từ cấu hình, người gọi không chọn được."""
    return submit_business_trip(
        requester, trip_from, trip_to, default_levels(), sla_hours_setting()
    )


def submit_trip_from_ref(ref_name: str, caller: str) -> str:
    """`submit_for_approval` với ref_doctype BUSINESS_TRIP: `ref_name` = `<user>:<từ>:<đến>` và
    `<user>` phải chính là người gọi (không gửi giùm người khác)."""
    user, trip_from, trip_to = tt.parse_trip_ref(ref_name)
    if user != caller:
        raise PermissionDeniedError("business trip belongs to another user")
    return submit_own_trip(caller, trip_from, trip_to)


class FrappeBusinessTrips:
    """BusinessTripPort thật: phiếu APPROVED của người đề nghị giao với khoảng cần tra."""

    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]:
        user = frappe.db.get_value("Employee", employee, "user_id")
        if not user:
            return frozenset()
        rows = frappe.get_all(
            REQUEST,
            filters={
                "ticket_type": tt.BUSINESS_TRIP,
                "status": ser.APPROVED,
                "requester": user,
                "trip_from": ["<=", end],
                "trip_to": [">=", start],
            },
            fields=["trip_from", "trip_to"],
        )
        return tt.expand_trip_days(
            ((frappe.utils.getdate(r.trip_from), frappe.utils.getdate(r.trip_to)) for r in rows),
            start,
            end,
        )


def business_trip_port() -> FrappeBusinessTrips:
    return FrappeBusinessTrips()
