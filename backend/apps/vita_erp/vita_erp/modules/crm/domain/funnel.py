"""Phễu nâng cao (thuần): mục tiêu quý/tháng, tỷ lệ chuyển bước 365 ngày, tỷ lệ thắng 12 tháng, Deal đứng yên.

Không I/O, tiền/tỷ lệ dùng Decimal. Nguồn sự kiện chuyển bước là bản ghi audit `stage` của Deal.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.money import quantize

from . import deal as dl

STALLED_DAYS = 14  # trùng ngưỡng khối "Deal đứng yên" ở trang Hôm nay
CONVERSION_WINDOW_DAYS = 365
WIN_WINDOW_MONTHS = 12
PERIODS = ("YEAR", "QUARTER", "MONTH")
_PCT = Decimal("0.1")


def pct(num: int | Decimal, den: int | Decimal) -> Decimal | None:
    """Phần trăm làm tròn 1 chữ số thập phân; mẫu số 0 -> None (không bịa 0%)."""
    if den == 0:
        return None
    return (Decimal(num) * 100 / Decimal(den)).quantize(_PCT, rounding=ROUND_HALF_UP)


def quarter_of(d: date) -> tuple[int, int]:
    return d.year, (d.month - 1) // 3 + 1


def quarter_range(year: int, q: int) -> tuple[date, date]:
    """[đầu quý, cuối quý] (đóng hai đầu)."""
    if q not in (1, 2, 3, 4):
        raise InvalidArgumentError("Quý phải từ 1 đến 4")
    start = date(year, 3 * q - 2, 1)
    nxt = date(year + 1, 1, 1) if q == 4 else date(year, 3 * q + 1, 1)
    return start, nxt - timedelta(days=1)


def months_ago(today: date, months: int) -> date:
    y, m = divmod(today.year * 12 + today.month - 1 - months, 12)
    day = min(today.day, 28)
    return date(y, m + 1, day)


# ---------------------------------------------------------------- mục tiêu
@dataclass(frozen=True)
class Target:
    period: str  # YEAR | QUARTER | MONTH
    year: int
    index: int  # YEAR: 0; QUARTER: 1-4; MONTH: 1-12
    amount: Decimal


def validate_target(period: str, year: int, index: int, amount: Decimal) -> Target:
    if period not in PERIODS:
        raise InvalidArgumentError("Loại kỳ mục tiêu không hợp lệ")
    if not 2000 <= year <= 2100:
        raise InvalidArgumentError("Năm mục tiêu không hợp lệ")
    lim = {"YEAR": (0, 0), "QUARTER": (1, 4), "MONTH": (1, 12)}[period]
    if not lim[0] <= index <= lim[1]:
        raise InvalidArgumentError("Chỉ số kỳ mục tiêu không hợp lệ")
    if amount < 0:
        raise InvalidArgumentError("Mục tiêu không được âm")
    return Target(period, year, index, quantize(amount, 0))


def quarter_target(targets: Iterable[Target], year: int, q: int) -> tuple[Decimal | None, str]:
    """Mục tiêu của quý: ưu tiên mục tiêu QUARTER, rồi tổng 3 tháng MONTH (khi có), rồi YEAR/4.

    Trả (số tiền | None khi chưa đặt, nguồn: QUARTER|MONTH|YEAR|"")."""
    mine = [t for t in targets if t.year == year]
    for t in mine:
        if t.period == "QUARTER" and t.index == q:
            return t.amount, "QUARTER"
    months = [t.amount for t in mine if t.period == "MONTH" and (t.index - 1) // 3 + 1 == q]
    if months:
        return sum(months, Decimal(0)), "MONTH"
    for t in mine:
        if t.period == "YEAR":
            return quantize(t.amount / 4, 0), "YEAR"
    return None, ""


def coverage(weighted: Decimal, target: Decimal | None, signed: Decimal) -> Decimal | None:
    """Độ phủ = phễu có trọng số / phần mục tiêu còn thiếu (%). Đã đủ mục tiêu hoặc chưa đặt -> None."""
    if target is None:
        return None
    remaining = target - signed
    if remaining <= 0:
        return None
    return pct(weighted, remaining)


# ---------------------------------------------------------------- chuyển bước 365 ngày
@dataclass(frozen=True)
class StageEvent:
    deal: str
    pipeline: str
    from_stage: str
    to_stage: str
    on: date


@dataclass(frozen=True)
class StageRate:
    stage: str
    advanced: int  # rời bước sang bước SAU (không phải Thua) trong cửa sổ
    lost: int  # rời bước vì Thua
    pending: int  # đang ở bước (chưa có kết quả)
    rate: Decimal | None  # advanced / (advanced + lost) %


def stage_conversion(
    pipeline: str,
    events: Iterable[StageEvent],
    open_by_stage: Mapping[str, int],
    today: date,
    window_days: int = CONVERSION_WINDOW_DAYS,
) -> list[StageRate]:
    """Tỷ lệ chuyển bước cho từng bước không-cuối của một luồng. Bước lùi/mở lại không tính."""
    order = {s.name: i for i, s in enumerate(dl.stages_of(pipeline))}
    since = today - timedelta(days=window_days)
    adv: dict[str, set[str]] = {}
    lost: dict[str, set[str]] = {}
    for e in events:
        if e.pipeline != pipeline or e.on < since or e.on > today:
            continue
        if e.from_stage not in order or e.to_stage not in order:
            continue
        if order[e.to_stage] <= order[e.from_stage]:
            continue  # đi lùi
        bucket = lost if e.to_stage == dl.LOST else adv
        bucket.setdefault(e.from_stage, set()).add(e.deal)
    out: list[StageRate] = []
    for s in dl.stages_of(pipeline):
        if s.terminal:
            continue
        a, lo = len(adv.get(s.name, ())), len(lost.get(s.name, ()))
        out.append(StageRate(s.name, a, lo, int(open_by_stage.get(s.name, 0)), pct(a, a + lo)))
    return out


# ---------------------------------------------------------------- tỷ lệ thắng
@dataclass(frozen=True)
class WinRate:
    won: int
    lost: int
    rate: Decimal | None


def win_rate(
    closed: Iterable[tuple[str, date]], today: date, months: int = WIN_WINDOW_MONTHS
) -> WinRate:
    """Deal đóng trong `months` tháng gần nhất: Won / (Won + Lost)."""
    since = months_ago(today, months)
    won = lost = 0
    for status, on in closed:
        if on < since or on > today:
            continue
        if status == "Won":
            won += 1
        elif status == "Lost":
            lost += 1
    return WinRate(won, lost, pct(won, won + lost))


# ---------------------------------------------------------------- đứng yên
@dataclass(frozen=True)
class StalledDeal:
    name: str
    title: str
    stage: str
    sales_person: str
    amount: Decimal
    days: int


def stalled_deals(
    rows: Sequence[Mapping[str, object]], today: date, days: int = STALLED_DAYS
) -> list[StalledDeal]:
    """Deal đang mở không đổi bước quá `days` ngày, sắp theo số ngày giảm dần."""
    out: list[StalledDeal] = []
    for r in rows:
        if r.get("status") != "Open" or r.get("is_deleted"):
            continue
        since = r.get("stage_since")
        if not since:
            continue
        try:
            d0 = date.fromisoformat(str(since)[:10])
        except ValueError:
            continue
        idle = (today - d0).days
        if idle > days:
            out.append(
                StalledDeal(str(r["name"]), str(r.get("title") or ""), str(r.get("stage") or ""),
                            str(r.get("sales_person") or ""), Decimal(str(r.get("amount") or 0)), idle)
            )  # fmt: skip
    return sorted(out, key=lambda s: (-s.days, s.name))


# ---------------------------------------------------------------- bảng theo từng sale
@dataclass(frozen=True)
class SaleRow:
    sales_person: str
    target: Decimal | None
    signed: Decimal
    weighted: Decimal
    coverage: Decimal | None
    open_deals: int
    stalled: int


def sale_rows(
    deals: Sequence[Mapping[str, object]],
    targets_by_sale: Mapping[str, Decimal | None],
    today: date,
) -> list[SaleRow]:
    """Mỗi sale: mục tiêu quý, đã ký (Won trong quý), phễu trọng số (Open), độ phủ, số deal đứng yên."""
    y, q = quarter_of(today)
    start, end = quarter_range(y, q)
    people = {str(d.get("sales_person") or "") for d in deals} | set(targets_by_sale)
    stalled = {s.name for s in stalled_deals(deals, today)}
    rows: list[SaleRow] = []
    for p in sorted(x for x in people if x):
        mine = [
            d for d in deals if str(d.get("sales_person") or "") == p and not d.get("is_deleted")
        ]
        signed = Decimal(0)
        weighted = Decimal(0)
        opens = 0
        for d in mine:
            amt = Decimal(str(d.get("amount") or 0))
            if d.get("status") == "Won":
                try:
                    on = date.fromisoformat(str(d.get("stage_since") or "")[:10])
                except ValueError:
                    continue
                if start <= on <= end:
                    signed += amt
            elif d.get("status") == "Open":
                opens += 1
                weighted += amt * int(str(d.get("probability") or 0)) / 100
        tgt = targets_by_sale.get(p)
        weighted = quantize(weighted, 0)
        rows.append(
            SaleRow(p, tgt, quantize(signed, 0), weighted, coverage(weighted, tgt, signed), opens,
                    sum(1 for d in mine if str(d["name"]) in stalled))
        )  # fmt: skip
    return rows
