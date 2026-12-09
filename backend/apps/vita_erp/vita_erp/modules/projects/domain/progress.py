# ruff: noqa: E501
"""Tiến độ % tự tính (số nguyên 0..100, không float).

Mỗi mục (checklist hoặc việc con) có trọng số bằng nhau; trung bình lấy phần nguyên. Việc Completed = 100.
Tính chất: luôn ∈ [0,100]; đơn điệu không giảm theo số mục hoàn thành.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .workflow import Status


@dataclass(frozen=True)
class ItemProgress:
    status: Status
    manual_progress: int = 0
    checklist_done: int = 0
    checklist_total: int = 0
    children: tuple[ItemProgress, ...] = ()


def clamp_pct(v: int) -> int:
    return max(0, min(100, int(v)))


def checklist_progress(done: int, total: int) -> int:
    if total <= 0:
        return 0
    return clamp_pct(min(max(done, 0), total) * 100 // total)


def work_item_progress(item: ItemProgress) -> int:
    """Completed -> 100; Cancelled -> 0; có con/checklist -> TB đều; không thì tiến độ nhập tay (clamp)."""
    if item.status is Status.COMPLETED:
        return 100
    if item.status is Status.CANCELLED:
        return 0
    live = [c for c in item.children if c.status is not Status.CANCELLED]
    total_units = item.checklist_total + len(live)
    if total_units <= 0:
        return clamp_pct(item.manual_progress)
    done = min(max(item.checklist_done, 0), item.checklist_total)
    s = done * 100 + sum(work_item_progress(c) for c in live)
    return clamp_pct(s // total_units)


def project_progress(items: Sequence[ItemProgress]) -> int:
    """TB các việc gốc không bị hủy; rỗng -> 0."""
    live = [i for i in items if i.status is not Status.CANCELLED]
    if not live:
        return 0
    return clamp_pct(sum(work_item_progress(i) for i in live) // len(live))
