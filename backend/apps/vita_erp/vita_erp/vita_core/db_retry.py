"""Thử lại nguyên khối khi MariaDB báo xung đột khoá (errno 1020 snapshot, 1213 deadlock).

MariaDB 11.8 bật `innodb_snapshot_isolation`: giao dịch giữ ảnh chụp cũ mà chạm dòng đã bị giao dịch
khác sửa sẽ nhận 1020 "Record has changed since last read". Cách duy nhất: rollback rồi chạy lại
TOÀN BỘ khối (ảnh chụp mới). Chỉ lớp NGOÀI CÙNG được thử lại — lớp lồng nhau để lỗi nổi lên, vì
rollback ở giữa chừng sẽ xoá ghi đã làm của khối bao ngoài mà không chạy lại chúng.
"""

from __future__ import annotations

import functools
import random
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

import frappe  # type: ignore[import-not-found]

F = TypeVar("F", bound=Callable[..., Any])

MAX_ATTEMPTS = 5
RETRY_ERRNOS = frozenset({1020, 1213})
_state = threading.local()


def is_lock_conflict(exc: BaseException) -> bool:
    """Lỗi xung đột khoá/ảnh chụp: QueryDeadlockError của Frappe hoặc OperationalError 1020/1213."""
    if isinstance(exc, getattr(frappe, "QueryDeadlockError", ())):
        return True
    args = getattr(exc, "args", ())
    return bool(args) and isinstance(args[0], int) and args[0] in RETRY_ERRNOS


def backoff_seconds(attempt: int, rng: random.Random | None = None) -> float:
    """Chờ 20-100 ms có jitter, tăng dần theo lần thử (attempt bắt đầu từ 1)."""
    r = rng or random
    top = min(0.1, 0.02 * attempt + 0.02)
    return float(r.uniform(0.02, top))


def retry_on_lock_conflict(fn: F) -> F:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if getattr(_state, "depth", 0) > 0:
            return fn(*args, **kwargs)  # lớp lồng nhau: không tự rollback
        _state.depth = 1
        try:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:
                    if not is_lock_conflict(exc) or attempt == MAX_ATTEMPTS:
                        raise
                    frappe.db.rollback()  # type: ignore[no-any-return]  # pyright: ignore[reportUnknownMemberType]
                    time.sleep(backoff_seconds(attempt))
        finally:
            _state.depth = 0
        raise AssertionError("unreachable")  # pragma: no cover

    return wrapper  # type: ignore[return-value]
