"""Sổ quỹ tiền mặt/ngân hàng: hàm thuần, Decimal, bất biến số dư.

Bất biến: ending_balance == opening_balance + total_in - total_out (và khớp tính lại từ các dòng
chưa hủy). Phiếu `BANK_CREDIT` (báo có ngân hàng) không hủy được, chỉ bỏ đối chiếu.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Literal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

from .errors import InsufficientFundsError, VoucherStateError

Direction = Literal["IN", "OUT"]
ZERO = Decimal(0)

CASH_RECEIPT = "CASH_RECEIPT"
BANK_CREDIT = "BANK_CREDIT"
PAYMENT = "PAYMENT"
TRANSFER_IN = "TRANSFER_IN"
TRANSFER_OUT = "TRANSFER_OUT"
STATEMENT_IN = "STATEMENT_IN"  # nhập từ sao kê (hủy được, khác BANK_CREDIT của webhook)
STATEMENT_OUT = "STATEMENT_OUT"


# Khoá hệ thống tự sinh dòng sổ (phiếu chi, webhook ngân hàng, PayOS...): client không được đặt trước.
RESERVED_KEY_PREFIXES = ("PV-", "sepay-", "casso-", "payos-", "bank-", "usr-")
USER_KEY_PREFIX = "usr-"
MANUAL_KINDS = frozenset({CASH_RECEIPT, PAYMENT, TRANSFER_IN, TRANSFER_OUT})
MAX_USER_KEY = 140


def user_entry_key(raw: str, user: str) -> str:
    """Tên dòng sổ do server sinh từ khoá idempotency của client: `usr-<sha256(user, khoá)>`.

    Từ chối khoá rỗng/quá dài và khoá mang tiền tố dành riêng cho hệ thống (không phân biệt hoa/thường).
    Cùng (user, khoá) -> cùng tên (idempotent); khác user không thể đụng nhau hay đụng khoá hệ thống."""
    key = (raw or "").strip()
    if not key or len(key) > MAX_USER_KEY:
        raise InvalidArgumentError("idempotency_key required (max 140 chars)")
    if key.lower().startswith(tuple(p.lower() for p in RESERVED_KEY_PREFIXES)):
        raise InvalidArgumentError("idempotency_key uses a reserved prefix")
    digest = hashlib.sha256(f"{user}\x1f{key}".encode()).hexdigest()[:40]
    return f"{USER_KEY_PREFIX}{digest}"


@dataclass(frozen=True)
class Entry:
    id: str
    direction: Direction
    amount: Decimal
    kind: str
    ref: str = ""
    voided: bool = False


@dataclass(frozen=True)
class Book:
    code: str
    opening_balance: Decimal
    total_in: Decimal
    total_out: Decimal
    ending_balance: Decimal
    entries: tuple[Entry, ...] = ()
    allow_negative: bool = False


def _recompute(book: Book) -> tuple[Decimal, Decimal]:
    tin = sum((e.amount for e in book.entries if not e.voided and e.direction == "IN"), ZERO)
    tout = sum((e.amount for e in book.entries if not e.voided and e.direction == "OUT"), ZERO)
    return tin, tout


def assert_book(book: Book) -> None:
    assert_invariant(
        book.ending_balance == book.opening_balance + book.total_in - book.total_out,
        "cashbook.ending_balance",
    )
    tin, tout = _recompute(book)
    assert_invariant(
        tin == book.total_in and tout == book.total_out, "cashbook.totals_match_entries"
    )
    assert_invariant(book.allow_negative or book.ending_balance >= ZERO, "cashbook.non_negative")


def open_book(code: str, opening_balance: Decimal, *, allow_negative: bool = False) -> Book:
    book = Book(code, opening_balance, ZERO, ZERO, opening_balance, (), allow_negative)
    assert_book(book)
    return book


def _check_amount(amount: Decimal) -> None:
    if not isinstance(amount, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("amount must be Decimal")
    if not amount.is_finite() or amount <= ZERO:
        raise InvalidArgumentError("amount must be > 0")


def post(book: Book, entry: Entry) -> Book:
    """Ghi một dòng. Trùng id -> bỏ qua (idempotent), chi vượt số dư -> lỗi 409."""
    assert_book(book)
    _check_amount(entry.amount)
    if entry.voided:
        raise InvalidArgumentError("cannot post a voided entry")
    if any(e.id == entry.id for e in book.entries):
        return book
    tin, tout = book.total_in, book.total_out
    if entry.direction == "IN":
        tin += entry.amount
    else:
        tout += entry.amount
    ending = book.opening_balance + tin - tout
    if not book.allow_negative and ending < ZERO:
        raise InsufficientFundsError(f"book {book.code}: balance would be negative")
    new = replace(
        book, total_in=tin, total_out=tout, ending_balance=ending, entries=(*book.entries, entry)
    )
    assert_book(new)
    return new


def void(book: Book, entry_id: str) -> Book:
    """Hủy dòng (đảo tác động). Báo có ngân hàng không hủy được."""
    assert_book(book)
    target = next((e for e in book.entries if e.id == entry_id), None)
    if target is None:
        raise InvalidArgumentError("unknown entry")
    if target.voided:
        return book
    if target.kind == BANK_CREDIT:
        raise VoucherStateError("bank credit cannot be voided; unreconcile instead")
    if target.kind in (TRANSFER_IN, TRANSFER_OUT):  # hủy 1 vế làm lệch tổng hai sổ (Z3 P2)
        raise VoucherStateError("transfer leg cannot be voided alone")
    entries = tuple(replace(e, voided=True) if e.id == entry_id else e for e in book.entries)
    tin, tout = book.total_in, book.total_out
    if target.direction == "IN":
        tin -= target.amount
    else:
        tout -= target.amount
    ending = book.opening_balance + tin - tout
    if not book.allow_negative and ending < ZERO:
        raise InsufficientFundsError(f"book {book.code}: voiding would make balance negative")
    new = replace(book, total_in=tin, total_out=tout, ending_balance=ending, entries=entries)
    assert_book(new)
    return new


def transfer(src: Book, dst: Book, amount: Decimal, transfer_id: str) -> tuple[Book, Book]:
    """Chuyển quỹ: tổng số dư hai sổ bảo toàn; lỗi ở vế đầu thì không đổi sổ nào."""
    if src.code == dst.code:
        raise InvalidArgumentError("source and destination must differ")
    before = src.ending_balance + dst.ending_balance
    out = post(src, Entry(f"{transfer_id}:out", "OUT", amount, TRANSFER_OUT, transfer_id))
    inn = post(dst, Entry(f"{transfer_id}:in", "IN", amount, TRANSFER_IN, transfer_id))
    assert_invariant(
        out.ending_balance + inn.ending_balance == before, "cashbook.transfer_conserves"
    )
    return out, inn


def simulate_post(book: Book, entry: Entry) -> Decimal:
    """Không ghi DB: số dư cuối nếu ghi `entry`."""
    return post(book, entry).ending_balance
