"""Verify chữ ký webhook (Zalo, Meta, Bearer tổng đài) và `redact()` log.

Mọi so sánh dùng `hmac.compare_digest`. Chữ ký thiếu/sai luôn bị từ chối (fail-closed), kể cả khi
thiếu secret.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from typing import Any

from .errors import SignatureError

_SECRET_KEYS = re.compile(
    r"(api[-_]?key|secret|signature|token|password|authorization|checksum)", re.I
)
_PHONE = re.compile(r"(?<!\d)(\+?84|0)[\s.\-]?(\d[\s.\-]?){8,9}\d(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{6,}")
_KV_SECRET = re.compile(
    r"(?i)\b(access_token|refresh_token|app_secret|secret_key|api_key|appsecret_proof)=([^&\s\"']+)"
)
MASK = "[REDACTED]"


def _to_bytes(raw: bytes | str) -> bytes:
    return raw if isinstance(raw, bytes) else raw.encode("utf-8")


def zalo_expected_signature(
    app_id: str, raw_body: bytes | str, timestamp: str, oa_secret: str
) -> str:
    body = _to_bytes(raw_body).decode("utf-8")
    digest = hashlib.sha256(f"{app_id}{body}{timestamp}{oa_secret}".encode()).hexdigest()
    return "mac=" + digest


def verify_zalo_signature(
    *, app_id: str, oa_secret: str, raw_body: bytes | str, header: str | None
) -> bool:
    """Header `X-ZEvent-Signature` == "mac=" + sha256(app_id + body + timestamp + secret)."""
    if not app_id or not oa_secret or not header:
        return False
    try:
        data = json.loads(_to_bytes(raw_body))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(data, dict):
        return False
    ts = data.get("timestamp")  # type: ignore[reportUnknownMemberType]
    if ts is None or ts == "":
        return False
    expected = zalo_expected_signature(app_id, raw_body, str(ts), oa_secret)  # pyright: ignore[reportUnknownArgumentType]
    got = header.strip()
    if not got.startswith("mac="):  # tài liệu Zalo ghi giá trị là mac, bản thật có thể kèm tiền tố
        got = "mac=" + got
    return hmac.compare_digest(expected.encode(), got.encode())


def meta_expected_signature(app_secret: str, raw_body: bytes | str) -> str:
    mac = hmac.new(app_secret.encode(), _to_bytes(raw_body), hashlib.sha256).hexdigest()
    return "sha256=" + mac


def verify_meta_signature(*, app_secret: str, raw_body: bytes | str, header: str | None) -> bool:
    """Header `X-Hub-Signature-256` == "sha256=" + HMAC_SHA256(app_secret, raw_body)."""
    if not app_secret or not header:
        return False
    expected = meta_expected_signature(app_secret, raw_body)
    return hmac.compare_digest(expected.encode(), header.strip().encode())


def verify_bearer(*, expected_token: str, header: str | None) -> bool:
    """Webhook tổng đài: `Authorization: Bearer <token>`."""
    if not expected_token or not header:
        return False
    parts = header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    return hmac.compare_digest(parts[1].encode(), expected_token.encode())


def require(ok: bool, what: str) -> None:
    if not ok:
        raise SignatureError(f"Chữ ký {what} không hợp lệ")


def verify_meta_challenge(
    *, mode: str | None, token: str | None, expected_token: str, challenge: str
) -> str | None:
    """GET verify của Meta: trả `hub.challenge` nếu hợp lệ, ngược lại None."""
    if mode != "subscribe" or not expected_token or not token:
        return None
    if not hmac.compare_digest(token.encode(), expected_token.encode()):
        return None
    return challenge


def redact_text(text: str) -> str:
    out = _BEARER.sub(lambda m: f"{m.group(1)} {MASK}", text)
    out = _KV_SECRET.sub(lambda m: f"{m.group(1)}={MASK}", out)
    out = _EMAIL.sub("[EMAIL]", out)
    return _PHONE.sub("[SĐT]", out)


def redact(value: Any) -> Any:
    """Che secret (theo tên khoá) và PII (SĐT/email) khỏi dữ liệu trước khi ghi log."""
    if isinstance(value, Mapping):
        res: dict[str, Any] = {}
        for k, v in value.items():  # pyright: ignore[reportUnknownVariableType]
            key = str(k)  # pyright: ignore[reportUnknownArgumentType]
            res[key] = MASK if _SECRET_KEYS.search(key) else redact(v)
        return res
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, bytes):
        return redact_text(value.decode("utf-8", "replace"))
    if isinstance(value, str):
        return redact_text(value)
    return value
