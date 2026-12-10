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


@dataclass(frozen=True)
class TenderRef:
    """Gói thầu liên quan (hiển thị ở Deal/Khách hàng); chỉ dữ liệu không nhạy cảm."""

    name: str
    tender_name: str
    customer: str
    status: str
    giai_doan: str
    bid_close: date | None


class TenderLinkPort(Protocol):
    def packages_for_customer(self, customer: str) -> Sequence[TenderRef]:
        """Gói thầu của khách (chỉ gói người gọi được phép thấy)."""
        ...


class NoTenderLinks:
    """Fallback khi mod_tender_kanban tắt: không có gói thầu liên quan."""

    def packages_for_customer(self, customer: str) -> Sequence[TenderRef]:
        return ()


class WorkItemPort(Protocol):
    def create_work_item(
        self, title: str, assignee: str, due_date: str, link_doctype: str, link_name: str
    ) -> str:
        """Tạo Việc (mod_projects) gắn với chứng từ; trả tên việc."""
        ...


class NoWorkItems:
    """Fallback khi mod_projects tắt: không tạo việc liên kết (trả rỗng, không lỗi)."""

    def create_work_item(
        self, title: str, assignee: str, due_date: str, link_doctype: str, link_name: str
    ) -> str:
        return ""


class WorkHandoverPort(Protocol):
    """Bàn giao việc khi nghỉ phép (mod_hrm -> mod_projects): chuyển Việc mở có hạn trong kỳ nghỉ sang người nhận."""

    def hand_over(self, from_user: str, to_user: str, start: str, end: str) -> list[str]:
        """Trả tên các Việc đã chuyển (rỗng nếu không có)."""
        ...

    def give_back(self, items: Sequence[str], from_user: str, to_user: str) -> int:
        """Trả lại cho `from_user` những Việc còn mở và vẫn đang ở `to_user`; trả số Việc đã trả."""
        ...


class NoWorkHandover:
    """Fallback khi mod_projects tắt: không chuyển gì."""

    def hand_over(self, from_user: str, to_user: str, start: str, end: str) -> list[str]:
        return []

    def give_back(self, items: Sequence[str], from_user: str, to_user: str) -> int:
        return 0


class Ports:
    """Tra cứu port theo trạng thái module hiệu lực; tắt -> trả null-object."""

    def __init__(self, requested: Mapping[str, bool]) -> None:
        self._on = effective_state(requested)
        self._approval_impl: Callable[[], ApprovalPort] | None = None
        self._trip_impl: Callable[[], BusinessTripPort] | None = None
        self._stock_impl: Callable[[], StockReservationPort] | None = None
        self._tender_link_impl: Callable[[], TenderLinkPort] | None = None
        self._work_item_impl: Callable[[], WorkItemPort] | None = None
        self._handover_impl: Callable[[], WorkHandoverPort] | None = None

    def register_approval(self, factory: Callable[[], ApprovalPort]) -> None:
        self._approval_impl = factory

    def register_business_trip(self, factory: Callable[[], BusinessTripPort]) -> None:
        self._trip_impl = factory

    def register_stock_reservation(self, factory: Callable[[], StockReservationPort]) -> None:
        self._stock_impl = factory

    def register_tender_link(self, factory: Callable[[], TenderLinkPort]) -> None:
        self._tender_link_impl = factory

    def register_work_items(self, factory: Callable[[], WorkItemPort]) -> None:
        self._work_item_impl = factory

    def register_work_handover(self, factory: Callable[[], WorkHandoverPort]) -> None:
        self._handover_impl = factory

    @property
    def work_handover(self) -> WorkHandoverPort:
        if self._on.get("mod_projects", False) and self._handover_impl is not None:
            return self._handover_impl()
        return NoWorkHandover()

    @property
    def tender_link(self) -> TenderLinkPort:
        if self._on.get("mod_tender_kanban", False) and self._tender_link_impl is not None:
            return self._tender_link_impl()
        return NoTenderLinks()

    @property
    def work_items(self) -> WorkItemPort:
        if self._on.get("mod_projects", False) and self._work_item_impl is not None:
            return self._work_item_impl()
        return NoWorkItems()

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
