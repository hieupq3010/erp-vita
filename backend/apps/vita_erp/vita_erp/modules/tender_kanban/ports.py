# ruff: noqa: E501
"""TenderPort: mọi thao tác dữ liệu gói thầu của kanban đi qua đây.

Protocol riêng của module (KHÔNG import tender_moq). Module nguồn tắt (mod_tender_moq) -> null-object:
đọc trả rỗng, ghi bị từ chối bằng ModuleDisabledError (403), không im lặng bỏ qua.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from vita_erp.vita_core.errors import ModuleDisabledError
from vita_erp.vita_core.registry import effective_state

from .domain.kanban import MovePlan, TenderCard

SOURCE_MODULE = "mod_tender_moq"


class TenderPort(Protocol):
    def list_cards(self) -> Sequence[TenderCard]: ...
    def get_card(self, name: str) -> TenderCard: ...
    def can_write(self, name: str, actor: str) -> bool:
        """Quyền kéo = quyền ghi gói thầu (do nguồn quyết định, không suy ở FE)."""
        ...

    def apply_move(self, name: str, plan: MovePlan, actor: str) -> None:
        """Ghi status + giai đoạn đồng bộ; nguồn tự khoá dòng (FOR UPDATE)."""
        ...


class NullTenderPort:
    def list_cards(self) -> Sequence[TenderCard]:
        return ()

    def get_card(self, name: str) -> TenderCard:
        raise ModuleDisabledError(f"{SOURCE_MODULE} disabled: tender {name} unavailable")

    def can_write(self, name: str, actor: str) -> bool:
        return False

    def apply_move(self, name: str, plan: MovePlan, actor: str) -> None:
        raise ModuleDisabledError(f"{SOURCE_MODULE} disabled: cannot move tender")


_factory: Callable[[], TenderPort] | None = None


def register(factory: Callable[[], TenderPort]) -> None:
    global _factory
    _factory = factory


def is_registered() -> bool:
    return _factory is not None


def reset_registry() -> None:
    global _factory
    _factory = None


def tender_port(requested: Mapping[str, bool]) -> TenderPort:
    if effective_state(requested).get(SOURCE_MODULE, False) and _factory is not None:
        return _factory()
    return NullTenderPort()
