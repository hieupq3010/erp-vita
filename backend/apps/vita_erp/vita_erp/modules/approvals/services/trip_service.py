"""Phiếu công tác = Vita Approval Request loại BUSINESS_TRIP (không có DocType riêng)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from ..domain import serialization as ser
from ..domain import ticket_types as tt
from .approval_service import REQUEST, submit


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
