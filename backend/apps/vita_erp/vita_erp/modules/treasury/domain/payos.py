"""Cổng PayOS: ký/verify HMAC-SHA256, idempotency webhook, Adapter + Mock, redact log.

Không gọi mạng thật ở đây: `PayOSAdapter` là Protocol; bản thật (HTTP) nằm ở services, secret chỉ
đọc từ ENV. `MockPayOS` dùng cho test/CI.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from vita_erp.vita_core.errors import InvalidArgumentError

from .errors import SignatureError

IGNORED = "IGNORED"
RECORD = "RECORD"
DUPLICATE = "DUPLICATE"
MISMATCH = "MISMATCH"  # webhook hợp lệ nhưng số tiền khác lệnh thanh toán: không ghi sổ
MAX_ORDER_CODE = 10**13
DESCRIPTION_MAX = 25
_SECRET_KEYS = re.compile(
    r"(api[-_]?key|checksum|signature|secret|token|password|authorization)", re.I
)
_LONG_DIGITS = re.compile(r"\d{9,}")


def _scalar(value: Any) -> str:
    if value is None or value in ("undefined", "null"):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _sort_dicts(value: Any) -> Any:
    if isinstance(value, dict):
        d: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
        return {k: _sort_dicts(d[k]) for k in sorted(d)}
    if isinstance(value, list):
        lst: list[Any] = value  # pyright: ignore[reportUnknownVariableType]
        return [_sort_dicts(x) for x in lst]
    return value


def canonical_data(data: Mapping[str, Any]) -> str:
    """Nối `k=v` bằng '&', khóa sắp A-Z; list -> JSON gọn (mỗi dict sắp khóa, không escape unicode)."""
    parts: list[str] = []
    for k in sorted(data):
        v = data[k]
        if isinstance(v, list):
            text = json.dumps(_sort_dicts(v), separators=(",", ":"), ensure_ascii=False)
        else:
            text = _scalar(v)
        parts.append(f"{k}={text}")
    return "&".join(parts)


def hmac_hex(key: str, message: str) -> str:
    return hmac.new(key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def sign_webhook_data(data: Mapping[str, Any], checksum_key: str) -> str:
    return hmac_hex(checksum_key, canonical_data(data))


def verify_webhook_signature(body: Mapping[str, Any], checksum_key: str) -> None:
    """Sai/thiếu chữ ký -> SignatureError (HTTP 400). So sánh hằng thời gian."""
    sig = body.get("signature")
    data = body.get("data")
    if not checksum_key or not isinstance(sig, str) or not isinstance(data, dict):
        raise SignatureError("missing signature")
    expected = sign_webhook_data(data, checksum_key)  # pyright: ignore[reportUnknownArgumentType]
    if not hmac.compare_digest(expected.encode("ascii"), sig.strip().lower().encode("utf-8")):
        raise SignatureError("invalid signature")


def sign_create_link(
    amount: int, cancel_url: str, description: str, order_code: int, return_url: str, key: str
) -> str:
    msg = (
        f"amount={amount}&cancelUrl={cancel_url}&description={description}"
        f"&orderCode={order_code}&returnUrl={return_url}"
    )
    return hmac_hex(key, msg)


@dataclass(frozen=True)
class LinkRequest:
    amount: int
    description: str
    order_code: int
    expired_at: int


def build_link_request(
    grand_total: Decimal,
    advance_paid: Decimal,
    pay_code: str,
    doc_name: str,
    now_ms: int,
    expire_minutes: int = 1440,
    exists: Callable[[int], bool] = lambda _c: False,
) -> LinkRequest:
    """amount = round(grand_total - advance_paid) nguyên VND > 0; orderCode = epoch_ms % 10^13 không trùng."""
    amount = int((grand_total - advance_paid).quantize(Decimal(1)))
    if amount <= 0:
        raise InvalidArgumentError("amount must be > 0")
    order_code = now_ms % MAX_ORDER_CODE
    while exists(order_code):
        order_code = (order_code + 1) % MAX_ORDER_CODE
    return LinkRequest(
        amount, (pay_code or doc_name)[:DESCRIPTION_MAX], order_code,
        now_ms // 1000 + expire_minutes * 60,
    )  # fmt: skip


def txn_id(data: Mapping[str, Any]) -> str:
    ref = data.get("reference") or data.get("paymentLinkId") or ""
    return f"payos-{ref}-{data.get('orderCode')}"


@dataclass(frozen=True)
class WebhookResult:
    action: str
    txn: str = ""
    order_code: int | None = None
    amount: Decimal = Decimal(0)


def process_webhook(
    body: Mapping[str, Any],
    checksum_key: str,
    known_order_codes: frozenset[int],
    seen_txns: frozenset[str],
    link_amounts: Mapping[int, Decimal] | None = None,
) -> WebhookResult:
    """Verify chữ ký TRƯỚC mọi thứ. Chỉ `code == "00"` + orderCode có thật mới ghi; lặp -> DUPLICATE.

    `link_amounts` (orderCode -> số tiền của lệnh): nếu có, số tiền webhook khác lệnh -> MISMATCH."""
    verify_webhook_signature(body, checksum_key)
    data: dict[str, Any] = body["data"]
    raw_code = data.get("orderCode")
    order_code = raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else None
    if body.get("code") != "00" or order_code is None or order_code not in known_order_codes:
        return WebhookResult(IGNORED)
    txn = txn_id(data)
    if txn in seen_txns:
        return WebhookResult(DUPLICATE, txn, order_code)
    amount = Decimal(str(data.get("amount", 0)))
    if amount <= 0:
        return WebhookResult(IGNORED)
    if link_amounts is not None and link_amounts.get(order_code) != amount:
        return WebhookResult(MISMATCH, txn, order_code, amount)
    return WebhookResult(RECORD, txn, order_code, amount)


class PayOSAdapter(Protocol):
    def create_payment_link(self, req: LinkRequest) -> Mapping[str, str]: ...

    def confirm_webhook(self, url: str) -> bool: ...


@dataclass
class MockPayOS:
    """Bản giả offline: không mạng, tạo link tất định."""

    links: dict[int, LinkRequest] = field(default_factory=lambda: dict[int, LinkRequest]())
    confirmed: list[str] = field(default_factory=lambda: list[str]())

    def create_payment_link(self, req: LinkRequest) -> Mapping[str, str]:
        self.links[req.order_code] = req
        return {
            "paymentLinkId": f"mock-{req.order_code}",
            "checkoutUrl": f"https://pay.mock.invalid/{req.order_code}",
            "qrCode": f"mock-qr-{req.order_code}",
        }

    def confirm_webhook(self, url: str) -> bool:
        self.confirmed.append(url)
        return True


def redact(value: Any) -> Any:
    """Che secret/chữ ký/token và số tài khoản dài trước khi ghi log."""
    if isinstance(value, dict):
        d: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
        return {k: "***" if _SECRET_KEYS.search(str(k)) else redact(v) for k, v in d.items()}
    if isinstance(value, list):
        lst: list[Any] = value  # pyright: ignore[reportUnknownVariableType]
        return [redact(v) for v in lst]
    if isinstance(value, str):
        return _LONG_DIGITS.sub(lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], value)
    return value
