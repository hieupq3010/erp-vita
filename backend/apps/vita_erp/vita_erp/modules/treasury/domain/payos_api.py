"""PayOS REST: dựng body ký, parse phản hồi, quyết định ghi sổ (thuần, không I/O/frappe).

Mã lỗi/đường dẫn theo tài liệu PayOS; chưa kiểm chứng với tài khoản PayOS thật (hợp đồng kiểm bằng
`responses` trong `tests/parity/test_payos_contract.py`, không gọi mạng).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationRejectedError,
)

from .errors import SignatureError
from .payos import (
    DUPLICATE,
    IGNORED,
    MISMATCH,
    RECORD,
    LinkRequest,
    sign_create_link,
    verify_webhook_signature,
)

PROVIDER: Final = "payos"
PATH_PAYMENT_REQUESTS: Final = "/v2/payment-requests"
PATH_CONFIRM_WEBHOOK: Final = "/confirm-webhook"
OK_CODE: Final = "00"
# Mã nghiệp vụ trong body (HTTP vẫn 200) nghĩa là xác thực sai.
AUTH_ERROR_CODES: Final = frozenset({"101", "102", "401", "403"})
LINK_PENDING: Final = "PENDING"
LINK_PAID: Final = "PAID"
LINK_CANCELLED: Final = "CANCELLED"
LINK_EXPIRED: Final = "EXPIRED"
LINK_MISMATCH: Final = "MISMATCH"


@dataclass(frozen=True)
class PayLink:
    """Link thanh toán PayOS đã tạo (chữ ký phản hồi đã xác minh nếu PayOS có ký)."""

    order_code: int
    amount: int
    payment_link_id: str
    checkout_url: str
    qr_code: str
    status: str


@dataclass(frozen=True)
class LinkStatus:
    order_code: int
    status: str
    amount: int
    amount_paid: int
    transactions: int


def api_headers(client_id: str, api_key: str) -> dict[str, str]:
    return {"x-client-id": client_id, "x-api-key": api_key, "Content-Type": "application/json"}


def build_create_body(
    req: LinkRequest, return_url: str, cancel_url: str, checksum_key: str
) -> dict[str, Any]:
    """Body POST /v2/payment-requests; chữ ký HMAC-SHA256 trên 5 trường theo thứ tự khoá A-Z."""
    if req.amount <= 0 or not return_url or not cancel_url or not checksum_key:
        raise InvalidArgumentError("amount, returnUrl, cancelUrl, checksum key required")
    return {
        "orderCode": req.order_code,
        "amount": req.amount,
        "description": req.description,
        "items": [{"name": req.description or "Thanh toan", "quantity": 1, "price": req.amount}],
        "cancelUrl": cancel_url,
        "returnUrl": return_url,
        "expiredAt": req.expired_at,
        "signature": sign_create_link(
            req.amount, cancel_url, req.description, req.order_code, return_url, checksum_key
        ),
    }


def envelope(data: Any, correlation_id: str | None) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise IntegrationBadResponseError(
            "Phản hồi PayOS sai định dạng", provider=PROVIDER, correlation_id=correlation_id
        )
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    code = str(obj.get("code", ""))
    if code != OK_CODE:
        desc = str(obj.get("desc") or "")[:150]
        cls = IntegrationAuthError if code in AUTH_ERROR_CODES else IntegrationRejectedError
        raise cls(f"PayOS lỗi {code}: {desc}", provider=PROVIDER, correlation_id=correlation_id)
    if not isinstance(obj.get("data"), dict):
        raise IntegrationBadResponseError(
            "PayOS không trả data", provider=PROVIDER, correlation_id=correlation_id
        )
    return obj


def _check_response_signature(
    obj: Mapping[str, Any], checksum_key: str, correlation_id: str | None
) -> None:
    """Phản hồi có `signature` thì phải khớp (cùng quy tắc webhook); sai -> không tin dữ liệu."""
    sig = obj.get("signature")
    if sig is None:
        return
    try:
        verify_webhook_signature({"data": obj["data"], "signature": sig}, checksum_key)
    except SignatureError as e:
        raise IntegrationBadResponseError(
            "Chữ ký phản hồi PayOS không khớp", provider=PROVIDER, correlation_id=correlation_id
        ) from e


def parse_create_response(
    data: Any,
    checksum_key: str,
    *,
    expect_order_code: int,
    expect_amount: int,
    correlation_id: str | None = None,
) -> PayLink:
    obj = envelope(data, correlation_id)
    _check_response_signature(obj, checksum_key, correlation_id)
    d: dict[str, Any] = obj["data"]
    if d.get("orderCode") != expect_order_code or d.get("amount") != expect_amount:
        raise IntegrationBadResponseError(
            "PayOS trả orderCode/amount không khớp yêu cầu",
            provider=PROVIDER,
            correlation_id=correlation_id,
        )
    link_id, url = str(d.get("paymentLinkId") or ""), str(d.get("checkoutUrl") or "")
    if not link_id or not url.startswith("https://"):
        raise IntegrationBadResponseError(
            "PayOS thiếu paymentLinkId/checkoutUrl",
            provider=PROVIDER,
            correlation_id=correlation_id,
        )
    return PayLink(
        expect_order_code, expect_amount, link_id, url, str(d.get("qrCode") or ""),
        str(d.get("status") or LINK_PENDING),
    )  # fmt: skip


def parse_status_response(data: Any, *, correlation_id: str | None = None) -> LinkStatus:
    obj = envelope(data, correlation_id)
    d: dict[str, Any] = obj["data"]
    try:
        code = int(d["orderCode"])
        amount, paid = int(d.get("amount", 0)), int(d.get("amountPaid", 0))
    except (KeyError, TypeError, ValueError) as e:
        raise IntegrationBadResponseError(
            "PayOS trả dữ liệu trạng thái sai", provider=PROVIDER, correlation_id=correlation_id
        ) from e
    txs: Any = d.get("transactions")
    count = len(txs) if isinstance(txs, list) else 0  # pyright: ignore[reportUnknownArgumentType]
    return LinkStatus(code, str(d.get("status") or ""), amount, paid, count)


def decide_payment(
    *, link_status: str, link_paid_txn: str, txn: str, link_amount: Decimal, paid: Decimal
) -> str:
    """Quyết định ghi sổ cho giao dịch PayOS đã xác thực chữ ký (idempotency TRƯỚC khi ghi Sổ quỹ).

    Lệnh đã PAID hoặc đã ghi đúng `txn` -> DUPLICATE; lệnh hết PENDING -> IGNORED; số tiền khác
    lệnh -> MISMATCH (không ghi, chờ đối soát tay); còn lại -> RECORD.
    """
    if link_paid_txn == txn or link_status == LINK_PAID:
        return DUPLICATE
    if link_status != LINK_PENDING:
        return IGNORED
    if paid != link_amount:
        return MISMATCH
    return RECORD
