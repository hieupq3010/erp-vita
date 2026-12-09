"""Web Push (thuần, không import frappe): kiểm đăng ký và dựng nội dung đẩy."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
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
MAX_ENDPOINT = 1000
MAX_TITLE = 120
MAX_BODY = 300
_B64URL = re.compile(r"^[A-Za-z0-9_\-=]{8,200}$")


@dataclass(frozen=True)
class Subscription:
    endpoint: str
    p256dh: str
    auth: str
    user_agent: str


def endpoint_allowed(endpoint: str) -> bool:
    if not endpoint or len(endpoint) > MAX_ENDPOINT:
        return False
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    return any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


def clean_subscription(
    endpoint: object, p256dh: object, auth: object, user_agent: object
) -> Subscription:
    ep = str(endpoint or "").strip()
    if not endpoint_allowed(ep):
        raise InvalidArgumentError("Endpoint đẩy không hợp lệ.")
    k, a = str(p256dh or "").strip(), str(auth or "").strip()
    if not _B64URL.match(k) or not _B64URL.match(a):
        raise InvalidArgumentError("Khoá đăng ký đẩy không hợp lệ.")
    return Subscription(ep, k, a, " ".join(str(user_agent or "").split())[:200])


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


def safe_route(route: str) -> str:
    """Chỉ cho đường dẫn nội bộ (/vita/...): không để thông báo mở trang ngoài."""
    r = str(route or "").strip()
    return r if r.startswith("/") and not r.startswith("//") else "/vita"


def build_payload(title: str, body: str, url: str) -> str:
    return json.dumps(
        {
            "title": " ".join(str(title or "").split())[:MAX_TITLE] or "Vita ERP",
            "body": " ".join(str(body or "").split())[:MAX_BODY],
            "url": safe_route(url),
        },
        ensure_ascii=False,
    )


def push_ready(public_key: object, private_key: object) -> bool:
    return bool(str(public_key or "").strip()) and bool(str(private_key or "").strip())
