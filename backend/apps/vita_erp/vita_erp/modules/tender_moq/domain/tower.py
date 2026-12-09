"""Control Tower, rổ gom MOQ, sổ mua chung: cảnh báo, tiến độ MOQ/MOV, cộng sổ Landed Cost.

Hàm thuần, Decimal; không import frappe.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal(0)
USAGE_WARN = Decimal(80)
USAGE_CRIT = Decimal(95)
POOL_NEAR = Decimal(80)
COUNTED = frozenset({"CONFIRMED", "DEPOSITED"})
PROACTIVE = "INTERNAL_PROACTIVE"
EXTERNAL = "EXTERNAL_PARTNER"


def usage_tone(usage_pct: Decimal) -> str:
    """success < 80% <= warning < 95% <= danger."""
    if usage_pct >= USAGE_CRIT:
        return "danger"
    if usage_pct >= USAGE_WARN:
        return "warning"
    return "success"


def progress_pct(value: Decimal, target: Decimal) -> Decimal:
    if target <= 0:
        return Decimal(100) if value > 0 else ZERO
    return min(Decimal(100), (value / target * 100).quantize(Decimal("0.1")))


@dataclass(frozen=True)
class PoolLineVal:
    participant: str
    participant_type: str
    commitment_status: str
    qty: Decimal
    fob_value: Decimal
    weight_kg: Decimal
    volume_cbm: Decimal


def pool_totals(lines: Sequence[PoolLineVal], *, only_committed: bool) -> dict[str, Decimal]:
    """Tổng SL + giá trị. `only_committed`: đối tác ngoài chỉ tính khi đã xác nhận/đặt cọc.

    Dòng WITHDRAWN luôn bị loại.
    """
    qty = value = ZERO
    for ln in lines:
        if ln.commitment_status == "WITHDRAWN":
            continue
        if (
            only_committed
            and ln.participant_type == EXTERNAL
            and ln.commitment_status not in COUNTED
        ):
            continue
        qty += ln.qty
        value += ln.fob_value
    return {"qty": qty, "value": value}


def proactive_qty(lines: Iterable[PoolLineVal]) -> Decimal:
    """Phần chủ động nội bộ đang mở: vào tồn dự báo ròng để không đặt trùng."""
    return sum(
        (
            ln.qty
            for ln in lines
            if ln.participant_type == PROACTIVE and ln.commitment_status != "WITHDRAWN"
        ),
        ZERO,
    )


def ledger_totals(
    entries: Iterable[Mapping[str, str]], participants: Sequence[str]
) -> dict[str, Decimal]:
    """Cộng dồn phân bổ của mọi bút toán theo bên; tổng các bên == tổng các bút toán."""
    acc = dict.fromkeys(participants, ZERO)
    for e in entries:
        for who, amt in e.items():
            acc[who] = acc.get(who, ZERO) + Decimal(amt)
    return acc
