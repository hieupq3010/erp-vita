"""Thông báo nội bộ: luật thuần (đối tượng nhận, làm sạch nội dung). Không import frappe."""

from __future__ import annotations

from collections.abc import Iterable

MAX_TITLE = 140
MAX_BODY = 4000


def clean_title(title: str) -> str:
    t = " ".join((title or "").split())
    if not t:
        raise ValueError("TITLE_REQUIRED")
    return t[:MAX_TITLE]


def clean_body(body: str) -> str:
    b = (body or "").strip()
    if not b:
        raise ValueError("CONTENT_REQUIRED")
    if len(b) > MAX_BODY:
        raise ValueError("CONTENT_TOO_LONG")
    return b


def is_audience(audience: str, positions: Iterable[str]) -> bool:
    """Để trống = toàn công ty; ngược lại người nhận phải giữ đúng vị trí đó."""
    a = (audience or "").strip()
    return a == "" or a in set(positions)


def percent(read: int, total: int) -> int:
    return 100 if total <= 0 else min(100, round(read * 100 / total))
