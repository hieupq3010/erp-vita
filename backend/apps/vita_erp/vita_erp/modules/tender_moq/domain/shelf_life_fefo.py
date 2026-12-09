"""Rà soát lô đạt chuẩn Date + CO/CQ tại ngày giao (không dùng today) rồi giữ chỗ FEFO."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.fefo import Lot, reserve_fefo

DAYS_PER_MONTH = Decimal("30.4375")
VERIFIED = "VERIFIED"


@dataclass(frozen=True)
class Batch:
    batch_id: str
    expiry: date
    manufacturing: date
    available: Decimal
    co_status: str = "MISSING"
    cq_status: str = "MISSING"
    registration_number: str = ""


@dataclass(frozen=True)
class Requirement:
    delivery_date: date
    min_months: Decimal = Decimal(0)
    min_ratio: Decimal = Decimal(0)
    require_full_compliance: bool = True


@dataclass(frozen=True)
class Allocation:
    allocations: tuple[tuple[str, Decimal], ...]
    shortage: Decimal
    rejected: dict[str, tuple[str, ...]]


def compliance_ready(co: str, cq: str, registration_number: str) -> bool:
    return co == VERIFIED and cq == VERIFIED and bool(registration_number.strip())


def evaluate_batch(batch: Batch, req: Requirement) -> tuple[str, ...]:
    """Trả về danh sách lý do loại; rỗng = đạt chuẩn."""
    reasons: list[str] = []
    days = (batch.expiry - req.delivery_date).days
    if days <= 0:
        reasons.append("EXPIRED_AT_DELIVERY")
    if req.min_months > 0 and Decimal(days) / DAYS_PER_MONTH < req.min_months:
        reasons.append("EXPIRY_BELOW_MONTHS")
    if req.min_ratio > 0:
        total = (batch.expiry - batch.manufacturing).days
        ratio = Decimal(days) / Decimal(total) if total > 0 else Decimal(0)
        if ratio < req.min_ratio:
            reasons.append("EXPIRY_BELOW_RATIO")
    if req.require_full_compliance:
        if batch.co_status != VERIFIED:
            reasons.append("MISSING_CO")
        if batch.cq_status != VERIFIED:
            reasons.append("MISSING_CQ")
        if not batch.registration_number.strip():
            reasons.append("MISSING_REG_NO")
    return tuple(reasons)


def allocate(batches: list[Batch], req: Requirement, qty: Decimal) -> Allocation:
    rejected: dict[str, tuple[str, ...]] = {}
    lots: list[Lot] = []
    for b in batches:
        reasons = evaluate_batch(b, req)
        if reasons:
            rejected[b.batch_id] = reasons
        lots.append(Lot(b.batch_id, b.expiry, b.available, eligible=not reasons))
    res = reserve_fefo(lots, qty)
    return Allocation(res.allocations, res.shortage, rejected)


@dataclass(frozen=True)
class LotExplanation:
    """Vì sao một lô được/không được giữ cho yêu cầu giao hàng (Lot Inspector)."""

    batch_id: str
    days_at_delivery: int
    months_at_delivery: Decimal
    life_ratio: Decimal
    reasons: tuple[str, ...]
    eligible: bool
    allocated: Decimal


def explain_batch(
    batch: Batch, req: Requirement, allocated: Decimal = Decimal(0)
) -> LotExplanation:
    days = (batch.expiry - req.delivery_date).days
    total = (batch.expiry - batch.manufacturing).days
    ratio = Decimal(days) / Decimal(total) if total > 0 else Decimal(0)
    reasons = evaluate_batch(batch, req)
    return LotExplanation(
        batch.batch_id,
        days,
        (Decimal(days) / DAYS_PER_MONTH).quantize(Decimal("0.1")),
        ratio.quantize(Decimal("0.01")),
        reasons,
        not reasons,
        allocated,
    )
