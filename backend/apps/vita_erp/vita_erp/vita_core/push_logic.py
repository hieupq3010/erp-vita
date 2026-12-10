"""Web Push (thuần, không import frappe): kiểm đăng ký và dựng nội dung đẩy."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from .errors import InvalidArgumentError

# Chỉ dịch vụ push của trình duyệt lớn: chặn SSRF qua endpoint tuỳ ý do người dùng gửi lên.
ALLOWED_HOST_SUFFIXES = (
    "googleapis.com",
    "mozilla.com",
    "mozaws.net",
    "windows.com",
    "apple.com",
)
# Chỉ máy dev (cờ conf `vita_push_allow_local_endpoint`) mới nhận receiver loopback để thử đầu-cuối.
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_ENDPOINT = 1000
MAX_TITLE = 120
MAX_BODY = 300
MAX_ROUTE = 300
MAX_SUBSCRIPTIONS_PER_USER = 10
MAX_ATTEMPTS = 4  # lần gửi tối đa cho một thiết bị (1 lần đầu + 3 lần thử lại)
MAX_RETRY_DELAY = 30  # giây; trần chờ cho mỗi lần thử lại, kể cả khi dịch vụ đẩy xin chờ lâu hơn
_B64URL = re.compile(r"^[A-Za-z0-9_\-=]{8,200}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG_DIGITS = re.compile(r"\d{9,}")

Outcome = Literal["sent", "remove", "retry", "drop"]


@dataclass(frozen=True)
class Subscription:
    endpoint: str
    p256dh: str
    auth: str
    user_agent: str


def endpoint_allowed(endpoint: str, allow_local: bool = False) -> bool:
    """HTTPS tới dịch vụ đẩy của trình duyệt lớn; `allow_local` (chỉ dev) cho thêm loopback."""
    if not endpoint or len(endpoint) > MAX_ENDPOINT:
        return False
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password:
        return False
    if allow_local and host in LOCAL_HOSTS and parts.scheme in ("http", "https"):
        return True
    if parts.scheme != "https":
        return False
    return any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


def clean_subscription(
    endpoint: object,
    p256dh: object,
    auth: object,
    user_agent: object,
    allow_local: bool = False,
) -> Subscription:
    ep = str(endpoint or "").strip()
    if not endpoint_allowed(ep, allow_local):
        raise InvalidArgumentError("Endpoint đẩy không hợp lệ.")
    k, a = str(p256dh or "").strip(), str(auth or "").strip()
    if not _B64URL.match(k) or not _B64URL.match(a):
        raise InvalidArgumentError("Khoá đăng ký đẩy không hợp lệ.")
    return Subscription(ep, k, a, " ".join(str(user_agent or "").split())[:200])


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


def safe_route(route: str) -> str:
    """Chỉ cho đường dẫn nội bộ `/vita` hoặc `/vita/...`: không để thông báo mở trang ngoài."""
    r = str(route or "").strip()
    if len(r) > MAX_ROUTE or _CONTROL.search(r) or "\\" in r or ".." in r.split("?")[0]:
        return "/vita"
    if r == "/vita" or r.startswith(("/vita/", "/vita?", "/vita#")):
        return r
    return "/vita"


def scrub_text(text: object, limit: int) -> str:
    """Một dòng, bỏ ký tự điều khiển, che email và dãy >= 9 chữ số (số tài khoản, điện thoại)."""
    t = " ".join(_CONTROL.sub(" ", str(text or "")).split())
    t = _LONG_DIGITS.sub("***", _EMAIL.sub("***", t))
    return t[:limit]


def build_payload(title: str, body: str, url: str) -> str:
    """JSON gửi qua dịch vụ đẩy: chỉ tiêu đề, nội dung ngắn đã che và đường dẫn nội bộ."""
    return json.dumps(
        {
            "title": scrub_text(title, MAX_TITLE) or "Vita ERP",
            "body": scrub_text(body, MAX_BODY),
            "url": safe_route(url),
        },
        ensure_ascii=False,
    )


def push_ready(public_key: object, private_key: object) -> bool:
    return bool(str(public_key or "").strip()) and bool(str(private_key or "").strip())


def classify_status(status: int | None) -> Outcome:
    """Quyết định theo mã HTTP của dịch vụ đẩy. `None` = lỗi mạng/hết giờ (thử lại).

    404/410: thiết bị hết hạn, xoá. 429/5xx: thử lại có giới hạn. Mã 4xx khác (VAPID sai, payload
    quá lớn): bỏ qua và ghi nhật ký, không xoá vì thiết bị vẫn có thể hợp lệ.
    """
    if status is None:
        return "retry"
    if 200 <= status < 300:
        return "sent"
    if status in (404, 410):
        return "remove"
    if status == 429 or 500 <= status <= 599:
        return "retry"
    return "drop"


def retry_delay(attempt: int, retry_after: str | None = None) -> int:
    """Giây chờ sau lần `attempt` (>= 1) thất bại: luỹ thừa 2, trần `MAX_RETRY_DELAY`.

    `Retry-After` dạng số giây được tôn trọng (nhưng không vượt trần); dạng ngày HTTP thì bỏ qua.
    """
    backoff = min(2 ** max(attempt, 1), MAX_RETRY_DELAY)
    try:
        asked = int(str(retry_after).strip()) if retry_after is not None else 0
    except ValueError:
        asked = 0
    return min(max(backoff, asked), MAX_RETRY_DELAY)


def should_retry(attempt: int) -> bool:
    return attempt < MAX_ATTEMPTS


def subscriptions_overflow(count: int, limit: int = MAX_SUBSCRIPTIONS_PER_USER) -> int:
    """Số thiết bị cũ nhất phải gỡ để còn trong hạn mức sau khi thêm thiết bị mới."""
    return max(count - limit, 0)
