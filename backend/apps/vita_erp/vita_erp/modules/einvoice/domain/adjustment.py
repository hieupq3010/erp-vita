"""Điều chỉnh hóa đơn: phân loại tăng/giảm/thông tin và kiểm tra tính nhất quán. Hàm thuần.

Một lần điều chỉnh so với nội dung HIỆN HÀNH của hóa đơn (bản gốc cộng các lần điều chỉnh trước):
- INCREASE: tổng thanh toán tăng (tăng số lượng/đơn giá/thêm dòng);
- DECREASE: tổng thanh toán giảm nhưng không âm;
- INFO: tổng thanh toán không đổi (sửa thông tin người mua hoặc đổi cách chia dòng).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from vita_erp.vita_core.errors import InvalidArgumentError

from .document import Document, info_changed

INCREASE: Final = "INCREASE"
DECREASE: Final = "DECREASE"
INFO: Final = "INFO"
KINDS: Final = (INCREASE, DECREASE, INFO)
LABEL: Final = {
    INCREASE: "Điều chỉnh tăng",
    DECREASE: "Điều chỉnh giảm",
    INFO: "Điều chỉnh thông tin",
}


@dataclass(frozen=True)
class AdjustmentRecord:
    kind: str
    reason: str
    before_total: str
    after_total: str
    delta: str


def _same_lines(a: Document, b: Document) -> bool:
    return a.lines == b.lines


def classify(old: Document, new: Document) -> str:
    """Loại điều chỉnh suy ra từ nội dung; nội dung y hệt -> lỗi (không có gì để điều chỉnh)."""
    delta = new.payload.grand_total - old.payload.grand_total
    if delta > 0:
        return INCREASE
    if delta < 0:
        return DECREASE
    if _same_lines(old, new) and not info_changed(old.customer, new.customer):
        raise InvalidArgumentError("nothing to adjust: content is identical")
    return INFO


def validate(kind: str, old: Document, new: Document, reason: str) -> AdjustmentRecord:
    """Khẳng định loại người dùng chọn khớp với thay đổi thật; trả bản ghi lịch sử."""
    if kind not in KINDS:
        raise InvalidArgumentError("adjustment kind must be INCREASE, DECREASE or INFO")
    if not reason.strip():
        raise InvalidArgumentError("adjustment reason required")
    actual = classify(old, new)
    if actual != kind:
        raise InvalidArgumentError(f"declared {kind} but the change is {actual}")
    delta = new.payload.grand_total - old.payload.grand_total
    return AdjustmentRecord(
        kind, reason.strip(), str(old.payload.grand_total), str(new.payload.grand_total), str(delta)
    )
