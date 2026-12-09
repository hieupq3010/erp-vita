"""Hạn mức & biên độ thầu (hard block)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from vita_erp.vita_core.errors import VitaError


class TenderQuotaExceededError(VitaError):
    code = "ERR_TENDER_QUOTA_EXCEEDED"
    http_status = 409


@dataclass(frozen=True)
class QuotaResult:
    effective_won_qty: Decimal
    max_allowed_qty: Decimal
    total_after: Decimal
    uses_tolerance: bool


def check_call_off(
    won_qty: Decimal,
    amended_delta: Decimal,
    tolerance_percent: Decimal,
    already_called: Decimal,
    new_qty: Decimal,
) -> QuotaResult:
    if new_qty <= 0 or already_called < 0 or tolerance_percent < 0:
        raise ValueError("invalid quota inputs")
    effective = won_qty + amended_delta
    max_allowed = effective * (1 + tolerance_percent / Decimal(100))
    total = already_called + new_qty
    if total > max_allowed:
        raise TenderQuotaExceededError(f"call-off {total} exceeds max allowed {max_allowed}")
    return QuotaResult(effective, max_allowed, total, total > effective)


def release_quota(already_called: Decimal, qty: Decimal) -> Decimal:
    """Hoàn hạn mức khi huỷ đơn gọi hàng (không âm)."""
    if qty < 0:
        raise ValueError("qty must be >= 0")
    return max(Decimal(0), already_called - qty)
