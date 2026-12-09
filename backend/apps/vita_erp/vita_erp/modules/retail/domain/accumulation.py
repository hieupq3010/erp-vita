"""Bậc tích luỹ tính theo đơn vị cơ sở "Túi" (conversion_factor của UOM Item)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class AccLine:
    sku: str
    qty: Decimal
    is_return: bool = False


@dataclass(frozen=True)
class Tier:
    name: str
    min_bags: Decimal


@dataclass(frozen=True)
class Accumulation:
    bags: Decimal
    skipped_skus: tuple[str, ...]  # SKU thiếu quy đổi "Túi": caller ghi log cảnh báo cấu hình


def accumulated_bags(
    lines: Sequence[AccLine],
    factor_to_bag: Mapping[str, Decimal | None],
    participating: frozenset[str],
) -> Accumulation:
    total = Decimal(0)
    skipped: list[str] = []
    for ln in lines:
        if ln.sku not in participating:
            continue
        f = factor_to_bag.get(ln.sku)
        if f is None or f <= 0:
            if ln.sku not in skipped:
                skipped.append(ln.sku)
            continue
        bags = abs(ln.qty) * f
        total += -bags if ln.is_return else bags
    return Accumulation(max(total, Decimal(0)), tuple(skipped))


def pick_tier(bags: Decimal, tiers: Sequence[Tier]) -> Tier | None:
    """Cận dưới đóng: bags >= min_bags; lấy bậc cao nhất đạt."""
    ok = [t for t in tiers if bags >= t.min_bags]
    return max(ok, key=lambda t: t.min_bags) if ok else None
