"""Chồng khuyến mại phần trăm: COMPOUNDING | ADDITIVE | EXCLUSIVE_BEST_WINS, có trần và sàn."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from vita_erp.vita_core.money import quantize

HUNDRED = Decimal(100)
COMPOUNDING = "COMPOUNDING"
ADDITIVE = "ADDITIVE"
EXCLUSIVE = "EXCLUSIVE_BEST_WINS"
MODES = (COMPOUNDING, ADDITIVE, EXCLUSIVE)


@dataclass(frozen=True)
class PercentPromo:
    promo_id: str
    priority: int
    percent: Decimal


@dataclass(frozen=True)
class StackResult:
    final_price: Decimal
    total_discount: Decimal
    applied: tuple[str, ...]
    capped: bool
    floored: bool


def stack_percent(
    price: Decimal,
    promos: Sequence[PercentPromo],
    mode: str = COMPOUNDING,
    max_discount_cap: Decimal = Decimal(50),
    cost: Decimal | None = None,
    can_override_price: bool = False,
) -> StackResult:
    if mode not in MODES:
        raise ValueError(f"unknown stacking mode {mode}")
    if price < 0 or not Decimal(0) <= max_discount_cap <= HUNDRED:
        raise ValueError("invalid price or cap")
    if any(not Decimal(0) <= p.percent <= HUNDRED for p in promos):
        raise ValueError("percent must be within 0..100")
    ordered = sorted(promos, key=lambda p: (p.priority, p.promo_id))
    if mode == EXCLUSIVE and ordered:
        best = max(ordered, key=lambda p: (p.percent, -p.priority))
        ordered = [best]
    if mode == ADDITIVE:
        pct = sum((p.percent for p in ordered), Decimal(0))
        raw_final = price * (1 - min(pct, HUNDRED) / HUNDRED)
    else:
        raw_final = price
        for p in ordered:
            raw_final = raw_final * (1 - p.percent / HUNDRED)
    min_by_cap = price * (1 - max_discount_cap / HUNDRED)
    capped = raw_final < min_by_cap
    final = max(raw_final, min_by_cap)
    floored = False
    if cost is not None and not can_override_price and final < cost:
        final, floored = min(cost, price), True
    final = max(quantize(final, 0), Decimal(0))
    return StackResult(final, price - final, tuple(p.promo_id for p in ordered), capped, floored)
