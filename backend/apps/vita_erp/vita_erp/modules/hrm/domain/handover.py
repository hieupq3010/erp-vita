"""Bàn giao việc khi nghỉ phép (thuần): kiểm người nhận và điều kiện trả việc."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from typing import cast

from vita_erp.vita_core.errors import InvalidArgumentError

MAX_NOTE = 300


def clean_handover(to_user: str, note: str, me: str) -> tuple[str, str]:
    """(người nhận, ghi chú); rỗng cả hai = không bàn giao. Không được tự bàn giao cho mình."""
    target = str(to_user or "").strip()
    text = " ".join(str(note or "").split())
    if not target:
        if text:
            raise InvalidArgumentError("Có ghi chú bàn giao thì cần chọn người nhận")
        return "", ""
    if target == me:
        raise InvalidArgumentError("Không thể bàn giao công việc cho chính mình")
    if len(text) > MAX_NOTE:
        raise InvalidArgumentError(f"Ghi chú bàn giao tối đa {MAX_NOTE} ký tự")
    return target, text


def parse_items(raw: str | None) -> list[str]:
    try:
        data: object = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(x) for x in cast("list[object]", data)] if isinstance(data, list) else []


def due_for_return(
    status: str, to_date: date, returned: bool, items: Sequence[str], today: date
) -> bool:
    """Trả việc khi đơn đã duyệt, kỳ nghỉ đã kết thúc (ngày cuối còn tính là đang nghỉ), có việc đã chuyển, chưa trả."""
    return status == "Approved" and not returned and bool(items) and to_date < today
