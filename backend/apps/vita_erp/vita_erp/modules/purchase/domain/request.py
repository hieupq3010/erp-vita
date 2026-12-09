"""Yêu cầu mua hàng (thuần): tổng tiền Decimal, bảng chuyển trạng thái, ngưỡng duyệt."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.money import quantize

DRAFT = "Draft"
PENDING_APPROVAL = "Pending Approval"
APPROVED = "Approved"
REJECTED = "Rejected"
PO_CREATED = "PO Created"
PARTIALLY_RECEIVED = "Partially Received"
COMPLETED = "Completed"
CANCELLED = "Cancelled"

SUBMIT = "submit"
APPROVE = "approve"
REJECT = "reject"
REOPEN = "reopen"
CREATE_PO = "create_po"
RECEIVE_PARTIAL = "receive_partial"
RECEIVE_FULL = "receive_full"
CANCEL = "cancel"

# Lý do khi đóng phiếu duyệt đang mở lúc huỷ yêu cầu mua hàng
CANCEL_REASON = "PURCHASE_REQUEST_CANCELLED"

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)


class BadTransitionError(VitaError):
    code = "ERR_BAD_TRANSITION"
    http_status = 409


class InvalidLineError(VitaError):
    code = "ERR_INVALID_LINE"
    http_status = 400


class InvalidReceiptError(VitaError):
    code = "ERR_INVALID_RECEIPT"
    http_status = 400


TRANSITIONS: dict[tuple[str, str], str] = {
    (DRAFT, SUBMIT): PENDING_APPROVAL,
    (PENDING_APPROVAL, APPROVE): APPROVED,
    (PENDING_APPROVAL, REJECT): REJECTED,
    (REJECTED, REOPEN): DRAFT,
    # Vòng đời PO: chỉ yêu cầu đã duyệt mới tạo PO; nhận hàng một phần lặp lại được đến khi đủ.
    (APPROVED, CREATE_PO): PO_CREATED,
    (PO_CREATED, RECEIVE_PARTIAL): PARTIALLY_RECEIVED,
    (PO_CREATED, RECEIVE_FULL): COMPLETED,
    (PARTIALLY_RECEIVED, RECEIVE_PARTIAL): PARTIALLY_RECEIVED,
    (PARTIALLY_RECEIVED, RECEIVE_FULL): COMPLETED,
    # Huỷ: chỉ khi chưa nhận hàng. Đã nhận một phần thì phải đi đường trả hàng/đóng thủ công.
    (DRAFT, CANCEL): CANCELLED,
    (PENDING_APPROVAL, CANCEL): CANCELLED,
    (APPROVED, CANCEL): CANCELLED,
    (REJECTED, CANCEL): CANCELLED,
    (PO_CREATED, CANCEL): CANCELLED,
}


def next_status(current: str, event: str) -> str:
    try:
        return TRANSITIONS[(current, event)]
    except KeyError:
        raise BadTransitionError(f"cannot {event} from {current}") from None


def ordered_qty(lines: Sequence[Line]) -> Decimal:
    """Tổng số lượng đặt (Σ qty các dòng)."""
    return sum((ln.qty for ln in lines), _ZERO)


def plan_receipt(ordered: Decimal, received: Decimal, delta: Decimal | None) -> tuple[Decimal, str]:
    """Nhận hàng: trả (tổng đã nhận mới, sự kiện). `delta=None` nghĩa là nhận nốt phần còn lại.

    Nhận đủ (tổng đã nhận == đã đặt) -> RECEIVE_FULL; chưa đủ -> RECEIVE_PARTIAL. Số nhận phải
    dương và không làm tổng vượt số đặt (ERR_INVALID_RECEIPT); chưa đặt gì thì không có gì để nhận.
    """
    if ordered <= _ZERO or received < _ZERO or received > ordered:
        raise InvalidReceiptError("nothing to receive: ordered quantity is not positive")
    take = ordered - received if delta is None else delta
    if not take.is_finite() or take <= _ZERO:
        raise InvalidReceiptError("received quantity must be positive")
    new_total = received + take
    if new_total > ordered:
        raise InvalidReceiptError("received quantity exceeds ordered quantity")
    return new_total, (RECEIVE_FULL if new_total == ordered else RECEIVE_PARTIAL)


def parse_qty(value: Any, field: str) -> Decimal:
    """Số lượng nhận từ API: chuỗi/số nguyên, cấm float (giống `_dec`)."""
    return _dec(value, field)


@dataclass(frozen=True)
class Line:
    qty: Decimal
    unit_price: Decimal
    discount_pct: Decimal = _ZERO

    def __post_init__(self) -> None:
        if self.qty <= _ZERO:
            raise InvalidLineError("qty must be positive")
        if self.unit_price < _ZERO:
            raise InvalidLineError("unit_price must not be negative")
        if not _ZERO <= self.discount_pct <= _HUNDRED:
            raise InvalidLineError("discount_pct must be within 0..100")


def _dec(value: Any, field: str) -> Decimal:
    if isinstance(value, float):
        raise InvalidLineError(f"{field}: float not allowed, use Decimal/str")
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        raise InvalidLineError(f"{field}: not a number") from None
    if not d.is_finite():
        raise InvalidLineError(f"{field}: not finite")
    return d


def lines_from_json(text: str) -> list[Line]:
    """Đọc lines_json; số JSON parse thẳng sang Decimal (không qua float)."""
    try:
        raw: Any = json.loads(text or "[]", parse_float=Decimal)
    except ValueError as e:
        raise InvalidLineError(f"invalid lines_json: {e}") from e
    if not isinstance(raw, list):
        raise InvalidLineError("lines_json must be a list")
    out: list[Line] = []
    for row in raw:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(row, Mapping):
            raise InvalidLineError("each line must be an object")
        r: Mapping[str, Any] = row  # pyright: ignore[reportUnknownVariableType]
        out.append(
            Line(
                _dec(r.get("qty"), "qty"),
                _dec(r.get("unit_price"), "unit_price"),
                _dec(r.get("discount", 0), "discount"),
            )
        )
    return out


def total_from_lines(lines: Sequence[Line]) -> Decimal:
    """Tổng = Σ quantize(qty*unit_price*(1-discount%)), làm tròn từng dòng (HALF_UP, 2 số)."""
    total = _ZERO
    for ln in lines:
        gross = ln.qty * ln.unit_price * (Decimal(1) - ln.discount_pct / _HUNDRED)
        total += quantize(gross)
    return quantize(total)


def needs_approval(total: Decimal, threshold: Decimal) -> bool:
    """Tổng đạt hoặc vượt ngưỡng thì phải qua duyệt."""
    return total >= threshold
