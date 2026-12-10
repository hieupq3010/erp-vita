"""Lưới phân bổ đơn gọi hàng: tồn vật lý vs tồn đạt chuẩn, nhánh Xanh/Vàng/Đỏ, trạng thái phân bổ.

Hàm thuần, Decimal; không import frappe.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

GREEN = "GREEN"
YELLOW = "YELLOW"
RED = "RED"
NONE = "NONE"  # chưa tính được đèn lead time

RECEIVED = "RECEIVED"
FULLY_ALLOCATED = "FULLY_ALLOCATED"
PARTIALLY_ALLOCATED = "PARTIALLY_ALLOCATED"
SHORTAGE = "SHORTAGE"

_RANK = {GREEN: 0, YELLOW: 1, RED: 2}


def classify_branch(need: Decimal, allocated: Decimal, lead_level: str) -> str:
    """Nhánh của một dòng đơn gọi.

    - Xanh: giữ đủ 100% từ lô đạt chuẩn (0 Material Request).
    - Vàng: còn thiếu nhưng đặt hàng bổ sung vẫn kịp (đèn lead time Xanh/Vàng), hoặc chưa có đèn mà đã giữ được một phần.
    - Đỏ: còn thiếu và lead time không kịp (đèn Đỏ), hoặc chưa có đèn mà không giữ được gì.
    """
    if need < 0 or allocated < 0:
        raise ValueError("need/allocated must be >= 0")
    if need - allocated <= 0:
        return GREEN
    if lead_level == RED:
        return RED
    if lead_level in (GREEN, YELLOW):
        return YELLOW
    return YELLOW if allocated > 0 else RED


def worst(levels: Iterable[str]) -> str:
    """Mức nặng nhất trong các nhánh (không có dòng nào -> Xanh)."""
    top = GREEN
    for lv in levels:
        if _RANK.get(lv, 0) > _RANK[top]:
            top = lv
    return top


def allocation_status(needs: Sequence[Decimal], allocated: Sequence[Decimal]) -> str:
    """RECEIVED (chưa có dòng) | FULLY_ALLOCATED | PARTIALLY_ALLOCATED | SHORTAGE (không giữ được gì)."""
    if len(needs) != len(allocated):
        raise ValueError("needs and allocated must have the same length")
    total_need = sum(needs, Decimal(0))
    if not needs or total_need <= 0:
        return RECEIVED
    total_alloc = sum(allocated, Decimal(0))
    if total_alloc >= total_need:
        return FULLY_ALLOCATED
    return PARTIALLY_ALLOCATED if total_alloc > 0 else SHORTAGE


@dataclass(frozen=True)
class GridRow:
    physical: Decimal
    eligible: Decimal
    need: Decimal
    allocatable: Decimal
    shortage: Decimal
    excluded: Decimal  # tồn vật lý không đạt chuẩn Date/CO/CQ
    branch: str


def grid_row(physical: Decimal, eligible: Decimal, need: Decimal, lead_level: str) -> GridRow:
    """Một dòng lưới: so tồn vật lý với tồn đạt chuẩn và nhu cầu.

    `eligible` là phần còn giữ được (đã trừ giữ chỗ khác) nên có thể < `physical`; `allocatable` không
    vượt nhu cầu lẫn tồn đạt chuẩn (bất biến: allocatable + shortage == need).
    """
    if physical < 0 or eligible < 0 or need < 0:
        raise ValueError("quantities must be >= 0")
    allocatable = min(need, eligible)
    shortage = need - allocatable
    return GridRow(
        physical=physical,
        eligible=eligible,
        need=need,
        allocatable=allocatable,
        shortage=shortage,
        excluded=max(Decimal(0), physical - eligible),
        branch=classify_branch(need, allocatable, lead_level),
    )
