# ruff: noqa: E501
"""KB công khai: chỉ bài `published`, `is_public`, audience không phải nội bộ; tìm kiếm có giới hạn."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

PAGE_SIZE_MAX = 50
PAGE_MAX = 1000
QUERY_MAX = 200
DISCLAIMER = (
    "Sản phẩm là nước uống, không phải thuốc và không có tác dụng thay thế thuốc chữa bệnh."
)
PUBLISHED = "published"
INTERNAL = "internal"


@dataclass(frozen=True)
class KbArticle:
    name: str
    title: str
    answer: str
    status: str = "draft"
    is_public: bool = False
    audience: str = INTERNAL
    tags: str = ""
    category: str = ""


def is_public_article(a: KbArticle) -> bool:
    return a.status == PUBLISHED and a.is_public and a.audience != INTERNAL


def fold(text: str) -> str:
    """Bỏ dấu (đ -> d), chữ thường."""
    t = text.replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFD", t)
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _score(a: KbArticle, terms: Sequence[str]) -> int:
    title, tags, body = fold(a.title), fold(a.tags), fold(a.answer)
    return sum(3 * (t in title) + 2 * (t in tags) + (t in body) for t in terms)


def clamp_page(page: int, page_size: int) -> tuple[int, int]:
    return max(1, min(page, PAGE_MAX)), max(1, min(page_size, PAGE_SIZE_MAX))


def search_public(
    articles: Sequence[KbArticle], q: str = "", page: int = 1, page_size: int = 20
) -> dict[str, object]:
    """Lọc bài công khai rồi xếp hạng theo q. Luôn kèm disclaimer bắt buộc."""
    page, page_size = clamp_page(page, page_size)
    pool = [a for a in articles if is_public_article(a)]
    terms = [t for t in re.split(r"\s+", fold(q[:QUERY_MAX]).strip()) if t]
    if terms:
        scored = [(a, _score(a, terms)) for a in pool]
        pool = [a for a, s in sorted(scored, key=lambda x: -x[1]) if s > 0]
    start = (page - 1) * page_size
    return {
        "items": pool[start : start + page_size],
        "total": len(pool),
        "page": page,
        "page_size": page_size,
        "disclaimer": DISCLAIMER,
    }
