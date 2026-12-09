"""Số đo yêu cầu (thuần): cửa sổ trượt có giới hạn, tổng hợp 2xx/4xx/5xx + p50/p95, kiểm token.

Không import frappe. Cửa sổ nằm trong bộ nhớ từng tiến trình (mỗi worker một bản): đủ cho canary
quan sát tỷ lệ lỗi/độ trễ; muốn số liệu toàn site thì Prometheus gộp theo worker ở phía ops.
"""

from __future__ import annotations

import hmac
import threading
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

DEFAULT_MAX_SAMPLES = 5000
DEFAULT_WINDOW_SECONDS = 300.0


@dataclass(frozen=True)
class Sample:
    ts: float  # giây (time.time)
    status: int
    latency_ms: float


def status_class(status: int) -> str:
    """'2xx' | '4xx' | '5xx' | 'other' (1xx/3xx/mã lạ)."""
    if 200 <= status < 300:
        return "2xx"
    if 400 <= status < 500:
        return "4xx"
    if 500 <= status < 600:
        return "5xx"
    return "other"


def percentile(sorted_values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank trên dãy đã sắp xếp tăng dần; dãy rỗng -> None."""
    n = len(sorted_values)
    if n == 0:
        return None
    pct = min(max(pct, 0.0), 100.0)
    # nearest-rank bằng số nguyên: pct * n / 100 làm tròn lên, không lệch ở biên do float
    rank = max(1, -(-round(pct * 1000) * n // 100_000))
    return sorted_values[rank - 1]


def aggregate(samples: Iterable[Sample]) -> dict[str, Any]:
    counts = {"2xx": 0, "4xx": 0, "5xx": 0, "other": 0}
    latencies: list[float] = []
    for s in samples:
        counts[status_class(s.status)] += 1
        latencies.append(max(0.0, s.latency_ms))
    latencies.sort()
    p50 = percentile(latencies, 50)
    p95 = percentile(latencies, 95)
    return {
        "requests": {"total": len(latencies), **counts},
        "latency_ms": {
            "p50": None if p50 is None else round(p50, 3),
            "p95": None if p95 is None else round(p95, 3),
        },
    }


class RollingWindow:
    """Hàng đợi vòng có giới hạn số mẫu và tuổi mẫu; an toàn đa luồng."""

    def __init__(
        self,
        max_samples: int = DEFAULT_MAX_SAMPLES,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
    ) -> None:
        if max_samples <= 0 or window_seconds <= 0:
            raise ValueError("max_samples and window_seconds must be positive")
        self._window = window_seconds
        self._items: deque[Sample] = deque(maxlen=max_samples)
        self._lock = threading.Lock()

    def record(self, status: int, latency_ms: float, ts: float) -> None:
        with self._lock:
            self._items.append(Sample(ts, int(status), float(latency_ms)))

    def snapshot(self, now: float) -> list[Sample]:
        """Các mẫu còn trong cửa sổ (ts >= now - window)."""
        cutoff = now - self._window
        with self._lock:
            return [s for s in self._items if s.ts >= cutoff]

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def token_matches(supplied: str | None, expected: str | None) -> bool:
    """So sánh hằng thời gian. Token cấu hình rỗng -> luôn từ chối (không có chế độ mở)."""
    if not expected or not supplied:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
