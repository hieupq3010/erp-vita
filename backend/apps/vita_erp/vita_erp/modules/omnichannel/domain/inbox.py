"""Unified Inbox (mô hình tham chiếu thuần, bộ nhớ): hội thoại, tin nhắn, gán người, trạng thái.

Luật (PARITY_MANIFEST): trùng `message_id` thì bỏ (idempotent); SĐT không hợp lệ thì không gộp;
tin vào đưa Chờ khách/Đã xong về Mở và unread+1; tin ra thành công -> Chờ khách, unread=0;
hợp nhất hội thoại theo định danh khách (SĐT chuẩn hoá).
"""

from __future__ import annotations

import copy
import re
from collections.abc import Collection
from dataclasses import dataclass, field, replace

from .adapters import InboundMessage, ensure_enabled
from .errors import InboxStateError

OPEN = "OPEN"
WAITING = "WAITING_CUSTOMER"
DONE = "DONE"
STATUSES = (OPEN, WAITING, DONE)
CREATED = "CREATED"
DUPLICATE = "DUPLICATE"
_PHONE_RE = re.compile(r"^(?:\+?84|0)(\d{9})$")


def normalize_phone(raw: str) -> str | None:
    """Chuẩn hoá SĐT VN về dạng 0xxxxxxxxx; không hợp lệ -> None (không dùng để gộp)."""
    digits = re.sub(r"[\s.\-()]", "", raw or "")
    m = _PHONE_RE.match(digits)
    if m is None:
        return None
    return "0" + m.group(1)


@dataclass(frozen=True)
class Message:
    message_id: str
    direction: str  # IN | OUT
    text: str
    timestamp: int = 0


@dataclass(frozen=True)
class Conversation:
    conv_id: str
    channel: str
    account_id: str
    external_user_id: str
    status: str = OPEN
    assigned_to: str = ""
    unread: int = 0
    customer_key: str = ""
    contact_name: str = ""
    phone: str = ""
    referral_code: str = ""
    ad_id: str = ""
    messages: tuple[Message, ...] = ()


@dataclass(frozen=True)
class IngestResult:
    status: str  # CREATED | DUPLICATE
    conv_id: str


@dataclass
class Inbox:
    default_assignee: str = ""
    _convs: dict[str, Conversation] = field(default_factory=lambda: {})
    _seen: set[tuple[str, str]] = field(default_factory=lambda: set())

    def conversations(self) -> tuple[Conversation, ...]:
        return tuple(self._convs.values())

    def get(self, conv_id: str) -> Conversation:
        c = self._convs.get(conv_id)
        if c is None:
            raise InboxStateError("Hội thoại không tồn tại")
        return c

    def ingest(self, msg: InboundMessage, enabled_channels: Collection[str]) -> IngestResult:
        ensure_enabled(msg.channel, enabled_channels)
        conv_id = f"{msg.channel}:{msg.account_id}:{msg.external_user_id}"
        key = (msg.channel, msg.message_id)
        if key in self._seen:
            return IngestResult(DUPLICATE, conv_id)
        self._seen.add(key)
        cur = self._convs.get(conv_id) or Conversation(
            conv_id,
            msg.channel,
            msg.account_id,
            msg.external_user_id,
            assigned_to=self.default_assignee,
        )
        phone = normalize_phone(msg.phone) or cur.phone
        status = OPEN if cur.status in (WAITING, DONE) else cur.status
        cur = replace(
            cur,
            status=status,
            unread=cur.unread + 1,
            contact_name=msg.contact_name or cur.contact_name,
            phone=phone,
            referral_code=cur.referral_code or msg.referral_code,
            ad_id=cur.ad_id or msg.ad_id,
            messages=(*cur.messages, Message(msg.message_id, "IN", msg.text, msg.timestamp)),
        )
        self._convs[conv_id] = cur
        if phone:
            self._link_phone(phone)
        return IngestResult(CREATED, conv_id)

    def _link_phone(self, phone: str) -> None:
        key = "P:" + phone
        for cid, c in list(self._convs.items()):
            if c.phone == phone and c.customer_key != key:
                self._convs[cid] = replace(c, customer_key=key)

    def customer_conversations(self, customer_key: str) -> tuple[Conversation, ...]:
        return tuple(c for c in self._convs.values() if c.customer_key == customer_key)

    def record_outbound(self, conv_id: str, message_id: str, text: str, ok: bool) -> Conversation:
        c = self.get(conv_id)
        if not ok:
            return c
        c = replace(
            c, status=WAITING, unread=0, messages=(*c.messages, Message(message_id, "OUT", text))
        )
        self._convs[conv_id] = c
        return c

    def assign(self, conv_id: str, user: str) -> Conversation:
        c = replace(self.get(conv_id), assigned_to=user)
        self._convs[conv_id] = c
        return c

    def set_status(self, conv_id: str, status: str) -> Conversation:
        if status not in STATUSES:
            raise InboxStateError(f"Trạng thái không hợp lệ: {status}")
        c = replace(self.get(conv_id), status=status)
        self._convs[conv_id] = c
        return c


def simulate_ingest(
    inbox: Inbox, msg: InboundMessage, enabled_channels: Collection[str]
) -> IngestResult:
    """Chạy thử trên bản sao: không đổi `inbox` gốc."""
    return copy.deepcopy(inbox).ingest(msg, enabled_channels)
