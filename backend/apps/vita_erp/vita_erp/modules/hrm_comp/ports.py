"""Ports nguồn dữ liệu bảng công (Protocol riêng của module + null-object).

KHÔNG import module hrm/approvals: adapter thật do composition root gắn qua `register_ports`
hoặc cấu hình `frappe.conf["vita_hrm_comp_ports"]` (đường dẫn `module:callable` trả PortSet).
Module nguồn tắt hoặc chưa gắn -> null-object (bảng công trống, không crash).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from vita_erp.vita_core.errors import InvalidArgumentError

from .domain.timesheet import Checkin, LeavePart


class AttendancePort(Protocol):
    def checkins(
        self, employee: str, start: date, end: date
    ) -> Mapping[date, Sequence[Checkin]]: ...

    def add_supplement(self, employee: str, at: datetime, reason: str, _added_by: str) -> None: ...


class LeavePort(Protocol):
    def paid_leave(self, employee: str, start: date, end: date) -> Mapping[date, LeavePart]: ...


class BusinessTripPort(Protocol):
    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]: ...


class HolidayPort(Protocol):
    def holidays(self, start: date, end: date) -> frozenset[date]: ...


class ExemptionPort(Protocol):
    """Vị trí miễn chấm công (`exempt_from_checkin`) và đang Active."""

    def is_exempt(self, employee: str, on: date) -> bool: ...


class NullAttendance:
    def checkins(self, employee: str, start: date, end: date) -> Mapping[date, Sequence[Checkin]]:
        return {}

    def add_supplement(self, employee: str, at: datetime, reason: str, _added_by: str) -> None:
        raise InvalidArgumentError("attendance source unavailable")


class NullLeave:
    def paid_leave(self, employee: str, start: date, end: date) -> Mapping[date, LeavePart]:
        return {}


class NullBusinessTrips:
    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]:
        return frozenset()


class NullHolidays:
    def holidays(self, start: date, end: date) -> frozenset[date]:
        return frozenset()


class NullExemption:
    def is_exempt(self, employee: str, on: date) -> bool:
        return False


@dataclass(frozen=True)
class PortSet:
    attendance: AttendancePort = field(default_factory=NullAttendance)
    leave: LeavePort = field(default_factory=NullLeave)
    trips: BusinessTripPort = field(default_factory=NullBusinessTrips)
    holidays: HolidayPort = field(default_factory=NullHolidays)
    exemption: ExemptionPort = field(default_factory=NullExemption)


_registered: Callable[[], PortSet] | None = None


def register_ports(factory: Callable[[], PortSet] | None) -> None:
    """Composition root gọi một lần (None = gỡ, quay về null-object)."""
    global _registered
    _registered = factory


def resolve_ports(conf_path: str | None = None) -> PortSet:
    """Ưu tiên factory đã đăng ký; sau đó đường dẫn cấu hình `module:callable`; cuối cùng null."""
    if _registered is not None:
        return _registered()
    if conf_path and ":" in conf_path:
        mod, _, attr = conf_path.partition(":")
        factory: Callable[[], PortSet] = getattr(importlib.import_module(mod), attr)
        return factory()
    return PortSet()
