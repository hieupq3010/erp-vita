"""Channel Adapter: Protocol tách biệt từng kênh + MockAdapter chạy offline.

Adapter thật (HTTP) nằm ở services; ở đây chỉ phần thuần: verify chữ ký, parse payload, và cổng
bật/tắt kênh (`enabled_channels`): kênh tắt từ chối nhận/poll.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .errors import ChannelDisabledError, SignatureError
from .security import (
    verify_bearer,
    verify_meta_signature,
    verify_zalo_signature,
)

ZALO = "zalo"
FACEBOOK = "facebook"
FB_ADS = "fb_ads"
WEBCHAT = "webchat"
TELEPHONY = "telephony"
CHANNELS: tuple[str, ...] = (ZALO, FACEBOOK, FB_ADS, WEBCHAT, TELEPHONY)
WEBCHAT_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,40}$")
TEXT_MAX = 2000


@dataclass(frozen=True)
class InboundMessage:
    channel: str
    account_id: str
    external_user_id: str
    message_id: str
    text: str
    timestamp: int = 0
    contact_name: str = ""
    phone: str = ""
    referral_code: str = ""
    ad_id: str = ""


@dataclass(frozen=True)
class SendResult:
    ok: bool
    external_id: str = ""
    error: str = ""


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _int(v: Any) -> int:
    try:
        return int(_s(v) or 0)
    except ValueError:
        return 0


def _obj(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def _list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []  # pyright: ignore[reportUnknownVariableType]


@runtime_checkable
class ChannelAdapter(Protocol):
    channel: str

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool: ...
    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]: ...
    def poll(self, since: int) -> Sequence[InboundMessage]: ...
    def send(self, external_user_id: str, text: str) -> SendResult: ...


def _header(headers: Mapping[str, str], name: str) -> str | None:
    low = name.lower()
    for k, v in headers.items():
        if k.lower() == low:
            return v
    return None


def _json_obj(raw: bytes) -> dict[str, Any]:
    try:
        return _obj(json.loads(raw))
    except (ValueError, UnicodeDecodeError):
        return {}


class ZaloAdapter:
    channel = ZALO

    def __init__(self, *, app_id: str, oa_secret: str) -> None:
        self._app_id = app_id
        self._secret = oa_secret

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return verify_zalo_signature(
            app_id=self._app_id,
            oa_secret=self._secret,
            raw_body=raw_body,
            header=_header(headers, "X-ZEvent-Signature"),
        )

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        d = _json_obj(raw_body)
        event = _s(d.get("event_name"))
        if event.startswith("oa_"):  # tin do OA gửi: bỏ
            return ()
        sender, msg = _obj(d.get("sender")), _obj(d.get("message"))
        uid, mid = _s(sender.get("id")), _s(msg.get("msg_id"))
        if not uid or not mid:
            return ()
        text = _s(msg.get("text"))
        phone = ""
        if event == "user_submit_info":
            phone = _s(_obj(d.get("info")).get("phone"))
            text = "[Khách gửi thông tin]"
        return (
            InboundMessage(
                ZALO,
                _s(d.get("app_id")),
                uid,
                mid,
                text[:TEXT_MAX],
                _int(d.get("timestamp")),
                phone=phone,
            ),
        )

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return ()  # poll thật: services (listrecentchat)

    def send(self, external_user_id: str, text: str) -> SendResult:
        return SendResult(False, error="not-configured")


class MetaAdapter:
    """Facebook Messenger/Page (object `page`/`instagram`)."""

    channel = FACEBOOK

    def __init__(self, *, app_secret: str) -> None:
        self._secret = app_secret

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return verify_meta_signature(
            app_secret=self._secret,
            raw_body=raw_body,
            header=_header(headers, "X-Hub-Signature-256"),
        )

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        d = _json_obj(raw_body)
        out: list[InboundMessage] = []
        for entry_raw in _list(d.get("entry")):
            entry = _obj(entry_raw)
            for ev_raw in _list(entry.get("messaging")):
                ev = _obj(ev_raw)
                msg, sender = _obj(ev.get("message")), _obj(ev.get("sender"))
                if not msg or msg.get("is_echo"):
                    continue
                mid, uid = _s(msg.get("mid")), _s(sender.get("id"))
                if not mid or not uid:
                    continue
                ref = _obj(msg.get("referral") or ev.get("referral"))
                out.append(
                    InboundMessage(
                        FACEBOOK,
                        _s(entry.get("id")),
                        uid,
                        mid,
                        _s(msg.get("text"))[:TEXT_MAX],
                        _int(ev.get("timestamp")),
                        ad_id=_s(ref.get("ad_id")),
                    )
                )
            out.extend(self._comments(entry))
        return tuple(out)

    @staticmethod
    def _comments(entry: dict[str, Any]) -> list[InboundMessage]:
        """Webhook `feed`: bình luận mới của khách trên bài của Page (bỏ bình luận của chính Page)."""
        page_id = _s(entry.get("id"))
        found: list[InboundMessage] = []
        for ch_raw in _list(entry.get("changes")):
            ch = _obj(ch_raw)
            val = _obj(ch.get("value"))
            if (
                ch.get("field") != "feed"
                or val.get("item") != "comment"
                or val.get("verb") != "add"
            ):
                continue
            cid, uid = _s(val.get("comment_id")), _s(_obj(val.get("from")).get("id"))
            if not cid or not uid or uid == page_id:
                continue
            found.append(
                InboundMessage(
                    FACEBOOK, page_id, uid, cid, _s(val.get("message"))[:TEXT_MAX],
                    _int(val.get("created_time")), contact_name=_s(_obj(val.get("from")).get("name")),
                )
            )  # fmt: skip
        return found

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return ()

    def send(self, external_user_id: str, text: str) -> SendResult:
        return SendResult(False, error="not-configured")


class WebchatAdapter:
    """Webchat: không có chữ ký; token phiên là bí mật của khách (regex + rate limit ở API)."""

    channel = WEBCHAT

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return bool(WEBCHAT_TOKEN.match(_s(_json_obj(raw_body).get("token"))))

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        d = _json_obj(raw_body)
        tok, mid = _s(d.get("token")), _s(d.get("message_id"))
        if not WEBCHAT_TOKEN.match(tok) or not mid:
            return ()
        return (
            InboundMessage(
                WEBCHAT,
                "web",
                "w:" + tok,
                mid,
                _s(d.get("text"))[:TEXT_MAX],
                _int(d.get("timestamp")),
            ),
        )

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return ()

    def send(self, external_user_id: str, text: str) -> SendResult:
        return SendResult(True, external_id="web-out")


class TelephonyAdapter:
    """Webhook CPaaS `call_ended`, chuẩn hoá thành InboundMessage (id = call_id)."""

    channel = TELEPHONY

    def __init__(self, *, webhook_token: str) -> None:
        self._token = webhook_token

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return verify_bearer(expected_token=self._token, header=_header(headers, "Authorization"))

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        d = _json_obj(raw_body)
        cid = _s(d.get("call_id"))
        inbound = _s(d.get("direction")) == "in"
        peer = _s(d.get("from")) if inbound else _s(d.get("to"))
        if not cid or not peer:
            return ()
        label = "vào" if inbound else "ra"
        text = f"[Cuộc gọi {label}] {_int(d.get('duration'))}s"
        return (
            InboundMessage(
                TELEPHONY, "hotline", peer, cid, text, _int(d.get("started_at")), phone=peer
            ),
        )

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return ()

    def send(self, external_user_id: str, text: str) -> SendResult:
        return SendResult(False, error="unsupported")


class MockAdapter:
    """Chạy offline cho test: xác thực Bearer nếu `signed`; ghi lại tin gửi ra."""

    def __init__(
        self,
        channel: str = ZALO,
        *,
        signed: bool = True,
        token: str = "mock-token",
    ) -> None:
        self.channel = channel
        self._signed = signed
        self._token = token
        self.sent: list[tuple[str, str]] = []
        self.queue: list[InboundMessage] = []

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        if not self._signed:
            return True
        return verify_bearer(expected_token=self._token, header=_header(headers, "Authorization"))

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        d = _json_obj(raw_body)
        mid, uid = _s(d.get("id")), _s(d.get("user"))
        if not mid or not uid:
            return ()
        return (
            InboundMessage(
                self.channel,
                "mock",
                uid,
                mid,
                _s(d.get("text"))[:TEXT_MAX],
                _int(d.get("ts")),
                phone=_s(d.get("phone")),
            ),
        )

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return tuple(m for m in self.queue if m.timestamp > since)

    def send(self, external_user_id: str, text: str) -> SendResult:
        self.sent.append((external_user_id, text))
        return SendResult(True, external_id=f"mock-{len(self.sent)}")


def ensure_enabled(channel: str, enabled_channels: Collection[str]) -> None:
    if channel not in enabled_channels:
        raise ChannelDisabledError(f"Kênh {channel} đang tắt")


def receive_webhook(
    adapter: ChannelAdapter,
    headers: Mapping[str, str],
    raw_body: bytes,
    enabled_channels: Collection[str],
) -> Sequence[InboundMessage]:
    """Kênh tắt -> ChannelDisabledError; chữ ký sai -> SignatureError; ngược lại trả tin đã parse."""
    ensure_enabled(adapter.channel, enabled_channels)
    if not adapter.verify(headers, raw_body):
        raise SignatureError(f"Chữ ký webhook {adapter.channel} không hợp lệ")
    return adapter.parse(raw_body)


def poll_channel(
    adapter: ChannelAdapter, since: int, enabled_channels: Collection[str]
) -> Sequence[InboundMessage]:
    ensure_enabled(adapter.channel, enabled_channels)
    return adapter.poll(since)
