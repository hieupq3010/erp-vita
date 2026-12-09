"""Quỹ tiền kho theo ca (THIẾT KẾ MỚI: nguồn novamed KhoTien chỉ có bàn giao tiền mặt, không có ca).

Luồng: mở ca (tồn đầu ca) -> ghi thu COD / bàn giao / chi ship từ quỹ -> chốt ca (đếm thực tế)
-> chênh lệch trong dung sai: đóng luôn; ngoài dung sai: chờ duyệt chênh lệch (người duyệt khác
thủ kho, bắt buộc lý do) -> đóng. Phí ship thủ kho ứng túi riêng là khoản phải hoàn, không đụng quỹ.

Bất biến: expected_cash == opening_cash + total_in - total_out.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

from .errors import InsufficientFundsError, SelfApprovalError, VoucherStateError

ZERO = Decimal(0)
OPEN = "OPEN"
PENDING_VARIANCE = "PENDING_VARIANCE"
CLOSED = "CLOSED"
DEFAULT_TOLERANCE = Decimal(1000)  # dung sai chênh lệch khi chốt ca (VND), cấu hình được


@dataclass(frozen=True)
class Movement:
    id: str
    kind: str  # COLLECT | HANDOVER | SHIP_FROM_TILL
    amount: Decimal


@dataclass(frozen=True)
class Shift:
    id: str
    warehouse: str
    keeper: str
    opening_cash: Decimal
    movements: tuple[Movement, ...] = ()
    keeper_ship_advance: Decimal = ZERO  # phí ship thủ kho ứng, chờ hoàn
    status: str = OPEN
    counted_cash: Decimal | None = None
    variance: Decimal | None = None
    variance_approver: str | None = None
    variance_reason: str = ""


_IN = frozenset({"COLLECT"})
_OUT = frozenset({"HANDOVER", "SHIP_FROM_TILL"})


def totals(s: Shift) -> tuple[Decimal, Decimal]:
    tin = sum((m.amount for m in s.movements if m.kind in _IN), ZERO)
    tout = sum((m.amount for m in s.movements if m.kind in _OUT), ZERO)
    return tin, tout


def expected_cash(s: Shift) -> Decimal:
    tin, tout = totals(s)
    value = s.opening_cash + tin - tout
    assert_invariant(value == s.opening_cash + tin - tout, "shift.expected")
    assert_invariant(value >= ZERO, "shift.expected_non_negative")
    return value


def open_shift(shift_id: str, warehouse: str, keeper: str, opening_cash: Decimal) -> Shift:
    if opening_cash < ZERO:
        raise InvalidArgumentError("opening cash must be >= 0")
    return Shift(shift_id, warehouse, keeper, opening_cash)


def record(s: Shift, m: Movement) -> Shift:
    if s.status != OPEN:
        raise VoucherStateError("shift is not open")
    if m.kind not in _IN | _OUT or m.amount <= ZERO:
        raise InvalidArgumentError("bad movement")
    if any(x.id == m.id for x in s.movements):
        return s  # idempotent
    new = replace(s, movements=(*s.movements, m))
    tin, tout = totals(new)
    if new.opening_cash + tin - tout < ZERO:
        raise InsufficientFundsError("shift cash would be negative")
    expected_cash(new)
    return new


def add_ship_advance(s: Shift, amount: Decimal) -> Shift:
    if s.status != OPEN or amount <= ZERO:
        raise InvalidArgumentError("bad ship advance")
    return replace(s, keeper_ship_advance=s.keeper_ship_advance + amount)


def close(s: Shift, counted: Decimal, tolerance: Decimal = DEFAULT_TOLERANCE) -> Shift:
    if s.status != OPEN:
        raise VoucherStateError("shift is not open")
    if counted < ZERO:
        raise InvalidArgumentError("counted cash must be >= 0")
    variance = counted - expected_cash(s)
    status = CLOSED if abs(variance) <= tolerance else PENDING_VARIANCE
    return replace(s, status=status, counted_cash=counted, variance=variance)


def approve_variance(s: Shift, approver: str, reason: str) -> Shift:
    if s.status != PENDING_VARIANCE:
        raise VoucherStateError("no variance awaiting approval")
    if approver == s.keeper:
        raise SelfApprovalError("keeper cannot approve own variance")
    if not reason.strip():
        raise InvalidArgumentError("reason is required")
    return replace(s, status=CLOSED, variance_approver=approver, variance_reason=reason.strip())


@dataclass(frozen=True)
class HandoverItem:
    job: str
    amount: Decimal


@dataclass(frozen=True)
class Handover:
    id: str
    owner: str
    items: tuple[HandoverItem, ...]
    total: Decimal
    confirmed: bool = False


def make_handover(handover_id: str, owner: str, items: Sequence[HandoverItem]) -> Handover:
    if not items or any(i.amount <= ZERO for i in items):
        raise InvalidArgumentError("handover needs positive items")
    jobs = [i.job for i in items]
    if len(set(jobs)) != len(jobs):
        raise InvalidArgumentError("duplicate job in handover")
    total = sum((i.amount for i in items), ZERO)
    assert_invariant(total == sum((i.amount for i in items), ZERO), "handover.total")
    return Handover(handover_id, owner, tuple(items), total)


def confirm_handover(h: Handover, has_photo: bool) -> Handover:
    if h.confirmed:
        return h
    if not has_photo:
        raise InvalidArgumentError("signed handover photo required")
    return replace(h, confirmed=True)
