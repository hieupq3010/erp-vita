# ruff: noqa: E501
"""Chat nội bộ: kênh/nhóm/1-1, thành viên, đã đọc. Hàm thuần. Thiết kế mới (nguồn dùng Raven nhúng)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

MAX_BODY = 4000


class Kind(str, Enum):
    CHANNEL = "CHANNEL"
    GROUP = "GROUP"
    DM = "DM"


@dataclass(frozen=True)
class Message:
    seq: int
    sender: str
    body: str


def dm_key(a: str, b: str) -> str:
    """Khóa duy nhất cho cặp 1-1: không phụ thuộc thứ tự."""
    if not a or not b:
        raise InvalidArgumentError("Thiếu người dùng.")
    if a == b:
        raise InvalidArgumentError("Không tạo kênh 1-1 với chính mình.")
    x, y = sorted((a, b))
    return f"{x}|{y}"


def dm_channel_name(a: str, b: str) -> str:
    """Tên DocType xác định từ cặp -> hai lần tạo cùng ra một kênh."""
    return "DM-" + hashlib.sha256(dm_key(a, b).encode()).hexdigest()[:20]


def normalize_members(kind: Kind, creator: str, members: Iterable[str]) -> frozenset[str]:
    s = frozenset(m.strip() for m in members if m.strip()) | {creator}
    if kind is Kind.DM and len(s) != 2:
        raise InvalidArgumentError("Kênh 1-1 gồm đúng 2 người.")
    if kind is not Kind.DM and len(s) < 1:  # pragma: no cover - luôn có creator
        raise InvalidArgumentError("Kênh cần ít nhất 1 thành viên.")
    return s


def can_read(members: frozenset[str], user: str) -> bool:
    return user in members


def visible_messages(
    members: frozenset[str], user: str, messages: Sequence[Message]
) -> tuple[Message, ...]:
    """Non-member không thấy tin nào."""
    return tuple(messages) if can_read(members, user) else ()


def validate_post(members: frozenset[str], user: str, body: str) -> str:
    if not can_read(members, user):
        raise PermissionDeniedError("Bạn không thuộc kênh này.")
    text = body.strip()
    if not text:
        raise InvalidArgumentError("Tin nhắn trống.")
    if len(text) > MAX_BODY:
        raise InvalidArgumentError(f"Tin nhắn tối đa {MAX_BODY} ký tự.")
    return text


def unread_count(messages: Sequence[Message], user: str, last_read_seq: int) -> int:
    """Tin của người khác có seq > mốc đã đọc."""
    return sum(1 for m in messages if m.seq > last_read_seq and m.sender != user)


def advance_read(current: int, seq: int) -> int:
    """Mốc đã đọc chỉ tiến, không lùi."""
    return max(current, seq)


def add_member(kind: Kind, members: frozenset[str], actor: str, new: str) -> frozenset[str]:
    if kind is Kind.DM:
        raise InvalidArgumentError("Không thêm người vào kênh 1-1.")
    if actor not in members:
        raise PermissionDeniedError("Chỉ thành viên mới thêm người được.")
    return members | {new}


# ---- Threads và tạo việc từ tin nhắn
def thread_parent(parent_seq: int, parent_of: Mapping[int, int]) -> int:
    """Kiểm tra tin gốc của luồng: phải tồn tại trong kênh và là tin cấp 1 (không lồng luồng). 0 = tin thường."""
    if parent_seq == 0:
        return 0
    if parent_seq not in parent_of:
        raise InvalidArgumentError("Tin gốc của luồng không tồn tại.")
    if parent_of[parent_seq] != 0:
        raise InvalidArgumentError("Chỉ trả lời vào tin gốc, không lồng luồng.")
    return parent_seq


@dataclass(frozen=True)
class ThreadMsg:
    seq: int
    sender: str
    parent_seq: int
    body: str


@dataclass(frozen=True)
class ThreadSummary:
    root_seq: int
    root_sender: str
    root_body: str
    replies: int
    last_seq: int
    unread: int
    participants: tuple[str, ...]


def thread_summaries(
    msgs: Sequence[ThreadMsg], user: str, last_read_seq: int
) -> tuple[ThreadSummary, ...]:
    """Các luồng có ít nhất một trả lời; luồng hoạt động gần nhất xếp trước.
    Chưa đọc = trả lời của người khác sau mốc đã đọc."""
    roots = {m.seq: m for m in msgs if m.parent_seq == 0}
    replies: dict[int, list[ThreadMsg]] = {}
    for m in msgs:
        if m.parent_seq and m.parent_seq in roots:
            replies.setdefault(m.parent_seq, []).append(m)
    out: list[ThreadSummary] = []
    for rseq, rs in replies.items():
        root = roots[rseq]
        who = tuple(sorted({root.sender, *(r.sender for r in rs)}))
        unread = sum(1 for r in rs if r.seq > last_read_seq and r.sender != user)
        out.append(
            ThreadSummary(
                rseq, root.sender, root.body, len(rs), max(r.seq for r in rs), unread, who
            )
        )
    return tuple(sorted(out, key=lambda t: -t.last_seq))


def task_title(body: str) -> str:
    """Tên việc lấy từ dòng đầu của tin nhắn, tối đa 140 ký tự."""
    line = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    if not line:
        raise InvalidArgumentError("Tin nhắn trống, không tạo việc được.")
    return line[:140]


def task_key(channel: str, seq: int) -> str:
    """Khóa idempotent: một tin chỉ sinh một việc."""
    return f"chat:{channel}:{seq}"
