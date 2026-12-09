"""Yêu cầu mua hàng (thuần): tổng tiền Decimal, bảng chuyển trạng thái, ngưỡng duyệt."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.money import quantize

DRAFT = "Draft"
PENDING_APPROVAL = "Pending Approval"
APPROVED = "Approved"
REJECTED = "Rejected"

SUBMIT = "submit"
APPROVE = "approve"
REJECT = "reject"
REOPEN = "reopen"

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)


class BadTransitionError(VitaError):
    code = "ERR_BAD_TRANSITION"
    http_status = 409


class InvalidLineError(VitaError):
    code = "ERR_INVALID_LINE"
    http_status = 400


TRANSITIONS: dict[tuple[str, str], str] = {
    (DRAFT, SUBMIT): PENDING_APPROVAL,
    (PENDING_APPROVAL, APPROVE): APPROVED,
    (PENDING_APPROVAL, REJECT): REJECTED,
    (REJECTED, REOPEN): DRAFT,
}


def next_status(current: str, event: str) -> str:
    try:
        return TRANSITIONS[(current, event)]
    except KeyError:
        raise BadTransitionError(f"cannot {event} from {current}") from None


@dataclass(frozen=True)
class Line:
    qty: Decimal
    unit_price: Decimal
    discount_pct: Decimal = _ZERO

    def __post_init__(self) -> None:
        if self.qty <= _ZERO:
            raise InvalidLineError("qty must be positive")
        if self.unit_price < _ZERO:
            raise InvalidLineError("unit_price must not be negative")
        if not _ZERO <= self.discount_pct <= _HUNDRED:
            raise InvalidLineError("discount_pct must be within 0..100")


def _dec(value: Any, field: str) -> Decimal:
    if isinstance(value, float):
        raise InvalidLineError(f"{field}: float not allowed, use Decimal/str")
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        raise InvalidLineError(f"{field}: not a number") from None
    if not d.is_finite():
        raise InvalidLineError(f"{field}: not finite")
    return d


def lines_from_json(text: str) -> list[Line]:
    """Đọc lines_json; số JSON parse thẳng sang Decimal (không qua float)."""
    try:
        raw: Any = json.loads(text or "[]", parse_float=Decimal)
    except ValueError as e:
        raise InvalidLineError(f"invalid lines_json: {e}") from e
    if not isinstance(raw, list):
        raise InvalidLineError("lines_json must be a list")
    out: list[Line] = []
    for row in raw:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(row, Mapping):
            raise InvalidLineError("each line must be an object")
        r: Mapping[str, Any] = row  # pyright: ignore[reportUnknownVariableType]
        out.append(
            Line(
                _dec(r.get("qty"), "qty"),
                _dec(r.get("unit_price"), "unit_price"),
                _dec(r.get("discount", 0), "discount"),
            )
        )
    return out


def total_from_lines(lines: Sequence[Line]) -> Decimal:
    """Tổng = Σ quantize(qty*unit_price*(1-discount%)), làm tròn từng dòng (HALF_UP, 2 số)."""
    total = _ZERO
    for ln in lines:
        gross = ln.qty * ln.unit_price * (Decimal(1) - ln.discount_pct / _HUNDRED)
        total += quantize(gross)
    return quantize(total)


def needs_approval(total: Decimal, threshold: Decimal) -> bool:
    """Tổng đạt hoặc vượt ngưỡng thì phải qua duyệt."""
    return total >= threshold
