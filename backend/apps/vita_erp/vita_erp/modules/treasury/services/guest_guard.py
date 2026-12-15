"""Chặn lạm dụng 4 webhook guest của treasury: trần kích thước body + giới hạn tần suất theo IP.

Quyết định đếm là hàm thuần `window_decision`; ở đây chỉ đọc/ghi bộ đếm cửa sổ cố định vào `frappe.cache`
(rơi về bộ nhớ tiến trình khi cache lỗi) và đồng hồ. Đọc-sửa-ghi không nguyên tử giữa worker: sai số tối đa
bằng số yêu cầu song song, đủ cho lớp chống lạm dụng (chữ ký HMAC vẫn là hàng rào xác thực)."""

from __future__ import annotations

import threading
import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from ..domain.errors import WebhookPayloadTooLargeError, WebhookRateLimitedError

MAX_BODY_BYTES = 64 * 1024
DEFAULT_LIMIT_PER_MIN = 120
WINDOW_S = 60
_MEM: dict[str, tuple[int, int]] = {}
_LOCK = threading.Lock()


def window_decision(
    count: int, limit: int, now_s: int, window_s: int = WINDOW_S
) -> tuple[bool, int]:
    """(được phép, số giây chờ). `count` là số yêu cầu ĐÃ tính trong cửa sổ hiện tại (chưa gồm yêu cầu này)."""
    if count < limit:
        return True, 0
    return False, max(1, window_s - (now_s % window_s))


def _limit() -> int:
    try:
        v = int(frappe.conf.get("vita_treasury_webhook_rate_per_min") or DEFAULT_LIMIT_PER_MIN)
    except (TypeError, ValueError):
        v = DEFAULT_LIMIT_PER_MIN
    return max(1, v)


def _count(key: str) -> int:
    try:
        raw: Any = frappe.cache().get_value(key)
        return int(raw or 0)
    except Exception:  # Redis hỏng: dùng bộ nhớ tiến trình
        with _LOCK:
            return _MEM.get(key, (0, 0))[0]


def _store(key: str, value: int, now_s: int) -> None:
    try:
        frappe.cache().set_value(key, value, expires_in_sec=WINDOW_S * 2)
    except Exception:
        with _LOCK:
            if len(_MEM) > 10_000:
                _MEM.clear()
            _MEM[key] = (value, now_s)


def enforce_rate(client_ip: str, now_s: int | None = None) -> None:
    now = int(time.time()) if now_s is None else now_s
    key = f"vita:treasury:wh:{client_ip or 'anon'}:{now // WINDOW_S}"
    seen = _count(key)
    ok, wait = window_decision(seen, _limit(), now)
    if not ok:
        raise WebhookRateLimitedError("Quá nhiều yêu cầu", retry_after=wait)
    _store(key, seen + 1, now)


def read_guest_body(request: Any) -> bytes:
    """Đếm tần suất (theo IP) và chặn body quá lớn TRƯỚC khi đọc/xác thực; trả byte thô của body."""
    enforce_rate(str(getattr(frappe.local, "request_ip", "") or "anon"))
    declared = getattr(request, "content_length", None)
    if isinstance(declared, int) and declared > MAX_BODY_BYTES:
        raise WebhookPayloadTooLargeError("payload too large")
    raw: bytes = request.get_data()
    if len(raw) > MAX_BODY_BYTES:
        raise WebhookPayloadTooLargeError("payload too large")
    return raw
