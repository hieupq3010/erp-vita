"""Nội dung hóa đơn: người mua + dòng hàng (Decimal), dựng payload, (de)serialize `payload_json`.

Hàm thuần. Thuế dòng làm tròn VND, tổng = Σ (tiền hàng + thuế dòng) nên `grand_total` tự nhiên khớp
`build_payload` (không cần chênh lệch dồn dòng) và mọi bản điều chỉnh/thay thế tính lại từ dòng.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final, cast

from vita_erp.vita_core.errors import InvalidArgumentError

from .payload import InvoicePayload, SourceLine, build_payload

ZERO: Final = Decimal(0)
VAT_RATES: Final = (Decimal(0), Decimal(5), Decimal(8), Decimal(10))
MAX_LINES: Final = 200
MAX_QTY: Final = Decimal("1000000000")
MAX_PRICE: Final = Decimal("1000000000000")
_TAX_CODE = re.compile(r"^\d{10}(-\d{3})?$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class Customer:
    name: str
    tax_code: str = ""
    address: str = ""
    email: str = ""


@dataclass(frozen=True)
class Document:
    customer: Customer
    lines: tuple[SourceLine, ...]
    payload: InvoicePayload


def is_valid_tax_code(code: str) -> bool:
    """Mã số thuế VN: 10 số, hoặc 10 số + `-` + 3 số (đơn vị phụ thuộc). Rỗng = khách không có MST."""
    return code == "" or _TAX_CODE.match(code) is not None


def parse_customer(raw: Mapping[str, Any] | str | None) -> Customer:
    """Chấp nhận chuỗi (hóa đơn cũ chỉ lưu tên) hoặc dict {name, tax_code, address, email}."""
    if isinstance(raw, str):
        raw = {"name": raw}
    data: Mapping[str, Any] = raw or {}
    name = str(data.get("name") or "").strip()
    tax = str(data.get("tax_code") or "").strip()
    email = str(data.get("email") or "").strip()
    if not name:
        raise InvalidArgumentError("customer name required")
    if len(name) > 300 or len(str(data.get("address") or "")) > 500:
        raise InvalidArgumentError("customer text too long")
    if email and not _EMAIL.match(email):
        raise InvalidArgumentError("customer email invalid")
    return Customer(name, tax, str(data.get("address") or "").strip(), email)


def _dec(value: Any, what: str) -> Decimal:
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as e:
        raise InvalidArgumentError(f"{what} is not a number") from e
    if not d.is_finite():
        raise InvalidArgumentError(f"{what} is not a number")
    return d


def parse_lines(raw: Sequence[Mapping[str, Any]]) -> tuple[SourceLine, ...]:
    if not raw:
        raise InvalidArgumentError("invoice needs at least one line")
    if len(raw) > MAX_LINES:
        raise InvalidArgumentError("too many lines")
    out: list[SourceLine] = []
    for i, r in enumerate(raw, start=1):
        name = str(r.get("name") or "").strip()
        if not name:
            raise InvalidArgumentError(f"line {i}: name required")
        qty = _dec(r.get("qty"), f"line {i}: qty")
        price = _dec(r.get("net_rate", r.get("unit_price")), f"line {i}: unit price")
        vat = _dec(r.get("vat_rate", 0), f"line {i}: vat")
        if not (ZERO < qty <= MAX_QTY) or not (ZERO <= price <= MAX_PRICE):
            raise InvalidArgumentError(f"line {i}: qty must be > 0 and price >= 0")
        if vat not in VAT_RATES:
            raise InvalidArgumentError(f"line {i}: vat must be one of 0, 5, 8, 10")
        out.append(SourceLine(name[:300], qty, price, vat, bool(r.get("is_shipping"))))
    return tuple(out)


def natural_total(lines: Sequence[SourceLine]) -> Decimal:
    """Σ (tiền hàng + thuế dòng) với thuế dòng làm tròn VND như `build_payload`."""
    total = ZERO
    for ln in lines:
        net = (ln.qty * ln.net_rate).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        rate = ZERO if ln.is_shipping else ln.vat_rate
        total += net + (net * rate / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return total


def build_document(customer: Customer, lines: Sequence[SourceLine]) -> Document:
    payload = build_payload(lines, natural_total(lines))
    return Document(customer, tuple(lines), payload)


def to_json(doc: Document) -> str:
    return json.dumps(
        {
            "customer": {
                "name": doc.customer.name, "tax_code": doc.customer.tax_code,
                "address": doc.customer.address, "email": doc.customer.email,
            },
            "lines": [
                {"name": ln.name, "qty": str(ln.qty), "net_rate": str(ln.net_rate),
                 "vat_rate": str(ln.vat_rate), "is_shipping": ln.is_shipping}
                for ln in doc.lines
            ],
            "totals": {
                "net_total": str(doc.payload.net_total), "tax_total": str(doc.payload.tax_total),
                "grand_total": str(doc.payload.grand_total),
            },
        },
        ensure_ascii=False,
    )  # fmt: skip


def from_json(text: str) -> Document:
    """Đọc `payload_json` (kể cả bản cũ: `customer` là chuỗi, chưa có `totals`)."""
    try:
        raw = cast("Mapping[str, Any]", json.loads(text or "{}"))
    except ValueError as e:
        raise InvalidArgumentError("payload_json is not valid JSON") from e
    return build_document(parse_customer(raw.get("customer")), parse_lines(raw.get("lines") or []))


def info_changed(a: Customer, b: Customer) -> bool:
    return a != b


def line_rows(doc: Document) -> list[dict[str, str]]:
    """Dòng hiển thị: tên, SL, đơn giá, thành tiền, thuế suất, tiền thuế (chuỗi Decimal)."""
    return [
        {"name": x.name, "qty": str(x.qty), "unit_price": str(x.unit_price), "net_amount": str(x.net_amount),
         "vat_rate": str(x.vat_rate), "tax_amount": str(x.tax_amount)}
        for x in doc.payload.lines
    ]  # fmt: skip
