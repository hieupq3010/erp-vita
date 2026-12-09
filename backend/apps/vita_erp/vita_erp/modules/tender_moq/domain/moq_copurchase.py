"""MOQ/MOV, ExpiryRiskIndex, phân bổ chi phí chung (Largest Remainder), điều kiện khoá rổ."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from vita_erp.vita_core.money import largest_remainder

SELF_ABSORB = "SELF_ABSORB_TO_MOQ"
POOL_OR_COPURCHASE = "INTERNAL_POOL_OR_COPURCHASE"
COPURCHASE_OR_EXCEPTION = "COPURCHASE_OR_APPROVAL_EXCEPTION"


def expiry_risk_index(m_consume: Decimal, m_safe_window: Decimal) -> Decimal:
    if m_safe_window <= 0:
        raise ValueError("safe window must be positive")
    return m_consume / m_safe_window


def classify_risk(index: Decimal) -> str:
    if index <= Decimal("0.6"):
        return SELF_ABSORB
    if index <= Decimal(1):
        return POOL_OR_COPURCHASE
    return COPURCHASE_OR_EXCEPTION


@dataclass(frozen=True)
class CostLine:
    fob_value: Decimal
    weight_kg: Decimal
    volume_cbm: Decimal


def allocate_shared_cost(
    amount: Decimal, lines: Sequence[CostLine], method: str, places: int = 2
) -> list[Decimal]:
    pick: dict[str, Callable[[CostLine], Decimal]] = {
        "FOB_VALUE": lambda x: x.fob_value,
        "WEIGHT": lambda x: x.weight_kg,
        "CBM": lambda x: x.volume_cbm,
    }
    if method not in pick:
        raise ValueError(f"unknown allocation method {method}")
    return largest_remainder(amount, [pick[method](x) for x in lines], places)


def moq_met(
    total_qty: Decimal, moq_qty: Decimal, total_amount: Decimal, mov_amount: Decimal
) -> bool:
    return total_qty >= moq_qty and total_amount >= mov_amount


@dataclass(frozen=True)
class PoolLine:
    participant_type: str  # INTERNAL_DEMAND | INTERNAL_PROACTIVE | EXTERNAL_PARTNER
    commitment_status: str  # PROPOSED | CONFIRMED | DEPOSITED | WITHDRAWN


def can_lock_pool(
    pool_type: str,
    importer_entity_name: str,
    lines: Sequence[PoolLine],
    moq_ok: bool,
    exception_approved: bool,
) -> tuple[bool, tuple[str, ...]]:
    reasons: list[str] = []
    if pool_type == "CO_PURCHASE":
        if not importer_entity_name.strip():
            reasons.append("MISSING_IMPORTER_ENTITY")
        if any(
            ln.participant_type == "EXTERNAL_PARTNER"
            and ln.commitment_status not in ("CONFIRMED", "DEPOSITED")
            for ln in lines
        ):
            reasons.append("PARTNER_NOT_CONFIRMED")
    if not moq_ok and not exception_approved:
        reasons.append("MOQ_NOT_MET")
    return (not reasons, tuple(reasons))
