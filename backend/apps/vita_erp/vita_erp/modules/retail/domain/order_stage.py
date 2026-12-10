"""Giai đoạn đơn bán lẻ: máy trạng thái, hủy/lên lại, sửa qua duyệt, công nợ, tự hủy."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.invariants import assert_invariant

ZERO = Decimal(0)
NEW, CONFIRMED, PACKING, SHIPPING, DELIVERED, CANCELLED, RETURNED = (
    "NEW", "CONFIRMED", "PACKING", "SHIPPING", "DELIVERED", "CANCELLED", "RETURNED",
)  # fmt: skip
STAGES = (NEW, CONFIRMED, PACKING, SHIPPING, DELIVERED, CANCELLED, RETURNED)
OPEN_STAGES = (NEW, CONFIRMED, PACKING, SHIPPING)
COD, DEBT, PREPAID = "COD", "DEBT", "PREPAID"
PAYMENT_MODES = (COD, DEBT, PREPAID)
CANCEL_REASONS = (
    "CUSTOMER_CHANGED_MIND", "OUT_OF_STOCK", "WRONG_ORDER", "UNPAID_TIMEOUT", "DUPLICATE", "OTHER",
)  # fmt: skip

_NEXT: Mapping[str, tuple[str, ...]] = {
    NEW: (CONFIRMED, CANCELLED),
    CONFIRMED: (PACKING, CANCELLED),
    PACKING: (SHIPPING, CANCELLED),
    SHIPPING: (DELIVERED, CANCELLED),
    DELIVERED: (RETURNED,),
    CANCELLED: (),
    RETURNED: (),
}


class OrderStageError(VitaError):
    code = "ERR_ORDER_STAGE"
    http_status = 409


def transition(current: str, to: str) -> str:
    if to not in _NEXT.get(current, ()):
        raise OrderStageError(f"cannot move order from {current} to {to}")
    return to


def validate_cancel_reason(reason: str, note: str) -> tuple[str, str]:
    if reason not in CANCEL_REASONS:
        raise OrderStageError("unknown cancel reason")
    if reason == "OTHER" and len(note.strip()) < 3:
        raise OrderStageError("note required for OTHER")
    return reason, note.strip()[:500]


def edit_mode(stage: str) -> str:
    """DIRECT (mới tạo: sửa thẳng) | APPROVAL (đã xác nhận: cần duyệt) | LOCKED."""
    if stage == NEW:
        return "DIRECT"
    if stage in (CONFIRMED, PACKING):
        return "APPROVAL"
    return "LOCKED"


def auto_cancel_due(
    *, stage: str, payment_mode: str, paid: Decimal, created: datetime, now: datetime, timeout_hours: int,
) -> bool:  # fmt: skip
    """Đơn mới trả trước nhưng chưa thanh toán quá hạn thì tự hủy (COD/công nợ không tự hủy)."""
    if stage != NEW or payment_mode != PREPAID or paid > 0 or timeout_hours <= 0:
        return False
    return now - created >= timedelta(hours=timeout_hours)


def settle_delivery(total: Decimal, mode: str, collected: Decimal) -> tuple[Decimal, Decimal]:
    """(đã thu, công nợ). COD: thu <= total, phần thiếu thành công nợ. DEBT: ghi nợ cả đơn."""
    if mode not in PAYMENT_MODES:
        raise OrderStageError("unknown payment mode")
    if collected < 0 or collected > total:
        raise OrderStageError("collected must be within 0..total")
    paid = ZERO if mode == DEBT else (total if mode == PREPAID else collected)
    debt = total - paid
    assert_invariant(paid + debt == total and debt >= 0, "order.paid_plus_debt")
    return paid, debt


def apply_debt_payment(debt: Decimal, amount: Decimal) -> Decimal:
    if amount <= 0 or amount > debt:
        raise OrderStageError("payment must be within 0..debt")
    return debt - amount
