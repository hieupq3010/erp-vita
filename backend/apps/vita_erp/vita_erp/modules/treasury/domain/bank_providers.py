"""Chuẩn hóa webhook SePay / Casso thành `BankTxn` (thuần stdlib, Decimal, không I/O).

- SePay: header `Authorization: Apikey <khóa>`; thân JSON {id, gateway, transactionDate, accountNumber,
  content, transferType in|out, transferAmount, ...}. Chỉ nhận tiền vào (`in`).
- Casso: ưu tiên chữ ký `X-Casso-Signature: t=<epoch>,v1=<hmac-sha512 hex>` trên `<t>.<JSON compact,
  khóa sắp xếp của data>`; tương thích bản cũ `secure-token: <khóa>`. Chỉ nhận amount > 0.
Xác thực xảy ra TRƯỚC khi ghi bất kỳ thứ gì; thiếu khóa cấu hình = từ chối.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from decimal import Decimal
from typing import Any, cast

from vita_erp.vita_core.errors import InvalidArgumentError

from .bank import BankTxn
from .errors import SignatureError

SEPAY = "SEPAY"
CASSO = "CASSO"
CASSO_TOLERANCE_SECONDS = 300


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def verify_sepay(authorization: str | None, api_key: str) -> None:
    if not api_key or not authorization:
        raise SignatureError("missing api key")
    scheme, _, token = authorization.strip().partition(" ")
    if scheme.lower() != "apikey" or not token.strip() or not _eq(token.strip(), api_key):
        raise SignatureError("invalid api key")


def _sorted(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _sorted(v) for k, v in sorted(cast("dict[str, Any]", obj).items())}
    if isinstance(obj, list):
        return [_sorted(v) for v in cast("list[Any]", obj)]
    return obj


def casso_sign(timestamp: str, data: Any, secret: str) -> str:
    body = json.dumps(_sorted(data), separators=(",", ":"), ensure_ascii=False)
    msg = f"{timestamp}.{body}"
    return hmac.new(secret.encode("utf-8"), msg.encode("utf-8"), hashlib.sha512).hexdigest()


def verify_casso(
    raw_body: bytes, signature: str | None, secure_token: str | None, secret: str, now_epoch: int
) -> None:
    if not secret:
        raise SignatureError("missing secret")
    if signature:
        parts: dict[str, str] = {}
        for chunk in signature.split(","):
            key, _, value = chunk.strip().partition("=")
            parts[key] = value
        t, v1 = parts.get("t", ""), parts.get("v1", "")
        if not t.isdigit() or not v1:
            raise SignatureError("bad signature header")
        if abs(now_epoch - int(t)) > CASSO_TOLERANCE_SECONDS:
            raise SignatureError("signature expired")
        try:
            data = json.loads(raw_body.decode("utf-8")).get("data")
        except (ValueError, UnicodeDecodeError, AttributeError) as e:
            raise InvalidArgumentError("bad json") from e
        if not _eq(casso_sign(t, data, secret).lower(), v1.lower()):
            raise SignatureError("invalid signature")
        return
    if secure_token and _eq(secure_token.strip(), secret):
        return
    raise SignatureError("missing signature")


def _loads(raw_body: bytes) -> dict[str, Any]:
    try:
        obj: Any = json.loads(raw_body, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError) as e:
        raise InvalidArgumentError("bad json") from e
    if not isinstance(obj, dict):
        raise InvalidArgumentError("bad body")
    return cast("dict[str, Any]", obj)


def _amount(v: Any) -> Decimal:
    try:
        d = Decimal(str(v))
    except ArithmeticError as e:
        raise InvalidArgumentError("bad amount") from e
    if not d.is_finite():
        raise InvalidArgumentError("bad amount")
    return d


def parse_sepay(raw_body: bytes) -> tuple[BankTxn, ...]:
    """Giao dịch tiền vào; tiền ra (`out`) hoặc số tiền <= 0 bị bỏ."""
    b = _loads(raw_body)
    tid = str(b.get("id") or "").strip()
    if not tid:
        raise InvalidArgumentError("id required")
    if str(b.get("transferType") or "").lower() != "in":
        return ()
    amount = _amount(b.get("transferAmount"))
    if amount <= 0:
        return ()
    content = str(b.get("content") or b.get("description") or "")[:1000]
    bank = str(b.get("gateway") or "sepay").lower()
    return (
        BankTxn(
            f"sepay-{tid}", str(b.get("accountNumber") or ""), bank, amount, content,
            str(b.get("transactionDate") or ""),
        ),
    )  # fmt: skip


def parse_casso(raw_body: bytes) -> tuple[BankTxn, ...]:
    """`data` là một giao dịch (v2) hoặc danh sách (bản cũ). Chỉ amount > 0."""
    body = _loads(raw_body)
    data: Any = body.get("data")
    items = cast("list[Any]", data) if isinstance(data, list) else [data]
    out: list[BankTxn] = []
    for it in items:
        if not isinstance(it, dict):
            raise InvalidArgumentError("bad data")
        d = cast("dict[str, Any]", it)
        tid = str(d.get("id") or d.get("tid") or d.get("reference") or "").strip()
        if not tid:
            raise InvalidArgumentError("transaction id required")
        amount = _amount(d.get("amount"))
        if amount <= 0:
            continue
        out.append(
            BankTxn(
                f"casso-{tid}",
                str(d.get("accountNumber") or d.get("subAccId") or ""),
                str(d.get("bankAbbreviation") or d.get("bankName") or "casso").lower(),
                amount,
                str(d.get("description") or "")[:1000],
                str(d.get("transactionDateTime") or d.get("when") or ""),
            )
        )
    return tuple(out)
