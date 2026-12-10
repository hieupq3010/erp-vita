"""Tri thức nội bộ: vòng đời bài (nháp -> chờ duyệt -> xuất bản), slug, tìm kiếm. Hàm thuần, không I/O."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError

DRAFT = "draft"
PENDING = "pending_review"
PUBLISHED = "published"
REJECTED = "rejected"
ARCHIVED = "archived"
STATUSES = (DRAFT, PENDING, PUBLISHED, REJECTED, ARCHIVED)
EDITABLE = frozenset({DRAFT, REJECTED})
TITLE_MAX = 140
BODY_MAX = 20000
SLUG_MAX = 80
AUDIENCE_PUBLIC = "public"
AUDIENCE_INTERNAL = "internal"

_TRANSITIONS: dict[str, frozenset[str]] = {
    "submit": frozenset({DRAFT, REJECTED}),
    "approve": frozenset({PENDING}),
    "reject": frozenset({PENDING}),
    "archive": frozenset({PUBLISHED}),
    "restore": frozenset({ARCHIVED}),
}
_RESULT = {
    "submit": PENDING,
    "approve": PUBLISHED,
    "reject": REJECTED,
    "archive": ARCHIVED,
    "restore": DRAFT,
}


def fold(text: str) -> str:
    """Bỏ dấu (đ -> d), chữ thường."""
    t = text.replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFD", t)
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")[:SLUG_MAX].strip("-")
    if not s:
        raise InvalidArgumentError("Tiêu đề không tạo được slug")
    return s


def unique_slug(title: str, taken: Collection[str]) -> str:
    base = slugify(title)
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


@dataclass(frozen=True)
class Draft:
    title: str
    answer: str
    category: str
    tags: str


def clean_draft(title: str, answer: str, category: str = "", tags: str = "") -> Draft:
    t = (title or "").strip()
    if not t:
        raise InvalidArgumentError("Tiêu đề bắt buộc")
    if len(t) > TITLE_MAX:
        raise InvalidArgumentError(f"Tiêu đề tối đa {TITLE_MAX} ký tự")
    body = (answer or "").strip()
    if not body:
        raise InvalidArgumentError("Nội dung bắt buộc")
    if len(body) > BODY_MAX:
        raise InvalidArgumentError(f"Nội dung tối đa {BODY_MAX} ký tự")
    return Draft(t, body, (category or "").strip()[:60], (tags or "").strip()[:200])


def next_status(action: str, current: str) -> str:
    """Trạng thái kế tiếp; sai trạng thái nguồn -> lỗi (không bỏ qua bước duyệt)."""
    allowed = _TRANSITIONS.get(action)
    if allowed is None:
        raise InvalidArgumentError("Thao tác không hợp lệ")
    if current not in allowed:
        raise InvalidArgumentError("Bài ở trạng thái này không thực hiện được thao tác")
    return _RESULT[action]


def require_independent_reviewer(reviewer: str, submitter: str, author: str) -> None:
    """Người soạn/gửi duyệt không được tự duyệt bài của mình."""
    if reviewer and reviewer in (submitter, author):
        raise InvalidArgumentError("Không được tự duyệt bài của chính mình")


def require_reject_note(note: str) -> str:
    n = (note or "").strip()
    if not n:
        raise InvalidArgumentError("Cần nêu lý do từ chối")
    return n[:500]


def publish_flags(make_public: bool) -> tuple[int, str]:
    """(is_public, audience) khi xuất bản. Công khai ra cổng chỉ khi người duyệt chọn."""
    return (1, AUDIENCE_PUBLIC) if make_public else (0, AUDIENCE_INTERNAL)


@dataclass(frozen=True)
class Article:
    name: str
    title: str
    answer: str
    tags: str = ""
    category: str = ""
    status: str = DRAFT
    owner: str = ""


def search(items: Iterable[Article], q: str, status: str = "") -> tuple[Article, ...]:
    """Lọc trạng thái + tìm không dấu theo tiêu đề (x3), thẻ (x2), nội dung (x1); không từ khoá: giữ thứ tự."""
    pool = [a for a in items if not status or a.status == status]
    terms = [t for t in fold(q).split() if t][:6]
    if not terms:
        return tuple(pool)
    scored: list[tuple[int, int, Article]] = []
    for i, a in enumerate(pool):
        title, tags, body = fold(a.title), fold(a.tags), fold(a.answer)
        score = 0
        for t in terms:
            score += (3 if t in title else 0) + (2 if t in tags else 0) + (1 if t in body else 0)
        if score:
            scored.append((-score, i, a))
    return tuple(a for _, _, a in sorted(scored, key=lambda x: (x[0], x[1])))
