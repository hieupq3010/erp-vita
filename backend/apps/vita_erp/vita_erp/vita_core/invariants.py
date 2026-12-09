"""Runtime assertions cho giao dịch tài chính / kho / duyệt."""

from __future__ import annotations

from .errors import InvariantViolation


def assert_invariant(condition: bool, name: str, *, correlation_id: str | None = None) -> None:
    """Ném `InvariantViolation` (không dùng `assert`, vẫn chạy khi python -O)."""
    if not condition:
        raise InvariantViolation(f"invariant failed: {name}", correlation_id=correlation_id)
