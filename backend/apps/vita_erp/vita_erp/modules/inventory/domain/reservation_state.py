"""Trạng thái giữ chỗ tồn (thuần): RESERVED -> CONSUMED | RELEASED, hai trạng thái sau là cuối.

- RESERVED: đang giữ, trừ khỏi tồn khả dụng.
- CONSUMED: hàng đã xuất qua Stock Ledger Entry, không tính giữ chỗ nữa (tồn thực đã giảm).
- RELEASED: huỷ giữ, trả 100% về tồn khả dụng.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from vita_erp.vita_core.errors import VitaError

RESERVED = "RESERVED"
CONSUMED = "CONSUMED"
RELEASED = "RELEASED"

RELEASE = "release"
CONSUME = "consume"


class BadTransitionError(VitaError):
    code = "ERR_BAD_TRANSITION"
    http_status = 409


TRANSITIONS: dict[tuple[str, str], str] = {
    (RESERVED, RELEASE): RELEASED,
    (RESERVED, CONSUME): CONSUMED,
}


def transition(status: str, action: str) -> str:
    try:
        return TRANSITIONS[(status, action)]
    except KeyError:
        raise BadTransitionError(f"cannot {action} from {status}") from None


def can_transition(status: str, action: str) -> bool:
    return (status, action) in TRANSITIONS


def available_after(on_hand: Decimal, reservations: Iterable[tuple[str, Decimal]]) -> Decimal:
    """Tồn khả dụng = tồn thực - tổng giữ chỗ còn RESERVED (CONSUMED/RELEASED không tính)."""
    held = sum((qty for status, qty in reservations if status == RESERVED), Decimal(0))
    return on_hand - held
