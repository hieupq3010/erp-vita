"""Canary theo người dùng (thuần): băng 0..99 từ sha256, ổn định và đơn điệu theo phần trăm."""

from __future__ import annotations

import hashlib
from typing import Any

FULL = 100  # 100 = không chặn, mọi người đều trong canary
DEFAULT_SALT = "vita"


def bucket(user_id: str, salt: str = DEFAULT_SALT) -> int:
    """Băng 0..99 cố định cho (salt, user). Cùng đầu vào luôn cùng băng."""
    digest = hashlib.sha256(f"{salt}:{user_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100


def in_canary(user_id: str, percent: int, salt: str = DEFAULT_SALT) -> bool:
    """Trong canary khi băng < percent: 0 = không ai, 100 = tất cả, tăng percent chỉ thêm người."""
    return bucket(user_id, salt) < percent


def _strict_percent(raw: Any) -> int | None:
    """Đọc phần trăm; None khi sai kiểu hoặc ngoài 0..100."""
    if isinstance(raw, bool):
        return None
    value: int
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float):
        if not raw.is_integer():
            return None
        value = int(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text.isascii() or not text.isdigit():
            return None
        value = int(text)
    else:
        return None
    return value if 0 <= value <= FULL else None


def parse_percent(raw: Any) -> int:
    """Đọc vita_canary_percent từ cấu hình. Thiếu/sai kiểu/ngoài 0..100 -> 100 (không chặn ai)."""
    value = _strict_percent(raw)
    return FULL if value is None else value


def describe(raw: Any) -> dict[str, Any]:
    """Cho health: percent hiệu lực, cấu hình hợp lệ không (thiếu = hợp lệ), có đang chặn không."""
    value = _strict_percent(raw)
    percent = FULL if value is None else value
    return {"percent": percent, "valid": raw is None or value is not None, "gating": percent < FULL}


def canary_payload(user_id: str, raw_percent: Any, salt: str = DEFAULT_SALT) -> dict[str, Any]:
    """Khoá `canary` của bootstrap: {percent, in_canary}."""
    percent = parse_percent(raw_percent)
    return {"percent": percent, "in_canary": in_canary(user_id, percent, salt)}
