"""Bảng giá bán lẻ + luật kênh (port sạch từ hynozen price_rules/channel_rules).

Số mặc định lấy từ hynozen: 1 thùng = 12 túi; đại lý tối thiểu 20 thùng, NPP 100 thùng;
miễn phí ship từ 2 thùng, phí phẳng 30.000đ; NPP phải trả >= 70% trước khi xuất kho.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

TUI_PER_THUNG = Decimal(12)


@dataclass(frozen=True)
class PriceRule:
    priority: int
    price_mode: str  # "percent" | "fixed"
    price: Decimal = Decimal(0)
    discount_percent: Decimal = Decimal(0)
    min_qty_thung: Decimal = Decimal(0)
    applies_to: str = "all"  # all | group | segment | customer
    target: str = ""
    valid_from: date | None = None
    valid_to: date | None = None
    enabled: bool = True
    allow_promotions: bool = True
    title: str = ""


@dataclass(frozen=True)
class Buyer:
    group: str = ""
    segment: str = ""
    customer: str = ""
    trusted: bool = True  # người lạ gõ SĐT đại lý chỉ nhận luật "all"


@dataclass(frozen=True)
class PriceResult:
    unit_price: Decimal
    rule: PriceRule | None


def _applies(rule: PriceRule, buyer: Buyer) -> bool:
    if rule.applies_to == "all":
        return True
    if not buyer.trusted:
        return False
    mine = {"group": buyer.group, "segment": buyer.segment, "customer": buyer.customer}
    return rule.applies_to in mine and mine[rule.applies_to] == rule.target


def _rule_price(rule: PriceRule, list_price: Decimal) -> Decimal:
    if rule.price_mode == "percent":
        raw = list_price * (1 - rule.discount_percent / Decimal(100))
        return raw.quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return rule.price


def select_price(
    list_price: Decimal, rules: list[PriceRule], qty_tui: Decimal, buyer: Buyer, today: date
) -> PriceResult:
    thung = qty_tui / TUI_PER_THUNG
    best: tuple[int, Decimal, PriceRule] | None = None
    for r in rules:
        if not r.enabled or r.min_qty_thung > thung or not _applies(r, buyer):
            continue
        if (r.valid_from and today < r.valid_from) or (r.valid_to and today > r.valid_to):
            continue
        price = _rule_price(r, list_price)
        if price <= 0:
            continue
        key = (r.priority, price)
        if best is None or key < (best[0], best[1]):
            best = (r.priority, price, r)
    if best is None:
        return PriceResult(list_price, None)
    return PriceResult(best[1], best[2])


# ---- luật kênh ----
@dataclass(frozen=True)
class ChannelSettings:
    dealer_min_thung: Decimal = Decimal(20)
    npp_min_thung: Decimal = Decimal(100)
    free_ship_from_thung: Decimal = Decimal(2)
    ship_flat_fee: Decimal = Decimal(30000)
    npp_credit_pct: Decimal = Decimal(30)


def min_order_violation(group: str, thung: Decimal, s: ChannelSettings, exception: bool) -> bool:
    if exception:
        return False
    if group == "Đại lý":
        return thung < s.dealer_min_thung
    if group == "Nhà phân phối":
        return thung < s.npp_min_thung
    return False


def shipping_fee(group: str, thung: Decimal, s: ChannelSettings) -> Decimal:
    if group in ("Đại lý", "Nhà phân phối"):
        return Decimal(0)
    return Decimal(0) if thung >= s.free_ship_from_thung else s.ship_flat_fee


def npp_credit_ok(paid: Decimal, grand_total: Decimal, s: ChannelSettings) -> bool:
    return paid >= grand_total * (Decimal(100) - s.npp_credit_pct) / Decimal(100)
