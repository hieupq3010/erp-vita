# ruff: noqa: E501
"""Phiếu thu: đối chiếu từng khoản vào chứng từ, giữ phần dư, sửa/bỏ đối chiếu. Hàm thuần, Decimal.

Trạng thái và dung sai 1đ lấy từ `allocation.py`; ở đây thêm quy tắc theo từng chứng từ đích và phần dư.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

from .allocation import RESIDUAL_STATES, TOLERANCE, AllocationState, allocation_state
from .errors import AllocationError

ZERO = Decimal(0)


def check_ref_capacity(ref_total: Decimal, already_on_ref: Decimal, new_amount: Decimal) -> None:
    """Tổng đối chiếu vào một chứng từ không vượt giá trị chứng từ (dung sai 1đ)."""
    if new_amount <= ZERO:
        raise AllocationError("allocation must be > 0")
    if already_on_ref + new_amount > ref_total + TOLERANCE:
        raise AllocationError("allocation exceeds document total")


def hold_remainder(
    amount: Decimal, active: Sequence[Decimal], residual: str | None, new_residual: str
) -> AllocationState:
    """Đánh dấu phần dư (cọc / treo / hoàn / thu nhập khác). Chỉ khi còn dư > dung sai và chưa xử lý."""
    if new_residual not in RESIDUAL_STATES:
        raise InvalidArgumentError("bad residual status")
    if residual in RESIDUAL_STATES:
        raise AllocationError("remainder already handled")
    cur = allocation_state(amount, active)
    if cur.remaining <= TOLERANCE:
        raise AllocationError("no remainder to hold")
    out = allocation_state(amount, active, new_residual)
    assert_invariant(out.remaining == ZERO, "receipt.hold_remainder_clears")
    return out


def release_remainder(
    amount: Decimal, active: Sequence[Decimal], residual: str | None
) -> AllocationState:
    """Bỏ đánh dấu phần dư để đối chiếu tiếp."""
    if residual not in RESIDUAL_STATES:
        raise AllocationError("remainder not held")
    return allocation_state(amount, active)


def reallocate(
    amount: Decimal, active: Sequence[Decimal], old: Decimal, new: Decimal
) -> AllocationState:
    """Sửa số tiền một đối chiếu từ `old` sang `new` (> 0); tổng mới không vượt phiếu thu (dung sai 1đ)."""
    if old not in active:
        raise AllocationError("allocation not active")
    if new <= ZERO:
        raise AllocationError("allocation must be > 0")
    rest = list(active)
    rest.remove(old)
    if sum(rest, ZERO) + new > amount + TOLERANCE:
        raise AllocationError("allocation exceeds receipt remaining")
    return allocation_state(amount, [*rest, new])
