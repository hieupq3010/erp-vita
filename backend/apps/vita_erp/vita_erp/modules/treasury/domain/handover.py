"""Bàn giao tiền thủ kho cho chủ hàng (nguồn novamed KhoTien). Hàm thuần, Decimal.

Luồng: thủ kho lập phiếu (PENDING) -> bên nhận xác nhận kèm ảnh phiếu ký (CONFIRMED) hoặc
thủ kho huỷ khi còn chờ (CANCELLED). Người giao không được tự xác nhận phiếu của mình.
Thực chuyển = tổng bàn giao - phí ship thủ kho đã ứng (ứng không được vượt tổng).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError

from .errors import SelfApprovalError, VoucherStateError
from .shift import ZERO, HandoverItem, make_handover

PENDING = "PENDING"
CONFIRMED = "CONFIRMED"
CANCELLED = "CANCELLED"
PHOTO_RE = re.compile(
    r"^/(private/)?files/[A-Za-z0-9][A-Za-z0-9._/-]{0,150}\.(jpe?g|png|webp|pdf)$", re.I
)


def build(
    handover_id: str,
    owner: str,
    items: Sequence[HandoverItem],
    ship_advance: Decimal,
    keeper: str,
    receiver: str,
) -> tuple[Decimal, Decimal, Decimal]:
    """Kiểm phiếu mới; trả (tổng, phí ship ứng, thực chuyển)."""
    if not owner.strip():
        raise InvalidArgumentError("Cần chọn chủ hàng")
    if not receiver or receiver == keeper:
        raise InvalidArgumentError("Người nhận phải khác người giao")
    h = make_handover(handover_id, owner, items)
    if ship_advance < ZERO or ship_advance > h.total:
        raise InvalidArgumentError("Phí ship ứng phải từ 0 đến tổng bàn giao")
    return h.total, ship_advance, h.total - ship_advance


def confirm(status: str, keeper: str, receiver: str, actor: str, photo_ref: str) -> None:
    """Chỉ người nhận xác nhận phiếu đang chờ; bắt buộc ảnh phiếu ký hợp lệ."""
    if status != PENDING:
        raise VoucherStateError("Phiếu không ở trạng thái chờ xác nhận")
    if actor == keeper:
        raise SelfApprovalError("Người giao không tự xác nhận phiếu của mình")
    if actor != receiver:
        raise SelfApprovalError("Chỉ người nhận được xác nhận phiếu này")
    if not PHOTO_RE.match(photo_ref or ""):
        raise InvalidArgumentError("Cần ảnh phiếu ký hợp lệ (tệp trong /files hoặc /private/files)")


def cancel(status: str, keeper: str, actor: str) -> None:
    if status != PENDING:
        raise VoucherStateError("Chỉ huỷ được phiếu đang chờ")
    if actor != keeper:
        raise SelfApprovalError("Chỉ người lập phiếu được huỷ")
