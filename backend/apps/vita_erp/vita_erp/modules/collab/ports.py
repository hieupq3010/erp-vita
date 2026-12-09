# ruff: noqa: E501
"""Port của mod_collab sang module tạo việc (thực tế là mod_projects) + null-object.

mod_collab KHÔNG import projects. Composition root đăng ký factory thật bằng `register_work_items`.
Module đích tắt hoặc chưa đăng ký -> null-object trả ref rỗng (không tạo gì, không crash).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Protocol, cast

from vita_erp.vita_core.registry import effective_state

TARGET_MODULE = "mod_projects"


class WorkItemPort(Protocol):
    def create_work_item(
        self, key: str, title: str, assignee: str, assigned_by: str, due: date | None,
        link_doctype: str, link_name: str,
    ) -> str:  # fmt: skip
        """BẮT BUỘC idempotent theo `key`: gọi lại cùng key trả cùng mã việc. Luôn bật duyệt kết quả."""
        ...


class NullWorkItems:
    def create_work_item(
        self, key: str, title: str, assignee: str, assigned_by: str, due: date | None,
        link_doctype: str, link_name: str,
    ) -> str:  # fmt: skip
        return ""


_factory: Callable[[], object] | None = None


def register_work_items(factory: Callable[[], object]) -> None:
    global _factory
    _factory = factory


def reset_registry() -> None:
    global _factory
    _factory = None


def work_item_port(requested: Mapping[str, bool]) -> WorkItemPort:
    on = effective_state(requested).get(TARGET_MODULE, bool(requested.get(TARGET_MODULE, False)))
    if on and _factory is not None:
        return cast(WorkItemPort, _factory())
    return NullWorkItems()
