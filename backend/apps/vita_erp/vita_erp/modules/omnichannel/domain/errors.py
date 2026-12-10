"""Mã lỗi riêng của mod_omnichannel."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class SignatureError(VitaError):
    code = "ERR_OMNI_BAD_SIGNATURE"
    http_status = 403


class ChannelDisabledError(VitaError):
    code = "ERR_OMNI_CHANNEL_DISABLED"
    http_status = 403


class InboxStateError(VitaError):
    code = "ERR_OMNI_STATE"
    http_status = 409


class PayloadTooLargeError(VitaError):
    code = "ERR_OMNI_PAYLOAD_TOO_LARGE"
    http_status = 413


class WebchatForbiddenError(VitaError):
    code = "ERR_OMNI_WEBCHAT_FORBIDDEN"
    http_status = 403


class RateLimitedError(VitaError):
    """Vượt ngưỡng tần suất: 429 + header `Retry-After` (giây) do `map_errors`/after_request đặt."""

    code = "ERR_OMNI_RATE_LIMITED"
    http_status = 429

    def __init__(
        self, message: str = "", *, retry_after: int = 1, correlation_id: str | None = None
    ) -> None:
        super().__init__(message, correlation_id=correlation_id)
        self.retry_after = max(1, int(retry_after))
