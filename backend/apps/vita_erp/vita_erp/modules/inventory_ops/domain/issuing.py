"""Xuất kho: chọn lô (chỉ định hoặc FEFO), kiểm tra, ghi sổ (thuần, Decimal)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.invariants import assert_invariant

from .common import NO_EXPIRY_SORT, Key, Stock, assert_stock_valid, move, total_qty
from .errors import IssueValidationError


@dataclass(frozen=True)
class LotStock:
    lot: str
    qty: Decimal
    expiry: date | None = None
    location: str = ""


def is_eligible(lot: LotStock, today: date) -> bool:
    """Bỏ lô hết hàng và lô đã hết hạn (hạn < hôm nay)."""
    return lot.qty > 0 and (lot.expiry is None or lot.expiry >= today)


def fefo_key(lot: LotStock) -> tuple[date, Decimal, str]:
    """Hết hạn trước; lô không hạn xếp cuối; cùng hạn thì tồn nhiều trước; sau cùng theo mã lô."""
    return (lot.expiry or NO_EXPIRY_SORT, -lot.qty, lot.lot)


@dataclass(frozen=True)
class IssuePlan:
    picks: tuple[tuple[str, Decimal], ...]
    shortage: Decimal


def plan_issue(
    lots: list[LotStock], requested: Decimal, today: date, designated_lot: str | None = None
) -> IssuePlan:
    """Lô chỉ định -> CHỈ xuất đúng lô đó (không FEFO). Không chỉ định -> FEFO."""
    if requested <= 0:
        raise IssueValidationError("qty phải > 0")
    if designated_lot:
        lot = next((x for x in lots if x.lot == designated_lot), None)
        if lot is None or lot.qty <= 0:
            raise IssueValidationError("LOT_NOT_AVAILABLE")
        if lot.expiry is not None and lot.expiry < today:
            raise IssueValidationError("LOT_EXPIRED")
        if requested > lot.qty:
            raise IssueValidationError("QTY_OVER_STOCK")
        return IssuePlan(((lot.lot, requested),), Decimal(0))
    remaining = requested
    picks: list[tuple[str, Decimal]] = []
    for lot in sorted((x for x in lots if is_eligible(x, today)), key=fefo_key):
        if remaining <= 0:
            break
        take = min(remaining, lot.qty)
        picks.append((lot.lot, take))
        remaining -= take
    taken = sum((q for _, q in picks), Decimal(0))
    assert_invariant(taken + remaining == requested, "issue.conservation")
    return IssuePlan(tuple(picks), remaining)


def lots_in(
    stock: Stock, warehouse: str, item: str, expiries: dict[str, date] | None = None
) -> list[LotStock]:
    exp = expiries or {}
    return [
        LotStock(lot, q, exp.get(lot))
        for (w, i, lot), q in stock.items()
        if w == warehouse and i == item
    ]


def simulate_issue(
    stock: Stock,
    warehouse: str,
    item: str,
    qty: Decimal,
    today: date,
    *,
    expiries: dict[str, date] | None = None,
    designated_lot: str | None = None,
) -> tuple[IssuePlan, dict[Key, Decimal]]:
    """Không ghi DB. Thiếu tồn -> IssuePlan.shortage > 0 và sổ giữ nguyên (không xuất một phần)."""
    plan = plan_issue(lots_in(stock, warehouse, item, expiries), qty, today, designated_lot)
    if plan.shortage > 0:
        return plan, dict(stock)
    before = total_qty(stock)
    out = dict(stock)
    for lot, q in plan.picks:
        out = move(out, (warehouse, item, lot), -q)
    assert_invariant(total_qty(out) == before - qty, "issue.total")
    assert_stock_valid(out, "issue")
    return plan, out


def post_issue(
    stock: Stock,
    warehouse: str,
    item: str,
    qty: Decimal,
    today: date,
    *,
    expiries: dict[str, date] | None = None,
    designated_lot: str | None = None,
) -> dict[Key, Decimal]:
    plan, out = simulate_issue(
        stock, warehouse, item, qty, today, expiries=expiries, designated_lot=designated_lot
    )
    if plan.shortage > 0:
        raise IssueValidationError("QTY_OVER_STOCK")
    return out
