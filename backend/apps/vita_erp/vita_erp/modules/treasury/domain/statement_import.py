"""Import sao kê ngân hàng / sổ quỹ: đọc CSV-XLSX, ánh xạ cột, Dry-Run, khóa chống trùng, kế hoạch ghi sổ.

Hàm thuần, Decimal (cấm float). Quy trình 3 bước của màn Import:
1. `read_table` (tệp -> bảng chữ) + `suggest_mapping`;
2. `preview_statement` (không ghi DB): mỗi dòng OK / ERROR / DUPLICATE theo `idempotency_hash`;
3. `plan_import` (đóng gói bất biến): đẩy các dòng OK vào `Book` thuần rồi khẳng định số dư.

Khóa chống trùng = sha256(sổ, ngày, chiều, số tiền, tham chiếu, diễn giải, số lần xuất hiện của đúng dòng
đó trong tệp). Dòng giống hệt nhau trong cùng tệp vẫn nhập được (đánh số thứ tự xuất hiện), nhập lại
cùng tệp thì toàn bộ thành DUPLICATE.
"""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Final

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

from . import cashbook as cb
from .cash_import import MAX_BYTES, check_file
from .xlsx_read import read_xlsx

ZERO: Final = Decimal(0)
MAX_AMOUNT: Final = Decimal("999999999999999")
OK: Final = "OK"
ERROR: Final = "ERROR"
DUPLICATE: Final = "DUPLICATE"
FIELDS: Final = ("date", "description", "reference", "debit", "credit", "amount", "balance")
MODES: Final = ("SPLIT", "SIGNED")

# khóa chuẩn -> tên cột (đã bỏ dấu, thường hóa); khớp chính xác trước, "chứa" sau
_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "date": ("ngay giao dich", "ngay gd", "ngay hach toan", "ngay hieu luc", "ngay", "transaction date", "posting date", "value date", "date"),
    "description": ("noi dung giao dich", "noi dung", "dien giai", "mo ta", "chi tiet", "description", "details", "narrative", "remarks"),
    "reference": ("so tham chieu", "ma giao dich", "so but toan", "so chung tu", "so ct", "ma gd", "reference", "ref no", "trace no", "ref"),
    "debit": ("so tien ghi no", "ghi no", "phat sinh no", "rut ra", "tien ra", "so tien chi", "debit", "withdrawal", "chi"),
    "credit": ("so tien ghi co", "ghi co", "phat sinh co", "nop vao", "tien vao", "so tien thu", "credit", "deposit", "thu"),
    "amount": ("so tien", "gia tri", "amount"),
    "balance": ("so du sau giao dich", "so du sau gd", "so du cuoi", "so du", "running balance", "balance"),
}  # fmt: skip

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?$")
_YMD = re.compile(r"^(\d{4})[/.](\d{1,2})[/.](\d{1,2})(?:\s.*)?$")
_DMY = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})(?:[\sT].*)?$")


def fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text.strip().lower().replace("đ", "d"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t)


# ---- Bước 1: đọc tệp -> bảng chữ ----


@dataclass(frozen=True)
class Table:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]  # các dòng dữ liệu (sau dòng tiêu đề), cùng độ dài tiêu đề
    header_row: (
        int  # chỉ số dòng tiêu đề trong tệp gốc (0-based): dòng phía trên bị bỏ (tiêu đề ngân hàng)
    )


def decode_csv(content: bytes) -> list[list[str]]:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = content.decode("utf-16")
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1258", errors="replace")
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max(",;\t|", key=first.count) if first else ","
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows = [[c.strip() for c in r] for r in reader if any(c.strip() for c in r)]
    except csv.Error as e:
        raise InvalidArgumentError("csv is malformed") from e
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def _header_score(row: Sequence[str]) -> int:
    hits = 0
    for cell in row:
        f = fold(cell)
        if f and any(f == a or a in f for names in _ALIASES.values() for a in names if len(a) > 3):
            hits += 1
    return hits


def read_table(filename: str, content: bytes) -> Table:
    """CSV hoặc XLSX -> `Table`. Dòng tiêu đề = dòng đầu (trong 30 dòng đầu) khớp nhiều tên cột nhất."""
    check_file(filename, len(content), 0)
    raw = read_xlsx(content) if filename.lower().endswith(".xlsx") else decode_csv(content)
    if len(raw) < 2:
        raise InvalidArgumentError("file needs a header row and at least one data row")
    best, best_score = 0, -1
    for i, row in enumerate(raw[:30]):
        score = _header_score(row)
        if score > best_score:
            best, best_score = i, score
    headers = tuple(c.strip() or f"Cột {i + 1}" for i, c in enumerate(raw[best]))
    data = tuple(tuple(r) for r in raw[best + 1 :])
    check_file(filename, len(content), len(data))
    return Table(headers, data, best)


def suggest_mapping(headers: Sequence[str]) -> dict[str, int | None]:
    """Gợi ý cột theo tên (bỏ dấu); mỗi cột chỉ gán cho một trường."""
    folded = [fold(h) for h in headers]
    taken: set[int] = set()
    out: dict[str, int | None] = dict.fromkeys(FIELDS)
    for stage in ("exact", "contains"):
        for field in FIELDS:
            if out[field] is not None:
                continue
            for alias in _ALIASES[field]:
                idx = next(
                    (
                        i for i, h in enumerate(folded)
                        if i not in taken and h and (h == alias if stage == "exact" else (len(alias) > 3 and alias in h))
                    ),
                    None,
                )  # fmt: skip
                if idx is not None:
                    out[field] = idx
                    taken.add(idx)
                    break
    return out


def suggest_mode(mapping: Mapping[str, int | None]) -> str:
    return (
        "SPLIT"
        if mapping.get("debit") is not None and mapping.get("credit") is not None
        else "SIGNED"
    )


# ---- Bước 2: phân tích số tiền, ngày ----


def parse_money(text: str) -> Decimal | None:
    """Chuỗi tiền -> Decimal có dấu (None nếu rỗng). Hiểu 1.234.567 | 1,234,567.50 | 1.234.567,5 | (500.000) | 500000-."""
    t = text.strip()
    if not t:
        return None
    negative = False
    if t.startswith("(") and t.endswith(")"):
        negative, t = True, t[1:-1]
    t = re.sub(r"(?i)\s*(vnd|vnđ|đ|d)$", "", t.strip()).replace(" ", "").replace("\u00a0", "")
    if t.endswith("-"):
        negative, t = True, t[:-1]
    if t.startswith("-"):
        negative, t = not negative, t[1:]
    elif t.startswith("+"):
        t = t[1:]
    if not re.fullmatch(r"[\d.,]+", t) or not re.search(r"\d", t):
        raise InvalidArgumentError("bad amount")
    t = _normalize_separators(t)
    try:
        value = Decimal(t)
    except InvalidOperation as e:
        raise InvalidArgumentError("bad amount") from e
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise InvalidArgumentError("more than 2 decimals")
    if value > MAX_AMOUNT:
        raise InvalidArgumentError("amount too large")
    return -value if negative else value


def _normalize_separators(t: str) -> str:
    if "," in t and "." in t:  # dấu xuất hiện sau cùng là phần thập phân
        dec, grp = (
            ("," if t.rfind(",") > t.rfind(".") else "."),
            ("." if t.rfind(",") > t.rfind(".") else ","),
        )
        if t.count(dec) != 1:
            raise InvalidArgumentError("bad amount")
        return t.replace(grp, "").replace(dec, ".")
    for sep in (",", "."):
        if sep not in t:
            continue
        parts = t.split(sep)
        if (
            len(parts) > 2 or len(parts[-1]) == 3
        ):  # nhiều lần, hoặc đúng 3 chữ số sau: ngăn hàng nghìn
            if not all(len(p) == 3 for p in parts[1:]) or not 1 <= len(parts[0]) <= 3:
                raise InvalidArgumentError("bad amount")
            return "".join(parts)
        return t.replace(sep, ".")
    return t


def parse_date(text: str) -> date:
    """ISO, d/m/Y, d-m-Y, d.m.Y, Y/m/d (kèm giờ thì bỏ giờ). Mơ hồ d/m: theo thông lệ Việt Nam (ngày trước)."""
    t = text.strip()
    try:
        if m := _ISO.match(t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _YMD.match(t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _DMY.match(t):
            year = int(m[3])
            return date(2000 + year if year < 100 else year, int(m[2]), int(m[1]))
    except ValueError as e:
        raise InvalidArgumentError("bad date") from e
    raise InvalidArgumentError("bad date")


# ---- Bước 2: Dry-Run ----


@dataclass(frozen=True)
class StatementLine:
    line: int  # 1-based trong phần dữ liệu
    entry_date: date | None
    direction: str  # "IN" | "OUT" | ""
    amount: Decimal | None
    description: str
    reference: str
    balance: Decimal | None
    key: str
    status: str
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Preview:
    lines: tuple[StatementLine, ...]
    ok: int
    errors: int
    duplicates: int
    total_in: Decimal
    total_out: Decimal
    date_from: date | None
    date_to: date | None


def _cell(row: Sequence[str], idx: int | None) -> str:
    return row[idx].strip() if idx is not None and 0 <= idx < len(row) else ""


def normalize_mapping(mapping: Mapping[str, object], width: int) -> dict[str, int | None]:
    out: dict[str, int | None] = {}
    for field in FIELDS:
        raw = mapping.get(field)
        if raw in (None, "", -1):
            out[field] = None
            continue
        try:
            idx = int(str(raw))
        except ValueError as e:
            raise InvalidArgumentError(f"bad column for {field}") from e
        if not 0 <= idx < width:
            raise InvalidArgumentError(f"column for {field} out of range")
        out[field] = idx
    used = [i for i in out.values() if i is not None]
    if len(used) != len(set(used)):
        raise InvalidArgumentError("one column mapped to two fields")
    return out


def validate_mapping(mapping: Mapping[str, int | None], mode: str) -> None:
    if mode not in MODES:
        raise InvalidArgumentError("mode must be SPLIT or SIGNED")
    if mapping.get("date") is None:
        raise InvalidArgumentError("date column is required")
    if mode == "SPLIT" and (mapping.get("debit") is None and mapping.get("credit") is None):
        raise InvalidArgumentError("debit and/or credit column is required")
    if mode == "SIGNED" and mapping.get("amount") is None:
        raise InvalidArgumentError("amount column is required")


def line_key(
    book: str,
    d: date,
    direction: str,
    amount: Decimal,
    reference: str,
    description: str,
    occurrence: int,
) -> str:
    """idempotency_hash của một dòng sao kê (ổn định giữa các lần nhập cùng nội dung)."""
    parts = [
        "STMT", book, d.isoformat(), direction, format(amount.normalize(), "f"),
        fold(reference), fold(description), str(occurrence),
    ]  # fmt: skip
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _direction_amount(
    row: Sequence[str], m: Mapping[str, int | None], mode: str, positive_is: str, errs: list[str]
) -> tuple[str, Decimal | None]:
    try:
        if mode == "SPLIT":
            debit = parse_money(_cell(row, m.get("debit")))
            credit = parse_money(_cell(row, m.get("credit")))
            debit = abs(debit) if debit else None
            credit = abs(credit) if credit else None
            if debit and credit:
                errs.append("both_sides")
                return "", None
            if not debit and not credit:
                errs.append("amount")
                return "", None
            # "Ghi nợ" trên sao kê = tiền ra khỏi tài khoản; "Ghi có" = tiền vào
            return ("OUT", debit) if debit else ("IN", credit)
        amount = parse_money(_cell(row, m.get("amount")))
    except InvalidArgumentError:
        errs.append("amount")
        return "", None
    if amount is None or amount == ZERO:
        errs.append("amount")
        return "", None
    other = "OUT" if positive_is == "IN" else "IN"
    return (positive_is if amount > 0 else other), abs(amount)


def preview_statement(
    book: str,
    rows: Sequence[Sequence[str]],
    mapping: Mapping[str, object],
    *,
    mode: str = "SPLIT",
    positive_is: str = "IN",
    existing_keys: frozenset[str] = frozenset(),
    today: date | None = None,
    max_rows: int = 1000,
) -> Preview:
    """Không ghi DB. Dòng trống bị bỏ qua; trùng với dữ liệu đã có -> DUPLICATE."""
    if len(rows) > max_rows:
        raise InvalidArgumentError("more than 1000 rows")
    if positive_is not in ("IN", "OUT"):
        raise InvalidArgumentError("positive_is must be IN or OUT")
    width = max((len(r) for r in rows), default=0)
    m = normalize_mapping(mapping, max(width, 1))
    validate_mapping(m, mode)
    today = today or date.today()
    seen: dict[tuple[str, ...], int] = {}
    out: list[StatementLine] = []
    for n, row in enumerate(rows, start=1):
        if not any(c.strip() for c in row):
            continue
        errs: list[str] = []
        d: date | None = None
        try:
            d = parse_date(_cell(row, m["date"]))
            if d > today:
                errs.append("date_in_future")
        except InvalidArgumentError:
            errs.append("date")
        direction, amount = _direction_amount(row, m, mode, positive_is, errs)
        try:
            balance = parse_money(_cell(row, m.get("balance")))
        except InvalidArgumentError:
            balance = None
            errs.append("balance")
        desc, ref = _cell(row, m.get("description")), _cell(row, m.get("reference"))
        key, status, warns = "", ERROR, ()
        if not errs and d is not None and amount is not None:
            base = (
                d.isoformat(),
                direction,
                format(amount.normalize(), "f"),
                fold(ref),
                fold(desc),
            )
            occurrence = seen.get(base, 0)
            seen[base] = occurrence + 1
            key = line_key(book, d, direction, amount, ref, desc, occurrence)
            status = DUPLICATE if key in existing_keys else OK
            warns = ("repeated_in_file",) if occurrence else ()
        out.append(
            StatementLine(
                n, d, direction, amount, desc, ref, balance, key, status, tuple(errs), warns
            )
        )
    lines = _balance_checks(out)
    oks = [ln for ln in lines if ln.status == OK]
    total_in = sum((ln.amount or ZERO for ln in oks if ln.direction == "IN"), ZERO)
    total_out = sum((ln.amount or ZERO for ln in oks if ln.direction == "OUT"), ZERO)
    dates = [ln.entry_date for ln in oks if ln.entry_date is not None]
    return Preview(
        tuple(lines), len(oks), sum(ln.status == ERROR for ln in lines),
        sum(ln.status == DUPLICATE for ln in lines), total_in, total_out,
        min(dates) if dates else None, max(dates) if dates else None,
    )  # fmt: skip


def _signed(ln: StatementLine) -> Decimal:
    amount = ln.amount or ZERO
    return amount if ln.direction == "IN" else -amount


def _balance_checks(lines: list[StatementLine]) -> list[StatementLine]:
    """Cột số dư (nếu có) phải liền mạch theo thứ tự tệp (xuôi hoặc mới nhất trước): lệch -> cảnh báo `balance_gap`."""
    valid = [ln for ln in lines if ln.status != ERROR and ln.balance is not None]
    if len(valid) < 2:
        return lines
    dates = [ln.entry_date for ln in valid if ln.entry_date is not None]
    ascending = len(dates) < 2 or dates[0] <= dates[-1]
    gaps: set[int] = set()
    for prev, cur in itertools.pairwise(valid):
        assert prev.balance is not None and cur.balance is not None
        expected = prev.balance + _signed(cur) if ascending else prev.balance - _signed(prev)
        if expected != cur.balance:
            gaps.add(cur.line)
    return [
        StatementLine(
            ln.line, ln.entry_date, ln.direction, ln.amount, ln.description, ln.reference, ln.balance,
            ln.key, ln.status, ln.errors, (*ln.warnings, "balance_gap") if ln.line in gaps else ln.warnings,
        )
        for ln in lines
    ]  # fmt: skip


# ---- Bước 3: kế hoạch ghi sổ (bất biến số dư) ----


def entry_kind(direction: str) -> str:
    return cb.STATEMENT_IN if direction == "IN" else cb.STATEMENT_OUT


def rows_to_write(p: Preview) -> tuple[StatementLine, ...]:
    """Chỉ dòng OK, thứ tự ghi: tiền vào trước rồi tiền ra (mỗi nhóm theo ngày) để số dư không âm giữa chừng."""
    ok = [ln for ln in p.lines if ln.status == OK]
    ordered = sorted(ok, key=lambda ln: (ln.direction != "IN", ln.entry_date or date.min, ln.line))
    return tuple(ordered)


@dataclass(frozen=True)
class ImportPlan:
    book: cb.Book
    lines: tuple[StatementLine, ...]
    total_in: Decimal
    total_out: Decimal
    opening: Decimal
    closing: Decimal


def plan_import(book: cb.Book, p: Preview) -> ImportPlan:
    """Đẩy các dòng OK vào `book` thuần. Đầu/cuối đều `assert_book`; lỗi (hết quỹ) thì không dòng nào được ghi."""
    cb.assert_book(book)
    todo = rows_to_write(p)
    new = book
    for ln in todo:
        assert ln.amount is not None
        new = cb.post(
            new,
            cb.Entry(
                ln.key,
                "IN" if ln.direction == "IN" else "OUT",
                ln.amount,
                entry_kind(ln.direction),
                "import",
            ),
        )
    total_in = sum((ln.amount or ZERO for ln in todo if ln.direction == "IN"), ZERO)
    total_out = sum((ln.amount or ZERO for ln in todo if ln.direction == "OUT"), ZERO)
    assert_invariant(
        new.ending_balance == book.ending_balance + total_in - total_out,
        "statement.balance_conserved",
    )
    assert_invariant(
        len(new.entries) == len(book.entries) + len(todo), "statement.entries_added_once"
    )
    cb.assert_book(new)
    return ImportPlan(new, todo, total_in, total_out, book.ending_balance, new.ending_balance)


def file_digest(content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise InvalidArgumentError("file larger than 2 MB")
    return hashlib.sha256(content).hexdigest()
