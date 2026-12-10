"""Xác minh danh tính Zalo trước khi cấp token Mini App: KHÔNG BAO GIỜ tin `zalo_id` do client gửi.

Client chỉ gửi `zalo_access_token` (hoặc `oauth_code` + `code_verifier` của PKCE). Máy chủ nhờ adapter
(Port `ZaloMiniAppAuthAdapter`) hỏi Zalo Open API (kèm `appsecret_proof` = HMAC-SHA256(app_secret,
access_token) do MÁY CHỦ tính) để lấy `zalo_id` tin cậy. Không có danh tính đã xác minh thì không cấp
token (bất biến chứng minh ở formal/z3_parity_verify.py, P3i-P3k).

Hàm thuần, không import frappe. Adapter HTTP thật (httpx, timeout, retry) do tầng services nạp theo cấu hình.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .errors import InvalidTokenError, ZaloAuthUnavailableError
from .gateway import AUD_MINIAPP_CUSTOMER

AUDIENCE = AUD_MINIAPP_CUSTOMER
ZALO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PKCE_VERIFIER_RE = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
ACCESS_TOKEN_MAX = 2048
OAUTH_CODE_MAX = 512
TOKEN_TTL_SECONDS = 900  # token nội bộ ngắn hạn (15 phút); client xin lại bằng token Zalo còn hạn


@dataclass(frozen=True)
class ZaloIdentity:
    """Danh tính do Zalo xác nhận (không phải dữ liệu client gửi)."""

    zalo_id: str
    name: str = ""
    phone_verified: bool = False


@runtime_checkable
class ZaloMiniAppAuthAdapter(Protocol):
    """Port tới Zalo Open API. Trả None nếu Zalo từ chối token/code; ném ZaloAuthUnavailableError nếu chưa
    cấu hình/Zalo không trả lời (fail-closed: không bao giờ suy ra danh tính khi lỗi)."""

    def verify_access_token(self, access_token: str) -> ZaloIdentity | None: ...

    def exchange_oauth_code(self, code: str, code_verifier: str) -> ZaloIdentity | None: ...


class NullZaloAuthAdapter:
    """Mặc định khi site chưa cấu hình adapter: đóng hẳn (503), không cấp token nào."""

    def verify_access_token(self, access_token: str) -> ZaloIdentity | None:
        raise ZaloAuthUnavailableError("Chưa cấu hình xác minh Zalo Mini App")

    def exchange_oauth_code(self, code: str, code_verifier: str) -> ZaloIdentity | None:
        raise ZaloAuthUnavailableError("Chưa cấu hình xác minh Zalo Mini App")


class FakeZaloAuthAdapter:
    """Chạy offline cho test: tra bảng token/code -> danh tính; còn lại bị từ chối."""

    def __init__(
        self,
        tokens: Mapping[str, ZaloIdentity] | None = None,
        codes: Mapping[tuple[str, str], ZaloIdentity] | None = None,
    ) -> None:
        self._tokens = dict(tokens or {})
        self._codes = dict(codes or {})
        self.calls: list[tuple[str, ...]] = []

    def verify_access_token(self, access_token: str) -> ZaloIdentity | None:
        self.calls.append(("token", access_token))
        return self._tokens.get(access_token)

    def exchange_oauth_code(self, code: str, code_verifier: str) -> ZaloIdentity | None:
        self.calls.append(("code", code, code_verifier))
        return self._codes.get((code, code_verifier))


def may_issue_token(identity: ZaloIdentity | None) -> bool:
    """Cổng cấp token duy nhất: chỉ khi adapter trả danh tính có `zalo_id` hợp lệ."""
    return identity is not None and ZALO_ID_RE.match(identity.zalo_id) is not None


def authenticate(
    adapter: ZaloMiniAppAuthAdapter,
    *,
    zalo_access_token: str = "",
    oauth_code: str = "",
    code_verifier: str = "",
) -> ZaloIdentity:
    """Danh tính đã xác minh từ token Zalo hoặc (code + verifier); mọi trường hợp khác -> InvalidTokenError.

    Đúng MỘT cách xác thực mỗi lần gọi. Không có tham số nào là `zalo_id`: id chỉ đến từ adapter.
    """
    token, code, verifier = zalo_access_token.strip(), oauth_code.strip(), code_verifier.strip()
    if token and (code or verifier):
        raise InvalidTokenError("Chỉ dùng một cách xác thực Zalo")
    identity: ZaloIdentity | None
    if token:
        if len(token) > ACCESS_TOKEN_MAX:
            raise InvalidTokenError("Token Zalo không hợp lệ")
        identity = adapter.verify_access_token(token)
    elif code and verifier:
        if len(code) > OAUTH_CODE_MAX or PKCE_VERIFIER_RE.match(verifier) is None:
            raise InvalidTokenError("Mã xác thực Zalo không hợp lệ")
        identity = adapter.exchange_oauth_code(code, verifier)
    else:
        raise InvalidTokenError("Thiếu token Zalo")
    if identity is None or not may_issue_token(identity):
        raise InvalidTokenError("Xác thực Zalo thất bại")
    return identity


def token_subject(identity: ZaloIdentity) -> str:
    return f"zalo:{identity.zalo_id}"
