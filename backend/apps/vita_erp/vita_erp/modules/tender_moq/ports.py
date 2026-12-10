"""Port AI của mod_tender_moq: đọc PDF thầu, bóc tách công văn, diễn giải rủi ro.

KHÔNG import `ai_copilot`. Adapter thật nằm ở composition root (`vita_erp.composition_tender_ai`), nạp bằng
importlib. Module `ai_copilot` tắt (hoặc không có adapter) -> null-object: `available()` trả lý do, mọi lệnh
gọi bị từ chối bằng ERR_AI_UNAVAILABLE. Không bao giờ giả kết quả.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import Any, Protocol

from .domain.errors import AiUnavailableError

DEFAULT_AI_FACTORY = "vita_erp.composition_tender_ai:build_tender_ai"
OFF_REASON = "Module AI Copilot đang tắt"


class TenderAiPort(Protocol):
    def available(self) -> tuple[bool, str]:
        """(sẵn sàng?, lý do khi chưa sẵn sàng)."""
        ...

    def extract_contract(self, text: str) -> dict[str, Any]: ...

    def parse_dispatch(self, text: str) -> dict[str, Any]: ...

    def narrate(self, facts: Sequence[str]) -> str: ...


class NullTenderAi:
    def available(self) -> tuple[bool, str]:
        return False, OFF_REASON

    def extract_contract(self, text: str) -> dict[str, Any]:
        raise AiUnavailableError(OFF_REASON)

    def parse_dispatch(self, text: str) -> dict[str, Any]:
        raise AiUnavailableError(OFF_REASON)

    def narrate(self, facts: Sequence[str]) -> str:
        raise AiUnavailableError(OFF_REASON)


def tender_ai() -> TenderAiPort:
    """Adapter ở composition root; không có thì null-object."""
    try:
        mod, _, fn = DEFAULT_AI_FACTORY.partition(":")
        port: TenderAiPort = getattr(importlib.import_module(mod), fn)()
        return port
    except ImportError:
        return NullTenderAi()
