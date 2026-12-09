"""Báo giá: tổng tiền Decimal và bảng chuyển trạng thái (hàm thuần, không I/O)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from vita_erp.vita_core.contracts import StockRequest
from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import quantize

HUNDRED = Decimal(100)

DRAFT = "Draft"
PENDING = "Pending Approval"
APPROVED = "Approved"
REJECTED = "Rejected"
CONFIRMED = "Confirmed"
CANCELLED = "Cancelled"

CANCEL_REASON = "CANCELLED"  # khớp inventory.reservation_hooks.CANCEL_REASON

TRANSITIONS: dict[str, frozenset[str]] = {
    DRAFT: frozenset({PENDING, CANCELLED}),
    PENDING: frozenset({APPROVED, REJECTED, CANCELLED}),
    APPROVED: frozenset({CONFIRMED, CANCELLED}),
    REJECTED: frozenset({DRAFT}),
    CONFIRMED: frozenset({CANCELLED}),
    CANCELLED: frozenset(),
}


class BadTransitionError(VitaError):
    code = "ERR_BAD_TRANSITION"
    http_status = 409


@dataclass(frozen=True)
class QuoteLine:
    qty: Decimal
    unit_price: Decimal
    tax_rate: Decimal = Decimal(0)  # phần trăm, 0..100


@dataclass(frozen=True)
class QuotationTotals:
    net: Decimal
    tax: Decimal
    total: Decimal


def quotation_totals(lines: Sequence[QuoteLine], tax_inclusive: bool) -> QuotationTotals:
    """Net/thuế/tổng. Giá gồm thuế: net = gross / (1 + rate); tách thuế theo từng dòng."""
    net = Decimal(0)
    tax = Decimal(0)
    for ln in lines:
        if ln.qty < 0 or ln.unit_price < 0:
            raise ValueError("qty and unit_price must be >= 0")
        if not Decimal(0) <= ln.tax_rate <= HUNDRED:
            raise ValueError("tax_rate must be within 0..100")
        amount = ln.qty * ln.unit_price
        rate = ln.tax_rate / HUNDRED
        if tax_inclusive:
            line_net = quantize(amount / (1 + rate))
            line_tax = quantize(amount) - line_net
        else:
            line_net = quantize(amount)
            line_tax = quantize(line_net * rate)
        net += line_net
        tax += line_tax
    total = net + tax
    assert_invariant(total == net + tax, "quotation.total_eq_net_plus_tax")
    assert_invariant(net >= 0 and tax >= 0, "quotation.non_negative")
    return QuotationTotals(net, tax, total)


def assert_transition(current: str, target: str) -> None:
    allowed = TRANSITIONS.get(current)
    if allowed is None or target not in allowed:
        raise BadTransitionError(f"illegal transition {current} -> {target}")


def can_edit(status: str) -> bool:
    return status in (DRAFT, REJECTED)


class MissingWarehouseError(VitaError):
    code = "ERR_QUOTATION"
    http_status = 400


def stock_requirements(
    lines: Sequence[Mapping[str, Any]], default_warehouse: str
) -> tuple[StockRequest, ...]:
    """Gộp các dòng tồn kho theo (item, warehouse). Dòng không có `item` là dịch vụ: bỏ qua.

    Dòng thiếu `warehouse` dùng kho mặc định; cả hai đều trống thì lỗi rõ ràng (không đoán kho).
    """
    totals: dict[tuple[str, str], Decimal] = {}
    for ln in lines:
        item = str(ln.get("item") or "")
        qty = Decimal(str(ln["qty"]))
        if not item or qty <= 0:
            continue
        warehouse = str(ln.get("warehouse") or default_warehouse)
        if not warehouse:
            raise MissingWarehouseError(f"no warehouse for item {item}")
        key = (item, warehouse)
        totals[key] = totals.get(key, Decimal(0)) + qty
    return tuple(StockRequest(i, w, t) for (i, w), t in sorted(totals.items()))


def confirm_plan(
    status: str, lines: Sequence[Mapping[str, Any]], default_warehouse: str
) -> tuple[StockRequest, ...]:
    """Xác nhận chỉ từ Approved (ném BadTransitionError nếu khác); trả các yêu cầu cần giữ chỗ."""
    assert_transition(status, CONFIRMED)
    return stock_requirements(lines, default_warehouse)


def cancel_plan(status: str) -> bool:
    """True nếu cần đổi trạng thái sang Cancelled; Cancelled rồi thì False (huỷ lặp = idempotent).

    Dù thế nào service vẫn gọi release (idempotent) để dọn giữ chỗ còn sót.
    """
    if status == CANCELLED:
        return False
    assert_transition(status, CANCELLED)
    return True
