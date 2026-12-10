"""Truyền nhận với cơ quan thuế (CQT): máy trạng thái + mô phỏng dry-run, không gọi mạng. Hàm thuần.

PENDING -> SENT -> ACCEPTED | REJECTED; REJECTED -> PENDING (gửi lại). ACCEPTED là cuối.
Dry-run chấp nhận mọi hóa đơn có MST người mua hợp lệ (hoặc không có MST); MST sai định dạng -> REJECTED
với mã lỗi, để người dùng sửa rồi điều chỉnh/gửi lại.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final

from vita_erp.vita_core.errors import InvalidArgumentError, VitaError

from .document import is_valid_tax_code

PENDING: Final = "PENDING"
SENT: Final = "SENT"
ACCEPTED: Final = "ACCEPTED"
REJECTED: Final = "REJECTED"
LABEL: Final = {
    PENDING: "Chờ gửi",
    SENT: "Đã gửi CQT",
    ACCEPTED: "CQT tiếp nhận",
    REJECTED: "CQT từ chối",
}
_NEXT: Final[dict[str, frozenset[str]]] = {
    PENDING: frozenset({SENT}),
    SENT: frozenset({ACCEPTED, REJECTED}),
    REJECTED: frozenset({PENDING}),
    ACCEPTED: frozenset(),
}
REJECT_MST: Final = "TCT-MST-INVALID"


class TaxTransitionError(VitaError):
    code = "ERR_EINVOICE_TAX_STATE"
    http_status = 409


@dataclass(frozen=True)
class TaxEvent:
    action: str  # issue | adjust | replace | cancel
    status: str
    ref: str = ""
    message: str = ""


def can_move(current: str | None, target: str) -> bool:
    if current is None:
        return target == PENDING
    return target in _NEXT.get(current, frozenset())


def check_sequence(statuses: list[str]) -> None:
    """Chuỗi trạng thái của một lần truyền phải hợp lệ từng bước (bắt đầu ở PENDING)."""
    cur: str | None = None
    for s in statuses:
        if not can_move(cur, s):
            raise TaxTransitionError(f"{cur} -> {s} is not allowed")
        cur = s


def tax_ref(invoice_id: str, action: str) -> str:
    """Mã tiếp nhận mô phỏng của CQT (tất định theo hóa đơn + thao tác)."""
    return "CQT" + hashlib.sha256(f"{invoice_id}|{action}".encode()).hexdigest()[:12].upper()


def dry_run_events(action: str, invoice_id: str, buyer_tax_code: str) -> tuple[TaxEvent, ...]:
    """Chuỗi sự kiện của một lần truyền dry-run: PENDING, SENT rồi ACCEPTED hoặc REJECTED."""
    if action not in ("issue", "adjust", "replace", "cancel"):
        raise InvalidArgumentError("unknown action")
    head = (TaxEvent(action, PENDING), TaxEvent(action, SENT))
    if not is_valid_tax_code(buyer_tax_code):
        tail = TaxEvent(action, REJECTED, "", f"{REJECT_MST}: MST người mua sai định dạng")
    else:
        tail = TaxEvent(action, ACCEPTED, tax_ref(invoice_id, action), "Đã tiếp nhận (dry-run)")
    events = (*head, tail)
    check_sequence([e.status for e in events])
    return events
