"""Gợi ý Min/Max theo thống kê nhu cầu (tồn an toàn z·sigma·√LT). Hàm thuần, Decimal; không import frappe."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal

DEFAULT_Z = Decimal("1.65")
MIN_WEEKS = 4
HISTORY_WEEKS = 12


@dataclass(frozen=True)
class MinMaxSuggestion:
    min_qty: Decimal
    max_qty: Decimal
    mean_weekly: Decimal
    sigma_weekly: Decimal
    safety_stock: Decimal
    weeks: int


def weekly_buckets(
    events: Iterable[tuple[date, Decimal]], today: date, weeks: int = HISTORY_WEEKS
) -> list[Decimal]:
    """Cộng nhu cầu theo tuần, tuần 0 = 7 ngày gần nhất tính đến `today`. Chỉ lấy ngày <= today."""
    if weeks <= 0:
        raise ValueError("weeks must be positive")
    out = [Decimal(0)] * weeks
    for d, qty in events:
        age = (today - d).days
        if 0 <= age < weeks * 7:
            out[age // 7] += qty
    return out


def _ceil(v: Decimal) -> Decimal:
    return v.to_integral_value(rounding=ROUND_CEILING)


def suggest_min_max(
    weekly: Sequence[Decimal],
    lead_days: int,
    z: Decimal = DEFAULT_Z,
    review_days: int = 30,
    moq: Decimal = Decimal(0),
) -> MinMaxSuggestion | None:
    """Min = mu·L + z·sigma·√L; Max = Min + mu·(chu kỳ rà soát) và luôn >= Min + MOQ. None nếu chưa đủ lịch sử.

    mu, sigma là trung bình/độ lệch mẫu theo tuần, L = lead time (tuần). Làm tròn lên số nguyên.
    """
    if lead_days < 0 or review_days < 0 or z < 0 or moq < 0:
        raise ValueError("lead/review/z/moq must be >= 0")
    n = len(weekly)
    if n < MIN_WEEKS or any(w < 0 for w in weekly):
        return None
    mean = sum(weekly, Decimal(0)) / n
    if mean <= 0:
        return None
    var = sum(((w - mean) ** 2 for w in weekly), Decimal(0)) / (n - 1)
    sigma = var.sqrt()
    lead_w = Decimal(lead_days) / 7
    safety = z * sigma * lead_w.sqrt()
    min_q = _ceil(mean * lead_w + safety)
    max_q = _ceil(min_q + mean * Decimal(review_days) / 7)
    max_q = max(max_q, min_q + _ceil(moq))
    return MinMaxSuggestion(min_q, max_q, mean, sigma, safety, n)
