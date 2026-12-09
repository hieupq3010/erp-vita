# ruff: noqa: E501
"""Phiếu chi: Nháp -> (dưới ngưỡng) Đã chi | (từ ngưỡng) Chờ duyệt -> Đã chi. Người lập không tự duyệt."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError

from .errors import SelfApprovalError, VoucherStateError

DRAFT = "DRAFT"
PENDING = "PENDING_APPROVAL"
PAID = "PAID"
REJECTED = "REJECTED"
CANCELLED = "CANCELLED"
DEFAULT_THRESHOLD = Decimal(5_000_000)
APPROVER_ROLES = frozenset({"Ops Manager", "Approver", "System Manager"})


@dataclass(frozen=True)
class PaymentVoucher:
    id: str
    amount: Decimal
    creator: str
    status: str = DRAFT
    approver: str | None = None
    ship_reimbursed: bool = False


def submit(v: PaymentVoucher, threshold: Decimal = DEFAULT_THRESHOLD) -> PaymentVoucher:
    if v.status != DRAFT:
        raise VoucherStateError("only DRAFT can be submitted")
    if v.amount <= 0:
        raise InvalidArgumentError("amount must be > 0")
    if v.ship_reimbursed:
        raise VoucherStateError("ship fee already reimbursed")
    return replace(v, status=PAID if v.amount < threshold else PENDING)


def approve(v: PaymentVoucher, approver: str, roles: frozenset[str]) -> PaymentVoucher:
    """Kiểm vai trò trước, rồi tự-duyệt, rồi trạng thái."""
    if not (roles & APPROVER_ROLES):
        raise VoucherStateError("role not allowed to approve")
    if approver == v.creator:
        raise SelfApprovalError("creator cannot approve own voucher")
    if v.status != PENDING:
        raise VoucherStateError("voucher is not pending approval")
    return replace(v, status=PAID, approver=approver)


def reject(v: PaymentVoucher, approver: str, roles: frozenset[str]) -> PaymentVoucher:
    if not (roles & APPROVER_ROLES) or approver == v.creator or v.status != PENDING:
        raise VoucherStateError("cannot reject")
    return replace(v, status=REJECTED, approver=approver)


def cancel(v: PaymentVoucher) -> PaymentVoucher:
    if v.status not in (DRAFT, PENDING):
        raise VoucherStateError("only DRAFT/PENDING can be cancelled")
    return replace(v, status=CANCELLED)
