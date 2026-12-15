"""Port của mod_projects sang kênh chat dự án (thực tế là mod_collab) + null-object.

mod_projects KHÔNG import collab. Adapter Frappe nằm ở `vita_erp.composition_projects` (composition root),
nạp mặc định bằng importlib. Chat tắt hoặc chưa có adapter -> null-object trả rỗng, không crash.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, cast

from vita_erp.vita_core.registry import effective_state

TARGET_MODULE = "mod_collab"
DEFAULT_FACTORY = "vita_erp.composition_projects:build_project_channels"


class ProjectChannelPort(Protocol):
    def ensure_channel(
        self, project: str, title: str, members: Sequence[str], existing: str
    ) -> str:
        """Tạo kênh chat dự án nếu chưa có (`existing` rỗng/không còn tồn tại), đồng bộ thành viên; trả mã kênh."""
        ...


class NullProjectChannels:
    def ensure_channel(
        self, project: str, title: str, members: Sequence[str], existing: str
    ) -> str:
        return ""


def project_channel_port(requested: Mapping[str, bool]) -> ProjectChannelPort:
    on = effective_state(requested).get(TARGET_MODULE, bool(requested.get(TARGET_MODULE, False)))
    if not on:
        return NullProjectChannels()
    mod, _, attr = DEFAULT_FACTORY.partition(":")
    try:
        fn: Any = getattr(importlib.import_module(mod), attr)
    except (ImportError, AttributeError):
        return NullProjectChannels()
    return cast(Callable[[], ProjectChannelPort], fn)()
