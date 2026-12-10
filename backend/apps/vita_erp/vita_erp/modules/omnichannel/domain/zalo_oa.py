"""Zalo OA API v3: dựng/parse yêu cầu và phản hồi (thuần, không I/O, không import frappe).

Mã lỗi và đường dẫn theo tài liệu Zalo OA; chưa kiểm chứng với tài khoản Zalo thật (xem
`tests/parity/test_zalo_oa_contract.py` — hợp đồng kiểm bằng `responses`, không gọi mạng).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationError,
    IntegrationRateLimitedError,
    IntegrationRejectedError,
)

from .adapters import TEXT_MAX, ZALO, InboundMessage, SendResult

PROVIDER: Final = "zalo"
PATH_SEND_CS: Final = "/v3.0/oa/message/cs"
PATH_OA_INFO: Final = "/v2.0/oa/getoa"
PATH_RECENT_CHAT: Final = "/v2.0/oa/listrecentchat"
PATH_TOKEN: Final = "/v4/oa/access_token"  # noqa: S105  (đường dẫn, không phải mật khẩu)
USER_ID_RE: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
REFRESH_SKEW_SECONDS: Final = 300
POLL_PAGE_MAX: Final = 50

# error code (số âm) -> loại lỗi
_AUTH_CODES: Final = frozenset({-216, -124})
_RATE_CODES: Final = frozenset({-32})
SRC_USER_TO_OA: Final = 1  # `src` của listrecentchat: 1 = khách gửi tới OA, 0 = OA gửi đi


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str
    expires_at: int  # epoch giây

    def is_usable(self) -> bool:
        return bool(self.access_token)


def needs_refresh(tokens: TokenSet | None, now: int, skew: int = REFRESH_SKEW_SECONDS) -> bool:
    """Cần làm mới khi chưa có access token hoặc còn <= `skew` giây là hết hạn."""
    if tokens is None or not tokens.access_token:
        return True
    return tokens.expires_at - now <= skew


def build_refresh_form(app_id: str, refresh_token: str) -> dict[str, str]:
    if not app_id or not refresh_token:
        raise IntegrationRejectedError("Thiếu app_id hoặc refresh_token", provider=PROVIDER)
    return {"refresh_token": refresh_token, "app_id": app_id, "grant_type": "refresh_token"}


def refresh_headers(app_secret: str) -> dict[str, str]:
    return {"secret_key": app_secret, "Content-Type": "application/x-www-form-urlencoded"}


def _code(data: Mapping[str, Any]) -> int:
    raw = data.get("error")
    try:
        return int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        return -1


def raise_for_error(data: Any, *, correlation_id: str | None = None) -> None:
    """Phản hồi Zalo có `error != 0` -> lỗi phân loại (thông điệp từ `message`, đã che secret)."""
    if not isinstance(data, dict):
        raise IntegrationBadResponseError(
            "Phản hồi Zalo sai định dạng", provider=PROVIDER, correlation_id=correlation_id
        )
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    code = _code(obj)
    if code == 0:
        return
    text = str(obj.get("message") or obj.get("error_reason") or obj.get("error_name") or "")
    msg = f"Zalo lỗi {code}: {text}"[:200]
    cls: type[IntegrationError]
    if code in _AUTH_CODES:
        cls = IntegrationAuthError
    elif code in _RATE_CODES:
        cls = IntegrationRateLimitedError
    else:
        cls = IntegrationRejectedError
    raise cls(msg, provider=PROVIDER, correlation_id=correlation_id)


def is_token_error(exc: IntegrationError) -> bool:
    """Lỗi do access token sai/hết hạn: nên làm mới token rồi thử lại đúng một lần."""
    return isinstance(exc, IntegrationAuthError)


def parse_token_response(data: Any, now: int, *, correlation_id: str | None = None) -> TokenSet:
    """Phản hồi đổi/làm mới token: `access_token`, `refresh_token`, `expires_in` (chuỗi/số giây)."""
    if not isinstance(data, dict):
        raise IntegrationBadResponseError(
            "Phản hồi token Zalo sai định dạng", provider=PROVIDER, correlation_id=correlation_id
        )
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    if obj.get("error") not in (None, 0, "0"):
        code = _code(obj)
        text = str(obj.get("error_reason") or obj.get("error_name") or obj.get("message") or "")
        raise IntegrationAuthError(
            f"Zalo từ chối làm mới token ({code}): {text}"[:200],
            provider=PROVIDER,
            correlation_id=correlation_id,
        )
    access, refresh = str(obj.get("access_token") or ""), str(obj.get("refresh_token") or "")
    try:
        ttl = int(str(obj.get("expires_in") or "0"))
    except ValueError:
        ttl = 0
    if not access or not refresh or ttl <= 0:
        raise IntegrationBadResponseError(
            "Phản hồi token Zalo thiếu trường", provider=PROVIDER, correlation_id=correlation_id
        )
    return TokenSet(access, refresh, now + ttl)


def build_text_message(user_id: str, text: str) -> dict[str, Any]:
    """Body gửi tin tư vấn (CS) văn bản. Rỗng hoặc id sai -> IntegrationRejectedError."""
    body = text.strip()
    if not body or USER_ID_RE.match(user_id) is None:
        raise IntegrationRejectedError("Tin nhắn hoặc người nhận không hợp lệ", provider=PROVIDER)
    return {"recipient": {"user_id": user_id}, "message": {"text": body[:TEXT_MAX]}}


def parse_send_response(data: Any, *, correlation_id: str | None = None) -> SendResult:
    raise_for_error(data, correlation_id=correlation_id)
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    inner = obj.get("data")
    mid_raw: Any = (
        cast("dict[str, Any]", inner).get("message_id") if isinstance(inner, dict) else ""
    )
    mid = str(mid_raw or "")
    if not mid:
        raise IntegrationBadResponseError(
            "Zalo không trả message_id", provider=PROVIDER, correlation_id=correlation_id
        )
    return SendResult(True, external_id=mid)


def recent_chat_params(offset: int, count: int) -> dict[str, str]:
    return {
        "data": json.dumps(
            {"offset": max(0, offset), "count": max(1, min(count, POLL_PAGE_MAX))},
            separators=(",", ":"),
        )
    }


def parse_recent_chat(
    data: Any, *, app_id: str, since: int, correlation_id: str | None = None
) -> Sequence[InboundMessage]:
    """Tin KHÁCH gửi tới OA (src=1, text) có `time` (ms) > `since` (ms), cùng dạng InboundMessage
    với webhook (account_id = app_id) để `_persist` khử trùng theo `message_id`."""
    raise_for_error(data, correlation_id=correlation_id)
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    rows = obj.get("data")
    out: list[InboundMessage] = []
    if not isinstance(rows, list):
        return ()
    for raw in cast("list[Any]", rows):
        row: Any = raw
        if not isinstance(row, dict):
            continue
        r: dict[str, Any] = row  # pyright: ignore[reportUnknownVariableType]
        if r.get("src") != SRC_USER_TO_OA or str(r.get("type") or "text") != "text":
            continue
        mid, uid = str(r.get("message_id") or ""), str(r.get("from_id") or "")
        try:
            ts = int(r.get("time") or 0)
        except (TypeError, ValueError):
            ts = 0
        if not mid or not uid or ts <= since:
            continue
        out.append(
            InboundMessage(
                ZALO,
                app_id,
                uid,
                mid,
                str(r.get("message") or "")[:TEXT_MAX],
                ts,
                contact_name=str(r.get("from_display_name") or ""),
            )
        )
    return tuple(out)


def api_headers(access_token: str) -> dict[str, str]:
    """Zalo OA nhận access token ở header `access_token` (không phải Bearer)."""
    return {"access_token": access_token, "Content-Type": "application/json"}
