"""Port liên module + null-object fallback khi module đích tắt (module không import chéo nhau)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from .registry import effective_state


@dataclass(frozen=True)
class ApprovalOutcome:
    approved: bool
    pending: bool
    reason: str = ""


class ApprovalPort(Protocol):
    def request(
        self, doctype: str, name: str, amount: Decimal, requester: str
    ) -> ApprovalOutcome: ...


class DirectApproval:
    """Fallback khi mod_approvals tắt: chứng từ đi thẳng luồng xác nhận chuẩn."""

    def request(
        self,
        doctype: str,
        name: str,
        amount: Decimal,
        requester: str,
    ) -> ApprovalOutcome:
        return ApprovalOutcome(approved=True, pending=False, reason=f"direct:{doctype}")


class Ports:
    """Tra cứu port theo trạng thái module hiệu lực; tắt -> trả null-object."""

    def __init__(self, requested: Mapping[str, bool]) -> None:
        self._on = effective_state(requested)
        self._approval_impl: Callable[[], ApprovalPort] | None = None

    def register_approval(self, factory: Callable[[], ApprovalPort]) -> None:
        self._approval_impl = factory

    @property
    def approval(self) -> ApprovalPort:
        if self._on.get("mod_approvals", False) and self._approval_impl is not None:
            return self._approval_impl()
        return DirectApproval()
