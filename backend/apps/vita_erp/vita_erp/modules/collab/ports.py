# ruff: noqa: E501
"""Port của mod_collab sang module tạo việc (thực tế là mod_projects) + null-object.

mod_collab KHÔNG import projects. Composition root đăng ký factory thật bằng `register_work_items`,
hoặc được nạp mặc định bằng importlib từ `vita_erp.composition_collab` (adapter Frappe ORM).
Module đích tắt hoặc chưa có adapter -> null-object trả ref rỗng (không tạo gì, không crash).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any, Protocol, cast

from vita_erp.vita_core.registry import effective_state

TARGET_MODULE = "mod_projects"
DEFAULT_FACTORY = "vita_erp.composition_collab:build_work_items"


class WorkItemPort(Protocol):
    def create_work_item(
        self, key: str, title: str, assignee: str, assigned_by: str, due: date | None,
        link_doctype: str, link_name: str,
    ) -> str:  # fmt: skip
        """BẮT BUỘC idempotent theo `key`: gọi lại cùng key trả cùng mã việc. Luôn bật duyệt kết quả."""
        ...

    def work_item_statuses(self, refs: Sequence[str]) -> Mapping[str, str]:
        """Trạng thái hiện tại của các việc đã sinh (mã việc -> Open/Working/Pending Review/Completed/Cancelled).
        Mã không còn tồn tại thì vắng mặt trong kết quả."""
        ...


class NullWorkItems:
    def create_work_item(
        self, key: str, title: str, assignee: str, assigned_by: str, due: date | None,
        link_doctype: str, link_name: str,
    ) -> str:  # fmt: skip
        return ""

    def work_item_statuses(self, refs: Sequence[str]) -> Mapping[str, str]:
        return {}


_factory: Callable[[], object] | None = None


def register_work_items(factory: Callable[[], object]) -> None:
    global _factory
    _factory = factory


def reset_registry() -> None:
    global _factory
    _factory = None


def _default_factory() -> Callable[[], object] | None:
    mod, _, attr = DEFAULT_FACTORY.partition(":")
    try:
        fn: Any = getattr(importlib.import_module(mod), attr)
    except (ImportError, AttributeError):
        return None
    return cast(Callable[[], object], fn)


def work_item_port(requested: Mapping[str, bool]) -> WorkItemPort:
    on = effective_state(requested).get(TARGET_MODULE, bool(requested.get(TARGET_MODULE, False)))
    factory = _factory or _default_factory()
    if on and factory is not None:
        return cast(WorkItemPort, factory())
    return NullWorkItems()
