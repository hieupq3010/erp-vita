"""Hoa hồng bán lẻ/CTV (port từ hynozen commission_base/commission).

Sửa lỗi gốc: `weekly_share = x if x else 100` coi 0% là 100%. Ở đây 0 là giá trị hợp lệ.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Rates:
    seller: Decimal
    referrer: Decimal
    sale_support: Decimal
    marketing: Decimal
    manager: Decimal
    fund: Decimal
    total_cap: Decimal
    seller_weekly_share: Decimal | None = None  # None = 100%


@dataclass(frozen=True)
class Commission:
    base: Decimal
    seller: Decimal
    seller_weekly: Decimal
    referrer: Decimal
    sale_support: Decimal
    marketing: Decimal
    manager: Decimal
    fund: Decimal
    total: Decimal
    company_keep: Decimal


def validate_rates(r: Rates) -> None:
    parts = (r.seller, r.referrer, r.sale_support, r.marketing, r.manager, r.fund)
    if any(p < 0 for p in parts):
        raise ValueError("rates must be >= 0")
    if sum(parts, Decimal(0)) > r.total_cap:
        raise ValueError("sum of rates exceeds total_cap")
    if r.seller_weekly_share is not None and not Decimal(0) <= r.seller_weekly_share <= HUNDRED:
        raise ValueError("seller_weekly_share must be within 0..100")


def commission_base(
    grand_total: Decimal, shipping: Decimal, voucher_amount: Decimal, addback: Decimal
) -> Decimal:
    """Cơ sở (giá gồm thuế): trừ ship + voucher/thẻ quà, cộng KM công ty chịu."""
    return max(grand_total - shipping - voucher_amount + addback, Decimal(0))


def compute(base: Decimal, r: Rates) -> Commission:
    validate_rates(r)
    cap = base * r.total_cap / HUNDRED
    seller = base * r.seller / HUNDRED
    share = HUNDRED if r.seller_weekly_share is None else r.seller_weekly_share
    parts = {
        "referrer": r.referrer,
        "sale_support": r.sale_support,
        "marketing": r.marketing,
        "manager": r.manager,
        "fund": r.fund,
    }
    amt = {k: base * v / HUNDRED for k, v in parts.items()}
    total = seller + sum(amt.values(), Decimal(0))
    return Commission(
        base=base,
        seller=seller,
        seller_weekly=seller * share / HUNDRED,
        referrer=amt["referrer"],
        sale_support=amt["sale_support"],
        marketing=amt["marketing"],
        manager=amt["manager"],
        fund=amt["fund"],
        total=total,
        company_keep=cap - total,
    )
