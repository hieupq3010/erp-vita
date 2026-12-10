# pyright: basic
"""Ngữ cảnh yêu cầu HTTP: X-Request-ID, đo độ trễ/mã trạng thái cho /metrics.

Móc vào `hooks.py` (`before_request` / `after_request`). Hook không bao giờ làm hỏng yêu cầu:
mọi lỗi nội bộ ở đây bị nuốt (chỉ mất số đo, không mất phản hồi).
Logic thuần nằm ở observability.py và metrics.py; file này chỉ nối với frappe.local và werkzeug.
"""

from __future__ import annotations

import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from .metrics import RollingWindow
from .observability import sanitize_request_id, set_request_id

HEADER = "X-Request-ID"
WINDOW = RollingWindow()  # mỗi tiến trình một cửa sổ, giới hạn số mẫu và tuổi mẫu


def before_request(*_a: Any, **_kw: Any) -> None:
    try:
        rid = sanitize_request_id(frappe.get_request_header(HEADER))
        frappe.local.vita_request_id = rid
        frappe.local.vita_request_started = time.perf_counter()
        set_request_id(rid)
    except Exception:  # quan sát không được phá yêu cầu
        pass


def after_request(response: Any = None, request: Any = None, **_kw: Any) -> None:
    try:
        rid = getattr(frappe.local, "vita_request_id", None) or sanitize_request_id(None)
        if response is not None:
            response.headers[HEADER] = rid
            retry_after = getattr(frappe.local, "vita_retry_after", None)
            if (
                int(response.status_code) == 429
                and isinstance(retry_after, int)
                and retry_after > 0
            ):
                response.headers["Retry-After"] = str(retry_after)
            started = getattr(frappe.local, "vita_request_started", None)
            if started is not None:
                latency_ms = (time.perf_counter() - started) * 1000.0
                WINDOW.record(int(response.status_code), latency_ms, time.time())
    except Exception:
        pass
    finally:
        set_request_id(None)
