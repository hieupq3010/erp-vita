"""SLA deal: chọn deal đang mở quá hạn bước đủ lâu để tự đóng (Thua). Hàm thuần, không I/O."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from . import deal as dl

OPEN = "Open"
DEFAULT_GRACE_DAYS = 30
AUTO_LOST_REASON = "Tự đóng do quá hạn SLA bước {days} ngày"


@dataclass(frozen=True)
class SlaDeal:
    name: str
    pipeline: str
    stage: str
    stage_since: date
    status: str


@dataclass(frozen=True)
class OverdueDeal:
    name: str
    stage: str
    days_over: int
    reason: str


def clean_grace(value: object) -> int:
    """Số ngày ân hạn sau khi quá SLA; giá trị hỏng hoặc không dương rơi về mặc định."""
    try:
        n = int(str(value))
    except (TypeError, ValueError):
        return DEFAULT_GRACE_DAYS
    return n if n > 0 else DEFAULT_GRACE_DAYS


def overdue_deals(deals: Sequence[SlaDeal], today: date, grace_days: int) -> list[OverdueDeal]:
    """Deal đang mở có số ngày quá SLA bước >= ân hạn. Bước không có SLA (Thắng/Thua) bị bỏ qua."""
    out: list[OverdueDeal] = []
    for d in deals:
        if d.status != OPEN:
            continue
        try:
            stage = dl.get_stage(d.pipeline, d.stage)
        except dl.DealTransitionError:
            continue
        sla = dl.stage_sla(stage, d.stage_since, today)
        if sla.overdue and sla.days_over >= grace_days:
            out.append(
                OverdueDeal(
                    d.name, d.stage, sla.days_over, AUTO_LOST_REASON.format(days=sla.days_over)
                )
            )
    return out
