"""Payload HĐĐT chuẩn: thuế dòng làm tròn, chênh lệch dồn vào dòng có thuế cuối, tiền bằng chữ."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

ZERO = Decimal(0)
HUNDRED = Decimal(100)


def _vnd(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class SourceLine:
    name: str
    qty: Decimal
    net_rate: Decimal  # đơn giá chưa thuế
    vat_rate: Decimal = ZERO  # phần trăm
    is_shipping: bool = False


@dataclass(frozen=True)
class InvoiceLine:
    name: str
    qty: Decimal
    unit_price: Decimal
    net_amount: Decimal
    vat_rate: Decimal
    tax_amount: Decimal
    is_gift: bool


@dataclass(frozen=True)
class InvoicePayload:
    lines: tuple[InvoiceLine, ...]
    net_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    amount_in_words: str


def build_payload(lines: Sequence[SourceLine], grand_total: Decimal) -> InvoicePayload:
    if not lines:
        raise InvalidArgumentError("invoice needs at least one line")
    drafted: list[InvoiceLine] = []
    for ln in lines:
        if ln.qty <= ZERO or ln.net_rate < ZERO or ln.vat_rate < ZERO:
            raise InvalidArgumentError("bad line")
        net = _vnd(ln.qty * ln.net_rate)
        rate = ZERO if ln.is_shipping else ln.vat_rate  # phí giao: VAT 0
        gift = ln.net_rate == ZERO and not ln.is_shipping
        tax = _vnd(net * rate / HUNDRED)
        drafted.append(InvoiceLine(ln.name, ln.qty, ln.net_rate, net, rate, tax, gift))
    net_total = sum((x.net_amount for x in drafted), ZERO)
    target_tax = grand_total - net_total
    diff = target_tax - sum((x.tax_amount for x in drafted), ZERO)
    if diff != ZERO:
        taxed = [i for i, x in enumerate(drafted) if x.vat_rate > ZERO and x.net_amount > ZERO]
        if not taxed:
            raise InvalidArgumentError("grand_total does not match net total and no taxed line")
        # chênh lệch dồn vào dòng có thuế cuối; âm quá số thuế dòng đó thì lấy tiếp dòng trước
        for i in reversed(taxed):
            if diff == ZERO:
                break
            cur = drafted[i]
            delta = diff if diff > ZERO else max(diff, -cur.tax_amount)
            drafted[i] = replace(cur, tax_amount=cur.tax_amount + delta)
            diff -= delta
        if diff != ZERO:
            raise InvalidArgumentError("grand_total is lower than net total")
    tax_total = sum((x.tax_amount for x in drafted), ZERO)
    assert_invariant(tax_total == grand_total - net_total, "einvoice.tax_matches_grand_total")
    assert_invariant(all(x.tax_amount >= ZERO for x in drafted), "einvoice.tax_non_negative")
    return InvoicePayload(
        tuple(drafted), net_total, tax_total, grand_total, amount_in_words(grand_total)
    )


_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
_UNITS = ["", " nghìn", " triệu", " tỷ"]


def _triple(n: int, full: bool) -> str:
    h, t, u = n // 100, (n // 10) % 10, n % 10
    out: list[str] = []
    if full or h > 0:
        out.append(f"{_DIGITS[h]} trăm")
    if t == 0 and u != 0 and (full or h > 0):
        out.append("lẻ")
    elif t == 1:
        out.append("mười")
    elif t > 1:
        out.append(f"{_DIGITS[t]} mươi")
    if u == 1 and t > 1:
        out.append("mốt")
    elif u == 5 and t > 0:
        out.append("lăm")
    elif u != 0:
        out.append(_DIGITS[u])
    return " ".join(out)


def amount_in_words(amount: Decimal) -> str:
    """Tiền VND nguyên bằng chữ (tới hàng nghìn tỷ). Âm -> 'âm ...'."""
    n = int(_vnd(amount))
    if n == 0:
        return "Không đồng"
    sign = "âm " if n < 0 else ""
    n = abs(n)
    if n >= 10**15:
        raise InvalidArgumentError("amount too large")
    groups: list[int] = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    parts: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        g = groups[idx]
        if g == 0:
            continue
        full = idx != len(groups) - 1
        parts.append(_triple(g, full) + (_UNITS[idx % 4] if idx < 4 else " nghìn tỷ"))
    text = sign + " ".join(parts) + " đồng"
    return text[0].upper() + text[1:]
