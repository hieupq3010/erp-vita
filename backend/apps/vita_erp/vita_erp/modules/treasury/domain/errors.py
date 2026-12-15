"""Mã lỗi riêng của mod_treasury (kế thừa VitaError để API chuyển HTTP đồng nhất)."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class InsufficientFundsError(VitaError):
    code = "ERR_TREASURY_INSUFFICIENT_FUNDS"
    http_status = 409


class VoucherStateError(VitaError):
    code = "ERR_TREASURY_STATE"
    http_status = 409


class SelfApprovalError(VitaError):
    code = "ERR_TREASURY_SELF_APPROVAL"
    http_status = 403


class AllocationError(VitaError):
    code = "ERR_TREASURY_ALLOCATION"
    http_status = 409


class SignatureError(VitaError):
    code = "ERR_TREASURY_BAD_SIGNATURE"
    http_status = 400


class WebhookRateLimitedError(VitaError):
    """Webhook guest vượt hạn mức theo IP: 429 + Retry-After (map_errors đặt header)."""

    code = "ERR_TREASURY_RATE_LIMITED"
    http_status = 429

    def __init__(
        self, message: str = "", *, retry_after: int = 1, correlation_id: str | None = None
    ) -> None:
        super().__init__(message, correlation_id=correlation_id)
        self.retry_after = max(1, int(retry_after))


class WebhookPayloadTooLargeError(VitaError):
    code = "ERR_TREASURY_PAYLOAD_TOO_LARGE"
    http_status = 413
