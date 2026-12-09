"""Quan sát: request id, log JSON ẩn PII/token, tổng hợp health. Thuần, không phụ thuộc frappe."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Mapping
from typing import Any

_SECRET_KEY = re.compile(
    r"(passw(or)?d|passwd|pwd|token|secret|authorization|api[_-]?key|cookie)", re.I
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(\+?\d[\d .-]{8,}\d)(?!\d)")
_KV = re.compile(r"(?i)\b(passw(?:or)?d|pwd|token|secret|api[_-]?key|authorization)\s*[=:]\s*\S+")
REDACTED = "[REDACTED]"


def new_request_id() -> str:
    return uuid.uuid4().hex


def redact(value: Any, key: str = "") -> Any:
    if _SECRET_KEY.search(key):
        return REDACTED
    if isinstance(value, Mapping):
        return {str(k): redact(v, str(k)) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if isinstance(value, (list, tuple)):
        return [redact(v, key) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, str):
        value = _KV.sub(lambda m: f"{m.group(1)}={REDACTED}", value)
        return _PHONE.sub(REDACTED, _EMAIL.sub(REDACTED, value))
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "msg": redact(record.getMessage()),
            "logger": record.name,
            "request_id": getattr(record, "request_id", None),
        }
        extra = getattr(record, "ctx", None)
        if extra:
            payload["ctx"] = redact(extra)
        return json.dumps(payload, ensure_ascii=False, default=str)


def aggregate_health(checks: Mapping[str, bool], active_modules: list[str]) -> dict[str, Any]:
    ok = all(checks.values())
    return {
        "status": "ok" if ok else "degraded",
        "checks": dict(checks),
        "active_modules": active_modules,
    }
