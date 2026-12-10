"""Voucher, thẻ quà tặng, voucher sinh nhật (hàm thuần, Decimal, VND nguyên)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import largest_remainder

ZERO = Decimal(0)
HUNDRED = Decimal(100)
VOUCHER, GIFT_CARD, BIRTHDAY = "VOUCHER", "GIFT_CARD", "BIRTHDAY"
KINDS = (VOUCHER, GIFT_CARD, BIRTHDAY)
PERCENT, FIXED = "PERCENT", "FIXED"
ACTIVE, USED, EXPIRED, VOID = "ACTIVE", "USED", "EXPIRED", "VOID"
STATUSES = (ACTIVE, USED, EXPIRED, VOID)
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_BATCH = 1000


class VoucherError(VitaError):
    code = "ERR_VOUCHER_INVALID"
    http_status = 422


@dataclass(frozen=True)
class Voucher:
    kind: str
    mode: str  # PERCENT | FIXED (thẻ quà tặng luôn trừ theo số dư)
    value: Decimal
    max_discount: Decimal = ZERO  # 0 = không trần
    min_order: Decimal = ZERO
    balance: Decimal = ZERO  # thẻ quà tặng
    valid_from: date | None = None
    valid_to: date | None = None
    usage_limit: int = 1  # 0 = không giới hạn
    used_count: int = 0
    status: str = ACTIVE
    customer: str = ""  # khác rỗng: chỉ khách đó dùng


@dataclass(frozen=True)
class Redemption:
    discount: Decimal
    new_balance: Decimal
    new_status: str


def _vnd(v: Decimal) -> Decimal:
    return v.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def validate_definition(v: Voucher) -> None:
    if v.kind not in KINDS or v.mode not in (PERCENT, FIXED):
        raise VoucherError("unknown kind or mode")
    if v.valid_from and v.valid_to and v.valid_to < v.valid_from:
        raise VoucherError("valid_to before valid_from")
    if v.min_order < 0 or v.max_discount < 0 or v.usage_limit < 0:
        raise VoucherError("negative limit")
    if v.kind == GIFT_CARD:
        if v.balance <= 0:
            raise VoucherError("gift card balance must be positive")
        return
    if v.value <= 0 or (v.mode == PERCENT and v.value > HUNDRED):
        raise VoucherError("value out of range")


def generate_codes(
    prefix: str, count: int, existing: set[str], token: Callable[[], str]
) -> list[str]:
    """Sinh `count` mã duy nhất (không trùng `existing` lẫn nhau). `token` trả 8 ký tự thuộc bảng chữ."""
    pre = "".join(ch for ch in prefix.upper() if ch.isascii() and ch.isalnum())[:8]
    if not 1 <= count <= MAX_BATCH:
        raise VoucherError(f"count must be 1..{MAX_BATCH}")
    out: list[str] = []
    seen = set(existing)
    guard = 0
    while len(out) < count:
        guard += 1
        if guard > count * 50:
            raise VoucherError("cannot generate enough unique codes")
        t = token()
        if len(t) != 8 or any(ch not in ALPHABET for ch in t):
            raise VoucherError("bad token")
        code = f"{pre}-{t[:4]}-{t[4:]}" if pre else f"{t[:4]}-{t[4:]}"
        if code not in seen:
            seen.add(code)
            out.append(code)
    return out


def evaluate(v: Voucher, order_total: Decimal, customer: str, today: date) -> Redemption:
    """Tính phần giảm cho đơn. Ném VoucherError nếu không hợp lệ. Không ghi gì."""
    if v.status != ACTIVE:
        raise VoucherError(f"voucher is {v.status}")
    if v.valid_from and today < v.valid_from:
        raise VoucherError("voucher not yet valid")
    if v.valid_to and today > v.valid_to:
        raise VoucherError("voucher expired")
    if v.customer and v.customer != customer:
        raise VoucherError("voucher belongs to another customer")
    if order_total <= 0:
        raise VoucherError("order total must be positive")
    if order_total < v.min_order:
        raise VoucherError("order below minimum for voucher")
    if v.kind == GIFT_CARD:
        disc = min(v.balance, order_total)
        nb = v.balance - disc
        status = USED if nb == 0 else ACTIVE
    else:
        if v.usage_limit and v.used_count >= v.usage_limit:
            raise VoucherError("voucher usage limit reached")
        disc = v.value if v.mode == FIXED else _vnd(order_total * v.value / HUNDRED)
        if v.max_discount > 0:
            disc = min(disc, v.max_discount)
        disc = min(_vnd(disc), order_total)
        nb = v.balance
        status = USED if v.usage_limit and v.used_count + 1 >= v.usage_limit else ACTIVE
    assert_invariant(ZERO <= disc <= order_total, "voucher.discount_bounds")
    assert_invariant(nb >= 0, "voucher.balance_nonneg")
    return Redemption(disc, nb, status)


def restore(v: Voucher, discount: Decimal) -> Redemption:
    """Hoàn lại khi đơn bị hủy/trả: thẻ quà tặng cộng số dư; voucher mở lại nếu đã hết lượt."""
    if v.kind == GIFT_CARD:
        return Redemption(discount, v.balance + discount, VOID if v.status == VOID else ACTIVE)
    return Redemption(discount, v.balance, ACTIVE if v.status == USED else v.status)


def allocate_discount(discount: Decimal, line_amounts: Sequence[Decimal]) -> list[Decimal]:
    """Chia phần giảm cho từng dòng theo Largest Remainder: tổng chia == discount tuyệt đối."""
    if discount == 0 or not line_amounts:
        return [ZERO for _ in line_amounts]
    out = largest_remainder(discount, list(line_amounts), 0)
    assert_invariant(sum(out, ZERO) == discount, "voucher.allocation_conserved")
    return out


def birthday_due(birthday: date, today: date, last_issued_year: int, lead_days: int = 7) -> bool:
    """Phát voucher sinh nhật khi còn <= lead_days ngày đến sinh nhật và năm nay chưa phát."""
    if last_issued_year >= today.year:
        return False
    try:
        nxt = birthday.replace(year=today.year)
    except ValueError:  # 29/02 năm không nhuận
        nxt = date(today.year, 2, 28)
    if nxt < today:
        return False
    return (nxt - today).days <= lead_days
