"""Nội dung bản ghi audit (thuần): một dòng JSON ổn định, đã che dữ liệu nhạy cảm.

Ghi xuống DB nằm ở `frappe_api.write_audit` (Comment loại Info trên chứng từ liên quan).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from .errors import InvalidArgumentError
from .observability import redact

MAX_REASON = 500


def clean_reason(reason: str | None, *, required: bool) -> str:
    """Lý do do người dùng nhập: bỏ khoảng trắng thừa, cắt tối đa MAX_REASON ký tự."""
    text = " ".join(str(reason or "").split())
    if required and not text:
        raise InvalidArgumentError("reason is required")
    return text[:MAX_REASON]


def format_audit(action: str, actor: str, detail: Mapping[str, Any] | None = None) -> str:
    """JSON một dòng {action, actor, detail}; detail đi qua redact() nên không lộ token/mật khẩu."""
    payload: dict[str, Any] = {
        "vita_audit": action,
        "actor": actor,
        "detail": redact(dict(detail or {})),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
