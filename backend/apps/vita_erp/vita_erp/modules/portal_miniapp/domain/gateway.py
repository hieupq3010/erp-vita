"""Mini App Gateway: token riêng ký HMAC (hết hạn, scope), whitelist, rate-limit, appsecret_proof.

`is_allowed(token_scope, doctype, action)` là cổng DUY NHẤT: mặc định từ chối. Token portal KHÔNG
bao giờ dùng được cho API nội bộ (`can_use_internal_api`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from .errors import InvalidTokenError, RateLimitedError, ScopeDeniedError

PORTAL_KIND = "portal"
AUD_MINIAPP_CUSTOMER = (
    "miniapp_customer"  # audience duy nhất của token Mini App (JWT-like, ký HMAC)
)
SCOPE_KB = "kb:read"
SCOPE_CUSTOMER = "miniapp:customer"

# scope -> {DocType: hành động được phép}. Ngoài bảng này: từ chối.
WHITELIST: Mapping[str, Mapping[str, frozenset[str]]] = {
    SCOPE_KB: {"Vita KB Article": frozenset({"read", "list"})},
    SCOPE_CUSTOMER: {
        "Vita Portal Catalog Item": frozenset({"read", "list"}),
        "Vita Portal Order": frozenset({"create", "read", "list"}),
    },
}


def is_allowed(token_scope: Collection[str], doctype: str, action: str) -> bool:
    """Cổng duy nhất, mặc định từ chối: chỉ đúng khi một scope của token whitelist (doctype, action)."""
    if isinstance(token_scope, str) or not isinstance(doctype, str) or not isinstance(action, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        return False
    for scope in token_scope:
        allowed = WHITELIST.get(scope)
        if allowed is not None and action in allowed.get(doctype, frozenset()):
            return True
    return False


def require_allowed(token_scope: Collection[str], doctype: str, action: str) -> None:
    if not is_allowed(token_scope, doctype, action):
        raise ScopeDeniedError(f"Token không được phép {action} {doctype}")


def can_use_internal_api(token_kind: str) -> bool:
    """Token portal/miniapp không bao giờ được dùng cho API nội bộ (chỉ phiên nhân viên)."""
    return token_kind == "staff_session"


@dataclass(frozen=True)
class TokenClaims:
    subject: str
    scope: tuple[str, ...]
    expires_at: int
    kind: str = PORTAL_KIND
    audience: str = AUD_MINIAPP_CUSTOMER


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _mac(secret: str, payload: str) -> str:
    return _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())


def sign_token(
    secret: str,
    subject: str,
    scope: Collection[str],
    now: int,
    ttl: int,
    audience: str = AUD_MINIAPP_CUSTOMER,
) -> str:
    if not secret or ttl <= 0 or not audience:
        raise InvalidTokenError("Thiếu secret/audience hoặc ttl không hợp lệ")
    body = {
        "sub": subject,
        "scp": sorted(set(scope)),
        "exp": now + ttl,
        "iat": now,
        "knd": PORTAL_KIND,
        "aud": audience,
    }
    payload = _b64(json.dumps(body, separators=(",", ":"), sort_keys=True).encode())
    return f"{payload}.{_mac(secret, payload)}"


def verify_token(
    secret: str, token: str, now: int, audience: str = AUD_MINIAPP_CUSTOMER
) -> TokenClaims:
    """Sai chữ ký/định dạng/hết hạn/audience/không phải token portal -> InvalidTokenError."""
    if not secret or not isinstance(token, str) or token.count(".") != 1:  # pyright: ignore[reportUnnecessaryIsInstance]
        raise InvalidTokenError("Token không hợp lệ")
    payload, sig = token.split(".")
    if not hmac.compare_digest(_mac(secret, payload).encode(), sig.encode()):
        raise InvalidTokenError("Chữ ký token sai")
    try:
        data: Any = json.loads(_unb64(payload))
    except ValueError as e:
        raise InvalidTokenError("Token hỏng") from e
    if not isinstance(data, dict):
        raise InvalidTokenError("Token hỏng")
    exp, scp, sub, kind = data.get("exp"), data.get("scp"), data.get("sub"), data.get("knd")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    aud = data.get("aud")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if kind != PORTAL_KIND or not isinstance(exp, int) or not isinstance(sub, str):
        raise InvalidTokenError("Token không phải token portal")
    if not isinstance(aud, str) or not hmac.compare_digest(aud.encode(), audience.encode()):
        raise InvalidTokenError("Sai audience token")
    if not isinstance(scp, list) or not all(isinstance(s, str) for s in scp):  # pyright: ignore[reportUnknownVariableType]
        raise InvalidTokenError("Scope token hỏng")
    if now >= exp:
        raise InvalidTokenError("Token đã hết hạn")
    return TokenClaims(sub, tuple(scp), exp, PORTAL_KIND, aud)  # pyright: ignore[reportUnknownArgumentType]


def sliding_allow(
    timestamps: Collection[int], now: int, limit: int, window: int
) -> tuple[bool, tuple[int, ...]]:
    """Cửa sổ trượt thuần: trả (được phép?, danh sách mốc mới). Bị chặn thì không ghi thêm mốc."""
    kept = tuple(t for t in timestamps if now - t < window)
    if len(kept) >= limit:
        return False, kept
    return True, (*kept, now)


class RateLimiter:
    def __init__(self, limit: int, window: int) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, tuple[int, ...]] = {}

    def check(self, key: str, now: int) -> bool:
        ok, nxt = sliding_allow(self._hits.get(key, ()), now, self.limit, self.window)
        self._hits[key] = nxt
        return ok

    def enforce(self, key: str, now: int) -> None:
        if not self.check(key, now):
            raise RateLimitedError("Quá nhiều yêu cầu")


def appsecret_proof(app_secret: str, access_token: str) -> str:
    """Zalo Graph: appsecret_proof = HMAC-SHA256(app_secret, access_token) hex."""
    return hmac.new(app_secret.encode(), access_token.encode(), hashlib.sha256).hexdigest()


def verify_appsecret_proof(app_secret: str, access_token: str, proof: str | None) -> bool:
    """Thiếu secret thì Mini App đóng (fail-closed)."""
    if not app_secret or not access_token or not proof:
        return False
    return hmac.compare_digest(appsecret_proof(app_secret, access_token).encode(), proof.encode())


def may_link_zalo_identity(phone_verified_by_zalo: bool) -> bool:
    """Chỉ nối Zalo ID <-> Customer khi SĐT do Zalo xác nhận (chống xem đơn người khác)."""
    return phone_verified_by_zalo is True
