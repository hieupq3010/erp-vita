# ruff: noqa: E501
"""Hồ sơ khách hàng 360: chu kỳ uống, LTV/AOV, điểm hồ sơ, gộp timeline (thuần, Decimal)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.money import quantize

BAGS_PER_THUNG = Decimal(12)  # mặc định; thực tế đọc từ conversion_factor UOM (quyết định #3)
DEFAULT_DAYS_PER_THUNG = Decimal(10)
LTV_STAGES: frozenset[str] = frozenset({"Đang đóng gói", "Đang giao", "Hoàn tất"})
TIMELINE_LIMIT = 30


@dataclass(frozen=True)
class CycleOrder:
    day: date
    bags: Decimal  # tổng túi quy đổi của đơn (đã qua conversion_factor)


@dataclass(frozen=True)
class DrinkCycle:
    thung_total: Decimal
    days_per_thung: Decimal
    next_date: date | None
    days_left: int | None


def _round_int(v: Decimal) -> int:
    return int(v.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def drink_cycle(
    orders: Sequence[CycleOrder],
    today: date,
    *,
    bags_per_thung: Decimal = BAGS_PER_THUNG,
    default_days_per_thung: Decimal = DEFAULT_DAYS_PER_THUNG,
) -> DrinkCycle:
    """Chu kỳ uống: thùng/đơn = túi/12; từ 2 đơn: days_per = (ngày cuối - ngày đầu) / tổng thùng TRỪ đơn
    cuối (<= 0 thì dùng mặc định); next = ngày đơn cuối + round(thùng đơn cuối x days_per)."""
    if bags_per_thung <= 0:
        raise InvalidArgumentError("Quy đổi túi/thùng phải lớn hơn 0")
    if not orders:
        return DrinkCycle(Decimal(0), default_days_per_thung, None, None)
    ordered = sorted(orders, key=lambda o: o.day)
    thung = [o.bags / bags_per_thung for o in ordered]
    last = ordered[-1]
    days_per = default_days_per_thung
    if len(ordered) >= 2:
        prior = sum(thung[:-1], Decimal(0))
        span = Decimal((last.day - ordered[0].day).days)
        if prior > 0 and span > 0:
            days_per = span / prior
    nxt = last.day + timedelta(days=_round_int(thung[-1] * days_per))
    return DrinkCycle(sum(thung, Decimal(0)), days_per, nxt, (nxt - today).days)


@dataclass(frozen=True)
class OrderRow:
    name: str
    day: date
    stage: str
    grand_total: Decimal


@dataclass(frozen=True)
class SpendSummary:
    ltv: Decimal
    aov: Decimal
    order_count: int


def spend_summary(orders: Sequence[OrderRow]) -> SpendSummary:
    """LTV = Σ grand_total đơn có stage thuộc LTV_STAGES; AOV = làm tròn LTV / số đơn đó."""
    counted = [o for o in orders if o.stage in LTV_STAGES]
    ltv = sum((o.grand_total for o in counted), Decimal(0))
    if not counted:
        return SpendSummary(Decimal(0), Decimal(0), 0)
    aov = (ltv / len(counted)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return SpendSummary(quantize(ltv), aov, len(counted))


@dataclass(frozen=True)
class ProfileFields:
    name: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    tax_id: str = ""
    birthday: date | None = None
    group: str = ""
    owner: str = ""


def profile_score(p: ProfileFields) -> int:
    """Điểm đầy đủ hồ sơ 0-100 (mỗi trường có trọng số cố định, tổng 100)."""
    weights = (
        (bool(p.name.strip()), 20), (bool(p.phone.strip()), 20), (bool(p.email.strip()), 10),
        (bool(p.address.strip()), 15), (bool(p.tax_id.strip()), 10), (p.birthday is not None, 5),
        (bool(p.group.strip()), 10), (bool(p.owner.strip()), 10),
    )  # fmt: skip
    return sum(w for ok, w in weights if ok)


@dataclass(frozen=True)
class TimelineItem:
    day: date
    kind: str  # order | conversation | call | ticket | contract
    ref: str
    title: str


def merge_timeline(
    *sources: Sequence[TimelineItem], limit: int = TIMELINE_LIMIT
) -> tuple[TimelineItem, ...]:
    """Gộp các nguồn, mới nhất trước, tối đa `limit` (30) mục; bỏ trùng (kind, ref)."""
    seen: set[tuple[str, str]] = set()
    items: list[TimelineItem] = []
    for src in sources:
        for it in src:
            k = (it.kind, it.ref)
            if k not in seen:
                seen.add(k)
                items.append(it)
    items.sort(key=lambda i: (i.day, i.kind, i.ref), reverse=True)
    return tuple(items[:limit])


@dataclass(frozen=True)
class TicketRow:
    name: str
    day: date
    status: str
    subject: str


@dataclass(frozen=True)
class ContractRow:
    name: str
    day: date
    status: str
    amount: Decimal


@dataclass(frozen=True)
class Customer360:
    customer: str
    profile_score: int
    ltv: Decimal
    aov: Decimal
    order_count: int
    receivable: Decimal
    open_tickets: int
    active_contracts: int
    cycle: DrinkCycle
    timeline: tuple[TimelineItem, ...]
    sources_available: tuple[str, ...]  # nguồn thật sự có dữ liệu/Port bật


def aggregate_360(
    customer: str,
    profile: ProfileFields,
    orders: Sequence[OrderRow],
    order_bags: Sequence[CycleOrder],
    receivable: Decimal,
    tickets: Sequence[TicketRow],
    contracts: Sequence[ContractRow],
    today: date,
    available: Sequence[str] = (),
) -> Customer360:
    spend = spend_summary(orders)
    timeline = merge_timeline(
        [TimelineItem(o.day, "order", o.name, o.name) for o in orders],
        [TimelineItem(t.day, "ticket", t.name, t.subject) for t in tickets],
        [TimelineItem(c.day, "contract", c.name, c.name) for c in contracts],
    )
    return Customer360(
        customer=customer,
        profile_score=profile_score(profile),
        ltv=spend.ltv,
        aov=spend.aov,
        order_count=spend.order_count,
        receivable=quantize(receivable),
        open_tickets=sum(1 for t in tickets if t.status not in ("Closed", "Resolved")),
        active_contracts=sum(1 for c in contracts if c.status == "Active"),
        cycle=drink_cycle(order_bags, today),
        timeline=timeline,
        sources_available=tuple(available),
    )
