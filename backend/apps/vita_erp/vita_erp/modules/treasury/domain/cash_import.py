# ruff: noqa: E501
"""Nhập hàng loạt phiếu thu/chi: 2 bước (xem trước -> nhập dòng hợp lệ), chống trùng bằng hash dòng."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from vita_erp.vita_core.errors import InvalidArgumentError

MAX_ROWS = 1000
MAX_BYTES = 2 * 1024 * 1024
ALLOWED_EXT = (".xlsx", ".csv")
Kind = Literal["RECEIPT", "PAYMENT"]

OK = "OK"
ERROR = "ERROR"
DUPLICATE = "DUPLICATE"

# khóa chuẩn -> các tên cột chấp nhận (đã bỏ dấu, thường hóa)
_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("ngay",),
    "type": ("loai",),
    "amount": ("so tien",),
    "payer": ("nguoi nop", "nguoi nhan"),
    "party_code": ("ma kh/sdt", "ma doi tuong"),
    "reason": ("ly do thu", "ly do chi"),
    "description": ("dien giai",),
    "doc_no": ("so ct/ma gd", "so ct goc"),
    "order": ("ma don hang",),
    "debit_account": ("tk no",),
    "party_type": ("loai doi tuong",),
    "vat": ("thue gtgt",),
}
_AMOUNT_VN = re.compile(r"^\d{1,3}(\.\d{3})+$")
_AMOUNT_PLAIN = re.compile(r"^\d+(\.\d+)?$")


@dataclass(frozen=True)
class ImportRow:
    line: int
    values: Mapping[str, str]
    amount: Decimal | None
    entry_date: date | None
    key: str
    status: str
    errors: tuple[str, ...]


@dataclass(frozen=True)
class Preview:
    rows: tuple[ImportRow, ...]
    ok: int
    errors: int
    duplicates: int


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text.strip().lower().replace("đ", "d"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def check_file(filename: str, size: int, row_count: int) -> None:
    if not filename.lower().endswith(ALLOWED_EXT):
        raise InvalidArgumentError("only .xlsx/.csv allowed")
    if size > MAX_BYTES:
        raise InvalidArgumentError("file larger than 2 MB")
    if row_count > MAX_ROWS:
        raise InvalidArgumentError("more than 1000 rows")


def normalize_row(raw: Mapping[str, object]) -> dict[str, str]:
    folded = {_fold(str(k)): ("" if v is None else str(v).strip()) for k, v in raw.items()}
    out: dict[str, str] = {}
    for canon, names in _ALIASES.items():
        for n in names:
            if folded.get(n):
                out[canon] = folded[n]
                break
    return out


def parse_amount(text: str) -> Decimal:
    t = text.strip().replace(" ", "").replace(",", "") if "," in text else text.strip()
    if _AMOUNT_VN.match(t):
        t = t.replace(".", "")
    if not _AMOUNT_PLAIN.match(t):
        raise InvalidArgumentError("bad amount")
    try:
        value = Decimal(t)
    except InvalidOperation as e:
        raise InvalidArgumentError("bad amount") from e
    if value <= 0:
        raise InvalidArgumentError("amount must be > 0")
    return value


def parse_date(text: str) -> date:
    t = text.strip()
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}$", t):
            return date.fromisoformat(t)
        m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", t)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError as e:
        raise InvalidArgumentError("bad date") from e
    raise InvalidArgumentError("bad date")


def row_key(kind: Kind, values: Mapping[str, str], amount: Decimal, entry_date: date) -> str:
    """Hash ổn định của nội dung dòng (idempotency_key): cùng nội dung -> cùng khóa."""
    parts = [
        kind, entry_date.isoformat(), format(amount.normalize(), "f"),
        _fold(values.get("doc_no", "")), _fold(values.get("party_code", "")),
        _fold(values.get("payer", "")), _fold(values.get("description", "")),
        _fold(values.get("order", "")), _fold(values.get("reason", "")),
    ]  # fmt: skip
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def preview(
    kind: Kind,
    raw_rows: Sequence[Mapping[str, object]],
    existing_keys: frozenset[str] = frozenset(),
    today: date | None = None,
) -> Preview:
    """Không ghi DB. Trùng với dữ liệu đã có hoặc trùng trong cùng tệp -> DUPLICATE."""
    if len(raw_rows) > MAX_ROWS:
        raise InvalidArgumentError("more than 1000 rows")
    today = today or date.today()
    seen: set[str] = set()
    rows: list[ImportRow] = []
    for i, raw in enumerate(raw_rows, start=1):
        values = normalize_row(raw)
        errs: list[str] = []
        amount: Decimal | None = None
        d: date | None = None
        try:
            amount = parse_amount(values.get("amount", ""))
        except InvalidArgumentError:
            errs.append("amount")
        try:
            d = parse_date(values.get("date", ""))
            if kind == "RECEIPT" and d > today:
                errs.append("date_in_future")
        except InvalidArgumentError:
            errs.append("date")
        if kind == "PAYMENT" and not values.get("debit_account"):
            errs.append("debit_account")
        key = ""
        status = ERROR
        if not errs and amount is not None and d is not None:
            key = row_key(kind, values, amount, d)
            if key in existing_keys or key in seen:
                status = DUPLICATE
            else:
                status = OK
                seen.add(key)
        rows.append(ImportRow(i, values, amount, d, key, status, tuple(errs)))
    return Preview(
        tuple(rows),
        sum(r.status == OK for r in rows),
        sum(r.status == ERROR for r in rows),
        sum(r.status == DUPLICATE for r in rows),
    )


def rows_to_write(p: Preview) -> tuple[ImportRow, ...]:
    """Chỉ dòng OK. Gọi lại với existing_keys đã gồm khóa vừa ghi -> không còn dòng nào (idempotent)."""
    return tuple(r for r in p.rows if r.status == OK)
