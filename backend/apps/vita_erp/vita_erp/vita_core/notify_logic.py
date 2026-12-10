"""Chuẩn hoá thông báo (thuần, không import frappe)."""

from __future__ import annotations

import re

from .errors import InvalidArgumentError

MAX_TITLE = 140
MAX_BODY = 500
# Chỉ route SPA nội bộ (/vita/...); mã chứng từ có chữ hoa và có thể kèm ?open=<mã>.
ROUTE_RE = re.compile(r"^/vita/[A-Za-z0-9][A-Za-z0-9/_.%-]{0,160}(\?[A-Za-z0-9_=&.%-]{1,120})?$")


def clean(kind: str, title: str, body: str, route: str) -> tuple[str, str, str, str]:
    """Chuẩn hoá một thông báo: tiêu đề bắt buộc, cắt độ dài, route phải nằm trong SPA /vita/."""
    k = re.sub(r"[^a-z0-9_.-]", "", (kind or "").lower())[:40]
    t = re.sub(r"<[^>]*>", "", title or "").strip()
    if not k or not t:
        raise InvalidArgumentError("Thông báo cần loại và tiêu đề")
    r = (route or "").strip()
    if r and not ROUTE_RE.match(r):
        raise InvalidArgumentError("Route thông báo không hợp lệ")
    return k, t[:MAX_TITLE], re.sub(r"<[^>]*>", "", body or "").strip()[:MAX_BODY], r
