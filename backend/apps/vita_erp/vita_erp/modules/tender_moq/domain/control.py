"""Control Tower & hợp đồng thầu: giá trị HĐ chạy, hạn dùng sắp dưới chuẩn thầu, hàng đợi hành động.

Hàm thuần, Decimal; không import frappe.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from .shelf_life_fefo import DAYS_PER_MONTH

ZERO = Decimal(0)
LOT_WATCH_DAYS = 60
NEVER_DAYS = 36500

LOT_BELOW_NOW = "BELOW_NOW"
LOT_SOON = "SOON"
LOT_OK = "OK"

SEV_CRITICAL = "critical"
SEV_HIGH = "high"
SEV_MEDIUM = "medium"
_SEV_RANK = {SEV_CRITICAL: 0, SEV_HIGH: 1, SEV_MEDIUM: 2}


@dataclass(frozen=True)
class ContractValue:
    value: Decimal  # giá trị hợp đồng
    effective_qty: Decimal  # SL hiệu lực (trúng thầu + phụ lục)
    called_qty: Decimal


def called_value(c: ContractValue) -> Decimal:
    """Giá trị đã gọi, quy theo tỷ lệ SL (tối đa bằng giá trị HĐ: vùng dung sai không làm vượt)."""
    if c.effective_qty <= 0 or c.value <= 0:
        return ZERO
    ratio = min(Decimal(1), c.called_qty / c.effective_qty)
    return c.value * ratio


def running_value(contracts: Iterable[ContractValue]) -> tuple[Decimal, Decimal, Decimal]:
    """(tổng giá trị HĐ đang chạy, giá trị đã gọi, % đã gọi 1 chữ số thập phân)."""
    total = called = ZERO
    for c in contracts:
        total += c.value
        called += called_value(c)
    pct = (called / total * 100).quantize(Decimal("0.1")) if total > 0 else ZERO
    return total, called, pct


def _ceil_int(v: Decimal) -> int:
    return int(v.to_integral_value(rounding=ROUND_CEILING))


def last_compliant_delivery(
    expiry: date,
    manufacturing: date,
    min_months: Decimal,
    min_ratio: Decimal,
) -> date:
    """Ngày giao muộn nhất mà lô còn đạt chuẩn Date của thầu (khớp `evaluate_batch`).

    Điều kiện đạt: ngày còn lại > 0, còn lại/30,4375 >= số tháng tối thiểu và còn lại/vòng đời >= tỷ lệ tối thiểu.
    """
    if min_months < 0 or min_ratio < 0:
        raise ValueError("requirements must be >= 0")
    need = 1
    if min_months > 0:
        need = max(need, _ceil_int(min_months * DAYS_PER_MONTH))
    if min_ratio > 0:
        total_life = (expiry - manufacturing).days
        # vòng đời không hợp lệ (<= 0): `evaluate_batch` coi tỷ lệ = 0 nên lô không bao giờ đạt
        need = max(
            need, _ceil_int(min_ratio * Decimal(total_life)) if total_life > 0 else NEVER_DAYS
        )
    return expiry - timedelta(days=need)


def lot_watch(
    expiry: date,
    manufacturing: date,
    min_months: Decimal,
    min_ratio: Decimal,
    today: date,
    horizon_days: int = LOT_WATCH_DAYS,
) -> tuple[str, int]:
    """(trạng thái, số ngày còn đạt chuẩn). BELOW_NOW: đã dưới chuẩn nếu giao hôm nay;
    SOON: sẽ rơi dưới chuẩn trong `horizon_days` ngày tới; OK: còn xa."""
    last = last_compliant_delivery(expiry, manufacturing, min_months, min_ratio)
    days = (last - today).days
    if days < 0:
        return LOT_BELOW_NOW, days
    if days <= horizon_days:
        return LOT_SOON, days
    return LOT_OK, days


def strictest(reqs: Iterable[tuple[Decimal, Decimal]]) -> tuple[Decimal, Decimal]:
    """Yêu cầu chặt nhất (tháng, tỷ lệ) trong các hợp đồng cùng mặt hàng."""
    months = ratio = ZERO
    for m, r in reqs:
        months = max(months, m)
        ratio = max(ratio, r)
    return months, ratio


@dataclass(frozen=True)
class QueueItem:
    key: str
    severity: str
    due_in_days: int


def queue_order(items: Sequence[QueueItem]) -> list[QueueItem]:
    """Xếp hàng đợi: mức nghiêm trọng trước, rồi hạn gần nhất, rồi khoá (ổn định)."""
    return sorted(items, key=lambda i: (_SEV_RANK.get(i.severity, 9), i.due_in_days, i.key))


def deadline_severity(remaining_hours: int | None) -> str | None:
    """Mức khẩn của rổ theo giờ còn lại: quá hạn hoặc <= 24h nghiêm trọng, <= 72h cao."""
    if remaining_hours is None or remaining_hours > 72:
        return None
    return SEV_CRITICAL if remaining_hours <= 24 else SEV_HIGH
