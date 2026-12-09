"""Port liên module + null-object fallback khi module đích tắt (module không import chéo nhau)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from .errors import ModuleDisabledError
from .registry import effective_state


@dataclass(frozen=True)
class ApprovalOutcome:
    approved: bool
    pending: bool
    reason: str = ""


class ApprovalPort(Protocol):
    def request(
        self, doctype: str, name: str, amount: Decimal, requester: str
    ) -> ApprovalOutcome: ...

    def cancel_open_requests(self, doctype: str, name: str, reason: str) -> int:
        """Đóng mọi phiếu duyệt còn mở của chứng từ (chuyển REJECTED kèm lý do trong audit).

        Phiếu đã đóng giữ nguyên; gọi lại trả 0 (idempotent). Trả số phiếu vừa đóng.
        """
        ...


class DirectApproval:
    """Fallback khi mod_approvals tắt: chứng từ đi thẳng luồng xác nhận chuẩn."""

    def request(
        self,
        doctype: str,
        name: str,
        amount: Decimal,
        requester: str,
    ) -> ApprovalOutcome:
        return ApprovalOutcome(approved=True, pending=False, reason=f"direct:{doctype}")

    def cancel_open_requests(self, doctype: str, name: str, reason: str) -> int:
        return 0  # mod_approvals tắt: không có phiếu duyệt nào để đóng


class BusinessTripPort(Protocol):
    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]: ...


class NoBusinessTrips:
    """Fallback khi mod_approvals tắt: không có ngày công tác nào được duyệt."""

    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]:
        return frozenset()


@dataclass(frozen=True)
class StockRequest:
    """Một yêu cầu giữ chỗ đã gộp theo (item, warehouse)."""

    item: str
    warehouse: str
    qty: Decimal


class StockReservationPort(Protocol):
    def reserve(self, reserved_for: str, lines: Sequence[StockRequest]) -> None:
        """Giữ chỗ tất cả dòng hoặc không dòng nào; thiếu tồn -> InsufficientStockError."""
        ...

    def release(self, reserved_for: str, reason: str) -> int:
        """Trả toàn bộ giữ chỗ còn RESERVED của chứng từ; gọi lại không làm gì. Trả số dòng đổi."""
        ...


class NoStockReservation:
    """Fallback khi mod_inventory tắt: không thể giữ chỗ nên có dòng hàng thì từ chối rõ ràng.

    Không bỏ qua im lặng: bán hàng tồn kho mà không giữ chỗ sẽ gây bán vượt. Báo giá chỉ có dịch vụ
    (không dòng tồn kho) vẫn xác nhận được vì `lines` rỗng.
    """

    def reserve(self, reserved_for: str, lines: Sequence[StockRequest]) -> None:
        if lines:
            raise ModuleDisabledError("mod_inventory disabled: cannot reserve stock")

    def release(self, reserved_for: str, reason: str) -> int:
        return 0


class Ports:
    """Tra cứu port theo trạng thái module hiệu lực; tắt -> trả null-object."""

    def __init__(self, requested: Mapping[str, bool]) -> None:
        self._on = effective_state(requested)
        self._approval_impl: Callable[[], ApprovalPort] | None = None
        self._trip_impl: Callable[[], BusinessTripPort] | None = None
        self._stock_impl: Callable[[], StockReservationPort] | None = None

    def register_approval(self, factory: Callable[[], ApprovalPort]) -> None:
        self._approval_impl = factory

    def register_business_trip(self, factory: Callable[[], BusinessTripPort]) -> None:
        self._trip_impl = factory

    def register_stock_reservation(self, factory: Callable[[], StockReservationPort]) -> None:
        self._stock_impl = factory

    @property
    def stock_reservation(self) -> StockReservationPort:
        if self._on.get("mod_inventory", False) and self._stock_impl is not None:
            return self._stock_impl()
        return NoStockReservation()

    @property
    def business_trip(self) -> BusinessTripPort:
        if self._on.get("mod_approvals", False) and self._trip_impl is not None:
            return self._trip_impl()
        return NoBusinessTrips()

    @property
    def approval(self) -> ApprovalPort:
        if self._on.get("mod_approvals", False) and self._approval_impl is not None:
            return self._approval_impl()
        return DirectApproval()
