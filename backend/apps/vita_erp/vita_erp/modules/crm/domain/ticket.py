"""Phiếu kỹ thuật dịch vụ (NVM Service Ticket): máy trạng thái và kiểm tra dữ liệu (thuần)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from vita_erp.vita_core.errors import InvalidArgumentError, VitaError

TYPES: tuple[str, ...] = ("INSTALL", "REPAIR", "MAINTENANCE", "TRAINING", "OTHER")
PRIORITIES: tuple[str, ...] = ("LOW", "NORMAL", "HIGH", "URGENT")
OPEN_STATES: frozenset[str] = frozenset({"NEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED"})
_NEXT: Mapping[str, frozenset[str]] = {
    "NEW": frozenset({"ASSIGNED", "CANCELLED"}),
    "ASSIGNED": frozenset({"IN_PROGRESS", "ASSIGNED", "CANCELLED"}),
    "IN_PROGRESS": frozenset({"RESOLVED", "CANCELLED"}),
    "RESOLVED": frozenset({"CLOSED", "IN_PROGRESS"}),
    "CLOSED": frozenset(),
    "CANCELLED": frozenset(),
}


class TicketTransitionError(VitaError):
    code = "ERR_CRM_TICKET_TRANSITION"
    http_status = 409


@dataclass(frozen=True)
class NewTicket:
    customer: str
    subject: str
    ticket_type: str
    priority: str
    description: str
    device: str
    scheduled_on: date | None


def clean_new(fields: Mapping[str, object], today: date) -> NewTicket:
    customer = str(fields.get("customer") or "").strip()
    subject = " ".join(str(fields.get("subject") or "").split())
    if not customer:
        raise InvalidArgumentError("Cần chọn khách hàng")
    if not subject or len(subject) > 140:
        raise InvalidArgumentError("Tiêu đề phiếu từ 1 đến 140 ký tự")
    ttype = str(fields.get("ticket_type") or "REPAIR")
    prio = str(fields.get("priority") or "NORMAL")
    if ttype not in TYPES or prio not in PRIORITIES:
        raise InvalidArgumentError("Loại hoặc mức ưu tiên không hợp lệ")
    desc = str(fields.get("description") or "").strip()
    if len(desc) > 2000:
        raise InvalidArgumentError("Mô tả tối đa 2000 ký tự")
    raw = str(fields.get("scheduled_on") or "").strip()
    when: date | None = None
    if raw:
        try:
            when = date.fromisoformat(raw[:10])
        except ValueError:
            raise InvalidArgumentError("Ngày hẹn không hợp lệ") from None
        if when < today:
            raise InvalidArgumentError("Ngày hẹn không được ở quá khứ")
    return NewTicket(
        customer, subject, ttype, prio, desc, str(fields.get("device") or "").strip()[:100], when
    )


def check_transition(current: str, new: str, technician: str, resolution: str) -> None:
    if new not in _NEXT.get(current, frozenset()):
        raise TicketTransitionError(f"Không chuyển phiếu từ {current} sang {new}")
    if new in ("ASSIGNED", "IN_PROGRESS", "RESOLVED") and not technician:
        raise InvalidArgumentError("Cần giao kỹ thuật viên trước")
    if new == "RESOLVED" and not resolution.strip():
        raise InvalidArgumentError("Cần ghi cách xử lý khi hoàn tất")


def next_states(status: str) -> list[str]:
    return sorted(_NEXT.get(status, frozenset()))


def is_open(status: str) -> bool:
    return status in OPEN_STATES
