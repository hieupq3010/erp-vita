# ruff: noqa: E501
"""Che PII và secret TRƯỚC khi gửi LLM ngoài: SĐT, email, CCCD, số tài khoản, số thẻ, API key."""

from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CARD = re.compile(r"(?<!\d)(?:\d[ \-.]?){12,18}\d(?!\d)")
_CCCD = re.compile(r"(?<!\d)\d{12}(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)[\s.\-]?(?:\d[\s.\-]?){8,9}\d(?!\d)")
_ACCOUNT = re.compile(r"(?<!\d)\d{8,19}(?!\d)")
_SECRET_TOKEN = re.compile(r"\b(?:sk|pk|rk|xox[abp])[-_][A-Za-z0-9_\-]{10,}")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
_KV_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|access_token|refresh_token|secret(?:_key)?|password|x-api-key)\s*[=:]\s*[^\s&\"',]+"
)


def redact_secrets(text: str) -> str:
    out = _BEARER.sub(lambda m: f"{m.group(1)} [SECRET]", text)
    out = _KV_SECRET.sub("[SECRET]", out)
    return _SECRET_TOKEN.sub("[SECRET]", out)


def redact_pii(text: str) -> str:
    """Thay PII/secret bằng nhãn. Thứ tự quan trọng: email -> thẻ -> CCCD -> SĐT -> số tài khoản."""
    out = redact_secrets(text)
    out = _EMAIL.sub("[EMAIL]", out)
    out = _CARD.sub("[THẺ]", out)
    out = _CCCD.sub("[CCCD]", out)
    out = _PHONE.sub("[SĐT]", out)
    return _ACCOUNT.sub("[TÀI KHOẢN]", out)
