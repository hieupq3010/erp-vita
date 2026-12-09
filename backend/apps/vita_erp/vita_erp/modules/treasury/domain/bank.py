# ruff: noqa: E501
"""Webhook ngân hàng chuẩn riêng (X-Hynozen-Signature) + mã thanh toán + khớp công nợ."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

from vita_erp.vita_core.errors import InvalidArgumentError

from .errors import SignatureError

SIGNATURE_HEADER = "X-Hynozen-Signature"
PAY_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_PAY_CODE = re.compile(r"HYZ([A-Z2-9]{6})")
_SO_NAME = re.compile(r"SAL-ORD-\d{4}-\d{5}")

MATCHED_FULL = "MATCHED_FULL"
MATCHED_SHORT = "MATCHED_SHORT"
MATCHED_OVER = "MATCHED_OVER"
UNMATCHED = "UNMATCHED"


def sign_body(raw_body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_body_signature(raw_body: bytes, header_value: str | None, secret: str) -> None:
    if not secret or not header_value:
        raise SignatureError("missing signature")
    expected = sign_body(raw_body, secret)
    if not hmac.compare_digest(
        expected.encode("ascii"), header_value.strip().lower().encode("utf-8")
    ):
        raise SignatureError("invalid signature")


def extract_pay_code(content: str) -> str | None:
    """upper, bỏ ký tự ngoài A-Z0-9, tìm HYZ + 6 ký tự."""
    cleaned = re.sub(r"[^A-Z0-9]", "", content.upper())
    m = _PAY_CODE.search(cleaned)
    return f"HYZ{m.group(1)}" if m else None


def extract_so_name(content: str) -> str | None:
    m = _SO_NAME.search(content.upper())
    return m.group(0) if m else None


@dataclass(frozen=True)
class BankTxn:
    txn_id: str
    account_no: str
    bank_code: str
    amount: Decimal
    content: str
    time: str


def parse_bank_body(raw_body: bytes) -> BankTxn:
    try:
        obj: Any = json.loads(raw_body, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError) as e:
        raise InvalidArgumentError("bad json") from e
    if not isinstance(obj, dict):
        raise InvalidArgumentError("bad body")
    body = cast("dict[str, Any]", obj)
    tid = str(body.get("transaction_id") or "").strip()
    if not tid:
        raise InvalidArgumentError("transaction_id required")
    try:
        amount = Decimal(str(body.get("amount")))
    except ArithmeticError as e:
        raise InvalidArgumentError("bad amount") from e
    bank = str(body.get("bank_code") or "bank").strip().lower()
    return BankTxn(
        f"{bank}-{tid}", str(body.get("account_no") or ""), bank, amount,
        str(body.get("content") or "")[:1000], str(body.get("transaction_time") or ""),
    )  # fmt: skip


def match_amount(amount: Decimal, outstanding: Decimal) -> tuple[str, Decimal]:
    """(trạng thái, phần phân bổ) = min(amount, outstanding); outstanding <= 0 -> khớp thừa, 0 phân bổ."""
    if outstanding <= 0:
        return MATCHED_OVER, Decimal(0)
    alloc = min(amount, outstanding)
    if amount == outstanding:
        return MATCHED_FULL, alloc
    return (MATCHED_SHORT if amount < outstanding else MATCHED_OVER), alloc


def accept_incoming(txn: BankTxn, seen_txn_ids: frozenset[str]) -> bool:
    """Bỏ giao dịch amount <= 0 (tiền ra) hoặc đã thấy txn_id."""
    return txn.amount > 0 and txn.txn_id not in seen_txn_ids
