"""Mã lỗi riêng của mod_portal_miniapp."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class InvalidTokenError(VitaError):
    code = "ERR_PORTAL_TOKEN"
    http_status = 401


class ScopeDeniedError(VitaError):
    code = "ERR_PORTAL_SCOPE_DENIED"
    http_status = 403


class RateLimitedError(VitaError):
    code = "ERR_PORTAL_RATE_LIMITED"
    http_status = 429


class ZaloAuthUnavailableError(VitaError):
    code = "ERR_PORTAL_ZALO_UNAVAILABLE"
    http_status = 503
