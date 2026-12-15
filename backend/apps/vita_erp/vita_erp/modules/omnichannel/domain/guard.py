"""Cổng vào webhook guest (webchat): kích thước payload, origin/widget token, định danh để giới hạn tần suất.

Hàm thuần, fail-closed: thiếu cấu hình origin/token thì webchat bị từ chối (không có chế độ mở).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Collection
from urllib.parse import urlsplit

from .adapters import WEBCHAT_TOKEN
from .errors import PayloadTooLargeError

MAX_PAYLOAD_BYTES = 64 * 1024
ANON_SESSION = "-"
# Hạn mức mặc định (token/phút, đỉnh): theo (IP, phiên khách) và gộp theo IP (chống đổi phiên liên tục).
SESSION_RATE_PER_MIN, SESSION_BURST = 30, 10
IP_RATE_PER_MIN, IP_BURST = 120, 40
# Hội thoại webchat MỚI tối đa mỗi IP mỗi ngày (cấu hình `omni_webchat_new_conv_per_ip_day`).
NEW_CONV_PER_IP_DAY = 200
DAY_SECONDS = 86_400


def require_payload_size(size: int | None, limit: int = MAX_PAYLOAD_BYTES) -> None:
    """Quá `limit` byte -> 413. `size` None (không có Content-Length) chưa kết luận: kiểm lại trên body thật."""
    if size is not None and size > limit:
        raise PayloadTooLargeError(f"Payload vượt {limit} byte")


def normalize_origin(origin: str | None) -> str | None:
    """`scheme://host[:port]` chữ thường; không hợp lệ/`null`/có path-userinfo giả -> None."""
    if not origin:
        return None
    try:
        parts = urlsplit(origin.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = parts.hostname.lower()
    default = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default else "")


def parse_origins(raw: str | None) -> frozenset[str]:
    """CSV origin cho phép -> tập chuẩn hoá; mục hỏng (kể cả `*`) bị bỏ, không bao giờ mở toang."""
    out = {normalize_origin(x) for x in (raw or "").split(",")}
    return frozenset(x for x in out if x)


def origin_allowed(origin: str | None, allowed: Collection[str]) -> bool:
    norm = normalize_origin(origin)
    return norm is not None and norm in allowed


def widget_token_ok(supplied: str | None, expected: str) -> bool:
    if not expected or not supplied:
        return False
    return hmac.compare_digest(supplied.encode(), expected.encode())


def webchat_authorized(
    *,
    origin: str | None,
    widget_token: str | None,
    allowed_origins: Collection[str],
    expected_widget_token: str,
) -> bool:
    """Webchat guest chỉ vào khi site đã cấu hình ít nhất một cơ chế và yêu cầu thoả mọi cơ chế đã cấu hình.

    - Có `expected_widget_token`: header token phải khớp.
    - Có `allowed_origins`: header Origin BẮT BUỘC và phải thuộc danh sách (kể cả khi có token hợp lệ: token
      nhúng trong JS công khai nên không đủ để chứng minh nguồn; curl/script không gửi Origin bị chặn).
    - Không cấu hình gì -> từ chối.
    """
    if not allowed_origins and not expected_widget_token:
        return False
    if expected_widget_token and not widget_token_ok(widget_token, expected_widget_token):
        return False
    if allowed_origins:
        return origin_allowed(origin, allowed_origins)
    return True


def guest_session_id(raw_body: bytes) -> str:
    """Token phiên webchat hợp lệ trong body (làm khoá giới hạn tần suất); không có/sai -> ANON_SESSION."""
    try:
        data = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        return ANON_SESSION
    tok = data.get("token") if isinstance(data, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return tok if isinstance(tok, str) and WEBCHAT_TOKEN.match(tok) else ANON_SESSION


def parse_daily_quota(raw: object, default: int = NEW_CONV_PER_IP_DAY) -> int:
    """Hạn mức/ngày từ cấu hình; rỗng/hỏng/<=0 -> mặc định (không bao giờ tắt giới hạn ngầm)."""
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return v if v > 0 else default


def rate_key(scope: str, client_ip: str, session_id: str = "") -> str:
    """Khoá giới hạn tần suất xác định, độ dài cố định (băm), không đưa dữ liệu thô vào khoá cache."""
    raw = f"{scope}|{client_ip}|{session_id}".encode()
    return f"vita:omni:rl:{scope}:{hashlib.sha256(raw).hexdigest()[:32]}"
