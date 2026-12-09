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


def apply_annex(
    won_qty: Decimal,
    amended_delta: Decimal,
    tolerance_percent: Decimal,
    already_called: Decimal,
    annex_delta: Decimal,
) -> Decimal:
    """Phụ lục hợp đồng: trả `amended_delta` mới; không thu hẹp xuống dưới số đã gọi."""
    if annex_delta == 0:
        raise ValueError("annex delta must not be zero")
    new_amended = amended_delta + annex_delta
    effective = won_qty + new_amended
    if effective <= 0:
        raise ValueError("effective quantity must stay positive")
    max_allowed = effective * (1 + tolerance_percent / Decimal(100))
    if already_called > max_allowed:
        raise TenderQuotaExceededError(
            f"annex would cut max allowed to {max_allowed}, below already called {already_called}"
        )
    return new_amended


def quota_breakdown(
    won_qty: Decimal, amended_delta: Decimal, tolerance_percent: Decimal, called: Decimal
) -> dict[str, Decimal]:
    """Số hiển thị ở tab Hạn mức: hiệu lực, tối đa (có dung sai), còn lại, % đã dùng."""
    effective = won_qty + amended_delta
    max_allowed = effective * (1 + tolerance_percent / Decimal(100))
    usage = (called / effective * 100) if effective > 0 else Decimal(0)
    return {
        "effective": effective,
        "max_allowed": max_allowed,
        "remaining_base": max(Decimal(0), effective - called),
        "remaining_max": max(Decimal(0), max_allowed - called),
        "usage_pct": usage.quantize(Decimal("0.1")),
        "tolerance_used": max(Decimal(0), called - effective),
    }
