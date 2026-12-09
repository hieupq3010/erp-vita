"""Đối chiếu phiếu thu: allocated/remaining/status, dung sai 1đ (theo manifest)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from vita_erp.vita_core.invariants import assert_invariant

from .errors import AllocationError

ZERO = Decimal(0)
TOLERANCE = Decimal(1)

UNRECONCILED = "UNRECONCILED"
PARTIAL = "PARTIAL"
RECONCILED = "RECONCILED"
RESIDUAL_STATES = frozenset({"DEPOSIT", "SUSPENSE", "REFUNDED", "OTHER_INCOME"})


@dataclass(frozen=True)
class AllocationState:
    allocated: Decimal
    remaining: Decimal
    status: str


def allocation_state(
    amount: Decimal, allocations: Sequence[Decimal], residual_status: str | None = None
) -> AllocationState:
    if amount <= ZERO or any(a < ZERO for a in allocations):
        raise AllocationError("amount must be > 0 and allocations >= 0")
    allocated = sum(allocations, ZERO)
    used = allocated
    if residual_status in RESIDUAL_STATES:
        used = max(used, amount)  # phần dư đã xử lý: coi như dùng hết
    remaining = max(amount - used, ZERO)
    if allocated >= amount - TOLERANCE:
        status = RECONCILED
    elif allocated > ZERO:
        status = PARTIAL
    else:
        status = UNRECONCILED
    assert_invariant(remaining >= ZERO and allocated >= ZERO, "allocation.non_negative")
    assert_invariant(
        allocated + remaining <= amount + TOLERANCE or allocated > amount, "allocation.bound"
    )
    return AllocationState(allocated, remaining, status)


def allocate(
    amount: Decimal, existing: Sequence[Decimal], new: Sequence[Decimal]
) -> AllocationState:
    """Thêm đối chiếu: tổng mới <= amount - allocated + 1 (dung sai); vượt -> lỗi."""
    if any(n <= ZERO for n in new):
        raise AllocationError("allocation must be > 0")
    allocated = sum(existing, ZERO)
    if sum(new, ZERO) > amount - allocated + TOLERANCE:
        raise AllocationError("allocation exceeds receipt remaining")
    state = allocation_state(amount, [*existing, *new])
    assert_invariant(state.allocated <= amount + TOLERANCE, "allocation.within_tolerance")
    return state
