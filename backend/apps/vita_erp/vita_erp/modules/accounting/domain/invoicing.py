"""Tổng hợp hoá đơn (thuế nội/ngoại) và đối chiếu công nợ (phân bổ thanh toán FIFO)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import quantize

HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Line:
    qty: Decimal
    unit_price: Decimal
    discount_percent: Decimal = Decimal(0)
    tax_percent: Decimal = Decimal(0)


@dataclass(frozen=True)
class Totals:
    net: Decimal
    tax: Decimal
    total: Decimal


def line_totals(line: Line, tax_inclusive: bool, places: int = 2) -> Totals:
    gross = line.qty * line.unit_price * (1 - line.discount_percent / HUNDRED)
    rate = line.tax_percent / HUNDRED
    if tax_inclusive:
        total = quantize(gross, places)
        net = quantize(total / (1 + rate), places)
        tax = total - net
    else:
        net = quantize(gross, places)
        tax = quantize(net * rate, places)
        total = net + tax
    assert_invariant(net + tax == total, "invoice.line_total")
    return Totals(net, tax, total)


def document_totals(lines: Sequence[Line], tax_inclusive: bool, places: int = 2) -> Totals:
    parts = [line_totals(ln, tax_inclusive, places) for ln in lines]
    net = sum((p.net for p in parts), Decimal(0))
    tax = sum((p.tax for p in parts), Decimal(0))
    total = sum((p.total for p in parts), Decimal(0))
    assert_invariant(net + tax == total, "invoice.document_total")
    return Totals(net, tax, total)


def allocate_payment(
    outstanding: Sequence[tuple[str, Decimal]], payment: Decimal
) -> tuple[list[tuple[str, Decimal]], Decimal]:
    """Phân bổ FIFO theo thứ tự hoá đơn truyền vào; trả (phân bổ, tiền thừa)."""
    if payment < 0 or any(o < 0 for _, o in outstanding):
        raise ValueError("negative amounts")
    left = payment
    out: list[tuple[str, Decimal]] = []
    for inv, due in outstanding:
        if left <= 0:
            break
        take = min(left, due)
        if take > 0:
            out.append((inv, take))
            left -= take
    assert_invariant(sum((a for _, a in out), Decimal(0)) + left == payment, "payment.conservation")
    return out, left
