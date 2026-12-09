"""Quan sát: request id, log JSON ẩn PII/token, tổng hợp health. Thuần, không phụ thuộc frappe."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any

REDACTED = "[REDACTED]"

# Tên khoá nhạy cảm (không phân biệt hoa thường); "session id" nhận cả session_id/session-id.
_KEY_WORDS = (
    r"passw(?:or)?d|passwd|pwd|token|api[\s_-]?key|secret|authorization|set-cookie|cookie"
    r"|csrf|session[\s_-]?id|private[\s_-]?key|access[\s_-]?key|credential|jwt"
    r"|(?<![a-z])otp(?![a-z])"
)
# Khoá của dict: khớp ở bất kỳ vị trí nào trong tên, hoặc đúng "sid"
_SECRET_KEY = re.compile(rf"(?:{_KEY_WORDS})|^sid$", re.I)

# Định danh có chứa từ khoá (db_password, X-CSRF-Token, session_id...)
_IDENT = rf"[\w.-]*(?:{_KEY_WORDS})[\w.-]*"
# Header chiếm cả dòng: giá trị có thể chứa khoảng trắng/dấu chấm phẩy (Cookie: a=1; b=2).
_HEADER_LINE = re.compile(
    r"(?<![\"'\w])((?:proxy-)?authorization|set-cookie|cookie)"
    r"(\s*:[ \t]*+)(?!\[REDACTED\])[^\r\n]*",
    re.I,
)
# "key": "value" / 'key'='value' / key = "value có khoảng trắng" (giá trị trong dấu nháy)
_QUOTED_KV = re.compile(
    rf"(?P<kq>[\"']?)(?P<key>{_IDENT})(?P=kq)(?P<sep>\s*[:=]\s*)(?P<q>[\"'])"
    r"(?:\\.|(?!(?P=q))[^\\])*(?P=q)",
    re.I,
)
# key=value / key: value không nháy; nuốt tiền tố scheme (Bearer xxx) và nháy mở bị cụt
_PLAIN_KV = re.compile(
    rf"(?P<key>{_IDENT})(?P<sep>\s*[:=]\s*)"
    r"(?:(?:bearer|basic|digest|token)\s+)?[\"']?(?!\[REDACTED\])[^\s,;&\"'}\]]+",
    re.I,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# Số điện thoại VN: bắt đầu bằng +84 hoặc 0, đúng 9-10 chữ số sau đó (dấu cách/chấm/gạch được phép
# giữa các số); không ăn số tiền như 5000000000 hay "1 500 000 000" (không mở đầu bằng 0/+84, và
# không cắt giữa một dãy số dài hơn).
_PHONE = re.compile(r"(?<![\w.,+-])(?:\+84|0)(?:[ .-]?\d){9,10}(?![\w]|[.,]\d)")

_REQUEST_ID_OK = re.compile(r"[A-Za-z0-9._-]{1,64}")
_request_id_var: ContextVar[str | None] = ContextVar("vita_request_id", default=None)


def new_request_id() -> str:
    return uuid.uuid4().hex


def sanitize_request_id(raw: str | None) -> str:
    """X-Request-ID đến từ client: giữ nếu <=64 ký tự thuộc [A-Za-z0-9._-], ngược lại sinh uuid4.

    Chặn ký tự điều khiển/xuống dòng (log injection, header splitting) và chuỗi quá dài.
    """
    if raw is not None and _REQUEST_ID_OK.fullmatch(raw):
        return raw
    return str(uuid.uuid4())


def set_request_id(value: str | None) -> None:
    _request_id_var.set(value)


def get_request_id() -> str | None:
    return _request_id_var.get()


def _mask_text(text: str) -> str:
    text = _HEADER_LINE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)
    text = _QUOTED_KV.sub(
        lambda m: (
            f"{m.group('kq')}{m.group('key')}{m.group('kq')}{m.group('sep')}"
            f"{m.group('q')}{REDACTED}{m.group('q')}"
        ),
        text,
    )
    text = _PLAIN_KV.sub(lambda m: f"{m.group('key')}{m.group('sep')}{REDACTED}", text)
    return _PHONE.sub(REDACTED, _EMAIL.sub(REDACTED, text))


def redact(value: Any, key: str = "") -> Any:
    """Che giá trị nhạy cảm: theo tên khoá (dict lồng nhau) và theo mẫu trong chuỗi tự do.

    Chuỗi tự do: `key=value`, `key: value`, `"key":"value"`, `Authorization: Bearer x`,
    dòng Cookie/Set-Cookie. Email và số điện thoại cũng bị che.
    """
    if _SECRET_KEY.search(key):
        return REDACTED
    if isinstance(value, Mapping):
        return {str(k): redact(v, str(k)) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if isinstance(value, list | tuple | set | frozenset):
        return [redact(v, key) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, bytes):
        return _mask_text(value.decode("utf-8", errors="replace"))
    if isinstance(value, str):
        return _mask_text(value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "msg": redact(record.getMessage()),
            "logger": record.name,
            # record.request_id (extra=) ưu tiên; không có thì lấy từ ngữ cảnh yêu cầu hiện tại
            "request_id": getattr(record, "request_id", None) or get_request_id(),
        }
        extra = getattr(record, "ctx", None)
        if extra:
            payload["ctx"] = redact(extra)
        return json.dumps(payload, ensure_ascii=False, default=str)


def aggregate_health(
    checks: Mapping[str, bool],
    active_modules: list[str],
    canary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    ok = all(checks.values())
    out: dict[str, Any] = {
        "status": "ok" if ok else "degraded",
        "checks": dict(checks),
        "active_modules": active_modules,
    }
    if canary is not None:
        out["canary"] = dict(canary)
    return out
