"""Vòng đời hợp đồng (thuần): bảng chuyển trạng thái, hạn, kỳ hiệu lực."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from vita_erp.vita_core.errors import VitaError

DRAFT = "Draft"
ACTIVE = "Active"
EXPIRED = "Expired"
TERMINATED = "Terminated"

ACTIVATE = "activate"
EXPIRE = "expire"
TERMINATE = "terminate"


class BadTransitionError(VitaError):
    code = "ERR_BAD_TRANSITION"
    http_status = 409


class InvalidContractError(VitaError):
    code = "ERR_INVALID_CONTRACT"
    http_status = 400


TRANSITIONS: dict[tuple[str, str], str] = {
    (DRAFT, ACTIVATE): ACTIVE,
    (ACTIVE, EXPIRE): EXPIRED,
    (ACTIVE, TERMINATE): TERMINATED,
}


def next_status(current: str, event: str) -> str:
    try:
        return TRANSITIONS[(current, event)]
    except KeyError:
        raise BadTransitionError(f"cannot {event} from {current}") from None


def is_expired(end_date: date | None, today: date) -> bool:
    """Ngày kết thúc tính trọn ngày: hết hạn từ ngày kế tiếp. Không có end_date = không hết hạn."""
    return end_date is not None and end_date < today


def plan_expiry(status: str, end_date: date | None, today: date, *, manual: bool = False) -> bool:
    """Quyết định hết hạn dùng chung cho scheduler và thao tác thủ công.

    True = cần chuyển Active -> Expired. False = không làm gì: hợp đồng đã Expired (gọi lặp
    idempotent) hoặc (chỉ scheduler) chưa quá end_date. Thủ công được hết hạn sớm khi còn Active.
    Trạng thái khác (Draft/Terminated) -> BadTransitionError qua bảng chuyển trạng thái.
    """
    if status == EXPIRED:
        return False
    if not manual and not is_expired(end_date, today):
        return False
    next_status(status, EXPIRE)  # ném BadTransitionError nếu không đi được
    return True


def days_to_expiry(end_date: date | None, today: date) -> int | None:
    if end_date is None:
        return None
    return (end_date - today).days


def validate_period(start: date | None, end: date | None) -> None:
    if start is None:
        raise InvalidContractError("start_date is required")
    if end is not None and end < start:
        raise InvalidContractError("end_date must not be before start_date")


def validate_value(value: Decimal) -> None:
    if not value.is_finite() or value < 0:
        raise InvalidContractError("value must be a non-negative finite Decimal")
