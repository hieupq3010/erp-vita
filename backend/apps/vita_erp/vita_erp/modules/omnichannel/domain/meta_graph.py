"""Meta Graph API: dựng yêu cầu, parse phản hồi, phân loại lỗi (thuần, không I/O/frappe).

Mã lỗi theo tài liệu Graph API (error.code); chưa kiểm chứng với tài khoản Meta thật.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final, cast
from urllib.parse import urlsplit

from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationError,
    IntegrationRateLimitedError,
    IntegrationRejectedError,
    IntegrationUpstreamError,
)

from .adapters import FACEBOOK, TEXT_MAX, InboundMessage, SendResult

PROVIDER: Final = "meta"
ID_RE: Final = re.compile(r"^[0-9A-Za-z_.:-]{1,64}$")
VERSION_RE: Final = re.compile(r"^v\d{1,2}\.\d$")
AD_ACCOUNT_RE: Final = re.compile(r"^(act_)?\d{4,20}$")
DATE_PRESETS: Final = frozenset(
    {"today", "yesterday", "last_7d", "last_14d", "last_30d", "this_month", "last_month"}
)
INSIGHT_LEVELS: Final = frozenset({"account", "campaign", "adset", "ad"})
MAX_PAGES: Final = 5

_AUTH_CODES: Final = frozenset({190, 102})  # token hết hạn/vô hiệu, phiên đã hết
_RATE_CODES: Final = frozenset({4, 17, 32, 613})
_PERMISSION_CODES: Final = frozenset({10, 200, 299})
_TRANSIENT_CODES: Final = frozenset({1, 2})


def appsecret_proof(app_secret: str, access_token: str) -> str:
    """HMAC-SHA256(app_secret, access_token) dạng hex — Meta dùng để chặn token bị đánh cắp."""
    return hmac.new(app_secret.encode(), access_token.encode(), hashlib.sha256).hexdigest()


def check_version(version: str) -> str:
    if VERSION_RE.match(version) is None:
        raise IntegrationRejectedError("Phiên bản Graph API không hợp lệ", provider=PROVIDER)
    return version


def check_id(value: str, what: str = "id") -> str:
    if ID_RE.match(value) is None:
        raise IntegrationRejectedError(f"{what} không hợp lệ", provider=PROVIDER)
    return value


def auth_params(access_token: str, app_secret: str) -> dict[str, str]:
    return {
        "access_token": access_token,
        "appsecret_proof": appsecret_proof(app_secret, access_token),
    }


def raise_for_error(data: Any, *, status: int = 200, correlation_id: str | None = None) -> None:
    """`{"error": {...}}` -> lỗi phân loại. Không đọc `error.message` thô vào log: đã che secret."""
    if not isinstance(data, dict):
        raise IntegrationBadResponseError(
            "Phản hồi Meta sai định dạng", provider=PROVIDER, correlation_id=correlation_id
        )
    obj: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    err = obj.get("error")
    if err is None:
        return
    e: dict[str, Any] = err if isinstance(err, dict) else {}  # pyright: ignore[reportUnknownVariableType]
    try:
        code = int(e.get("code") or 0)
    except (TypeError, ValueError):
        code = 0
    msg = f"Meta lỗi {code}: {e.get('message') or ''!s}"[:200]
    ref = str(e.get("fbtrace_id") or "")
    if ref:
        msg += f" (fbtrace {ref[:32]})"
    cls: type[IntegrationError]
    if code in _AUTH_CODES or status == 401:
        cls = IntegrationAuthError
    elif code in _RATE_CODES:
        cls = IntegrationRateLimitedError
    elif code in _TRANSIENT_CODES:
        cls = IntegrationUpstreamError
    elif code in _PERMISSION_CODES:
        cls = IntegrationRejectedError
        msg += " [thiếu quyền]"
    else:
        cls = IntegrationRejectedError
    raise cls(msg, provider=PROVIDER, status=status, correlation_id=correlation_id)


def same_graph_next(next_url: str, base_url: str) -> str | None:
    """URL `paging.next` chỉ được theo nếu cùng origin với Graph đã cấu hình (chống SSRF)."""
    a, b = urlsplit(next_url), urlsplit(base_url)
    if a.scheme == b.scheme and a.netloc == b.netloc and a.scheme == "https":
        return next_url
    return None


def next_url_of(data: Mapping[str, Any]) -> str:
    paging: Any = data.get("paging")
    if isinstance(paging, dict):
        nxt: Any = cast("dict[str, Any]", paging).get("next")
        return str(nxt or "")
    return ""


def _items(data: Any) -> list[dict[str, Any]]:
    rows: Any = cast("dict[str, Any]", data).get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict)]  # pyright: ignore[reportUnknownVariableType]


def _s(v: Any) -> str:
    return "" if v is None else str(v)


# --- Posts / Comments / Inbox / Ads ---------------------------------------------------------------


@dataclass(frozen=True)
class FbPost:
    post_id: str
    message: str
    created_time: str
    permalink: str


@dataclass(frozen=True)
class FbComment:
    comment_id: str
    post_id: str
    from_id: str
    from_name: str
    message: str
    created_time: str


@dataclass(frozen=True)
class AdInsight:
    campaign_id: str
    campaign_name: str
    impressions: int
    clicks: int
    reach: int
    spend: Decimal  # tiền: Decimal, không float
    date_start: str
    date_stop: str


POST_FIELDS: Final = "id,message,created_time,permalink_url"
COMMENT_FIELDS: Final = "id,message,from{id,name},created_time"
CONVERSATION_FIELDS: Final = (
    "id,updated_time,participants,messages.limit(10){id,message,from,created_time}"
)
INSIGHT_FIELDS: Final = "campaign_id,campaign_name,impressions,clicks,reach,spend"


def parse_posts(data: Any) -> tuple[FbPost, ...]:
    return tuple(
        FbPost(
            _s(r.get("id")),
            _s(r.get("message"))[:TEXT_MAX],
            _s(r.get("created_time")),
            _s(r.get("permalink_url")),
        )
        for r in _items(data)
        if _s(r.get("id"))
    )


def parse_comments(data: Any, post_id: str) -> tuple[FbComment, ...]:
    out: list[FbComment] = []
    for r in _items(data):
        frm: Any = r.get("from")
        f: dict[str, Any] = frm if isinstance(frm, dict) else {}  # pyright: ignore[reportUnknownVariableType]
        cid = _s(r.get("id"))
        if not cid:
            continue
        out.append(
            FbComment(
                cid, post_id, _s(f.get("id")), _s(f.get("name")),
                _s(r.get("message"))[:TEXT_MAX], _s(r.get("created_time")),
            )
        )  # fmt: skip
    return tuple(out)


def comments_to_inbound(
    comments: Sequence[FbComment], page_id: str, since: int
) -> tuple[InboundMessage, ...]:
    """Bình luận của KHÁCH (không phải của chính Page) -> InboundMessage để vào hộp thư."""
    out: list[InboundMessage] = []
    for c in comments:
        ts = iso_to_epoch(c.created_time)
        if not c.from_id or c.from_id == page_id or ts <= since:
            continue
        out.append(
            InboundMessage(
                FACEBOOK, page_id, c.from_id, c.comment_id, c.message, ts,
                contact_name=c.from_name,
            )
        )  # fmt: skip
    return tuple(out)


def iso_to_epoch(text: str) -> int:
    """`2026-12-10T08:30:00+0000` -> epoch giây; sai định dạng -> 0."""
    from datetime import datetime

    if not text:
        return 0
    fixed = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text.replace("Z", "+00:00"))
    try:
        return int(datetime.fromisoformat(fixed).timestamp())
    except ValueError:
        return 0


def parse_conversations(data: Any, page_id: str, since: int) -> tuple[InboundMessage, ...]:
    """Inbox: tin KHÁCH gửi tới Page (người gửi khác Page) mới hơn `since` (epoch giây)."""
    out: list[InboundMessage] = []
    for conv in _items(data):
        msgs: Any = conv.get("messages")
        for m in _items(msgs):
            frm: Any = m.get("from")
            f: dict[str, Any] = frm if isinstance(frm, dict) else {}  # pyright: ignore[reportUnknownVariableType]
            uid, mid = _s(f.get("id")), _s(m.get("id"))
            ts = iso_to_epoch(_s(m.get("created_time")))
            if not uid or not mid or uid == page_id or ts <= since:
                continue
            out.append(
                InboundMessage(
                    FACEBOOK, page_id, uid, mid, _s(m.get("message"))[:TEXT_MAX], ts,
                    contact_name=_s(f.get("name")),
                )
            )  # fmt: skip
    return tuple(out)


def build_send_message(psid: str, text: str) -> dict[str, Any]:
    body = text.strip()
    if not body:
        raise IntegrationRejectedError("Tin nhắn rỗng", provider=PROVIDER)
    check_id(psid, "người nhận")
    return {
        "recipient": {"id": psid},
        "messaging_type": "RESPONSE",
        "message": {"text": body[:TEXT_MAX]},
    }


def parse_send_response(data: Any, *, correlation_id: str | None = None) -> SendResult:
    raise_for_error(data, correlation_id=correlation_id)
    mid = _s(data.get("message_id"))  # pyright: ignore[reportUnknownMemberType]
    if not mid:
        raise IntegrationBadResponseError(
            "Meta không trả message_id", provider=PROVIDER, correlation_id=correlation_id
        )
    return SendResult(True, external_id=mid)


def _int(v: Any) -> int:
    try:
        return int(_s(v) or 0)
    except ValueError:
        return 0


def _dec(v: Any) -> Decimal:
    try:
        d = Decimal(_s(v) or "0")
    except InvalidOperation:
        return Decimal(0)
    return d if d.is_finite() and d >= 0 else Decimal(0)


def parse_insights(data: Any) -> tuple[AdInsight, ...]:
    return tuple(
        AdInsight(
            _s(r.get("campaign_id")), _s(r.get("campaign_name")), _int(r.get("impressions")),
            _int(r.get("clicks")), _int(r.get("reach")), _dec(r.get("spend")),
            _s(r.get("date_start")), _s(r.get("date_stop")),
        )
        for r in _items(data)
    )  # fmt: skip


def check_insight_params(ad_account: str, date_preset: str, level: str) -> tuple[str, str, str]:
    if AD_ACCOUNT_RE.match(ad_account) is None:
        raise IntegrationRejectedError("Ad account không hợp lệ", provider=PROVIDER)
    if date_preset not in DATE_PRESETS or level not in INSIGHT_LEVELS:
        raise IntegrationRejectedError("Tham số insights không hợp lệ", provider=PROVIDER)
    act = ad_account if ad_account.startswith("act_") else f"act_{ad_account}"
    return act, date_preset, level
