"""Giới hạn tần suất webhook guest: token bucket lưu Redis (`frappe.cache`), rơi về bộ nhớ có TTL khi cache lỗi.

Quyết định là hàm thuần ở `domain/ratelimit.py`; file này chỉ nạp/ghi trạng thái và đọc đồng hồ. Đọc-sửa-ghi
không nguyên tử giữa các worker: sai số tối đa bằng số yêu cầu song song, chấp nhận được cho lớp chặn lạm dụng.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from ..domain import guard
from ..domain import ratelimit as rl
from ..domain.errors import RateLimitedError

_MEMORY_MAX = 10_000


class _MemoryStore:
    """Bản dự phòng trong tiến trình: mỗi khoá có hạn (TTL), tự dọn khi đầy."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[int, list[int]]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, now_ms: int) -> list[int] | None:
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] <= now_ms:
                self._data.pop(key, None)
                return None
            return item[1]

    def set(self, key: str, value: list[int], ttl_s: int, now_ms: int) -> None:
        with self._lock:
            if len(self._data) >= _MEMORY_MAX:
                self._data = {k: v for k, v in self._data.items() if v[0] > now_ms}
                if len(self._data) >= _MEMORY_MAX:
                    self._data.clear()
            self._data[key] = (now_ms + ttl_s * 1000, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


MEMORY = _MemoryStore()


def _now_ms() -> int:
    return int(time.time() * 1000)


def _load(key: str, now_ms: int) -> list[int] | None:
    try:
        raw: Any = frappe.cache().get_value(key)
    except Exception:  # Redis hỏng: dùng bản trong tiến trình (vẫn giới hạn được)
        return MEMORY.get(key, now_ms)
    if isinstance(raw, list | tuple) and len(raw) == 2:  # pyright: ignore[reportUnknownArgumentType]
        return [int(raw[0]), int(raw[1])]  # pyright: ignore[reportUnknownArgumentType]
    return None


def _save(key: str, value: list[int], ttl_s: int, now_ms: int) -> None:
    try:
        frappe.cache().set_value(key, value, expires_in_sec=ttl_s)
    except Exception:
        MEMORY.set(key, value, ttl_s, now_ms)


def consume(key: str, cfg: rl.BucketConfig) -> rl.BucketDecision:
    now = _now_ms()
    raw = _load(key, now)
    state = rl.BucketState(raw[0], raw[1]) if raw else None
    decision = rl.take(cfg, state, now)
    _save(key, [decision.state.units, decision.state.ts_ms], cfg.ttl_seconds, now)
    return decision


_SESSION_CFG = rl.BucketConfig(guard.SESSION_RATE_PER_MIN, guard.SESSION_BURST)
_IP_CFG = rl.BucketConfig(guard.IP_RATE_PER_MIN, guard.IP_BURST)


def enforce_webchat_rate(client_ip: str, session_id: str) -> None:
    """429 + Retry-After khi vượt: (IP, phiên khách) 30/phút đỉnh 10; gộp theo IP 120/phút đỉnh 40."""
    by_session = consume(guard.rate_key("sess", client_ip, session_id), _SESSION_CFG)
    if not by_session.allowed:
        raise RateLimitedError("Quá nhiều yêu cầu", retry_after=by_session.retry_after)
    by_ip = consume(guard.rate_key("ip", client_ip), _IP_CFG)
    if not by_ip.allowed:
        raise RateLimitedError("Quá nhiều yêu cầu", retry_after=by_ip.retry_after)


def enforce_new_conversation_quota(client_ip: str, limit: int) -> None:
    """Hội thoại webchat mới tối đa `limit`/IP/ngày (cửa sổ cố định 24 giờ kể từ lần tạo đầu). 429 khi vượt."""
    key = guard.rate_key("newconv", client_ip)
    now = _now_ms()
    raw = _load(key, now)
    count, started = (raw[0], raw[1]) if raw else (0, now)
    elapsed_s = max(0, (now - started) // 1000)
    if elapsed_s >= guard.DAY_SECONDS:
        count, started, elapsed_s = 0, now, 0
    if count >= limit:
        raise RateLimitedError(
            "Quá nhiều hội thoại mới từ nguồn này", retry_after=guard.DAY_SECONDS - elapsed_s
        )
    _save(key, [count + 1, started], max(1, guard.DAY_SECONDS - elapsed_s), now)
