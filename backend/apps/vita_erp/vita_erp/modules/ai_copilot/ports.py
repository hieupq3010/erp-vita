"""Port ngữ cảnh cho Copilot (không import module khác). Null-object khi module nguồn tắt."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CopilotContext:
    recent_messages: Sequence[str] = ()
    customer_brief: str = ""
    kb_snippets: Sequence[str] = ()
    prices: Sequence[str] = ()
    promotions: Sequence[str] = ()


class ContextPort(Protocol):
    def build(self, conversation_id: str) -> CopilotContext: ...


class NullContext:
    def build(self, conversation_id: str) -> CopilotContext:
        return CopilotContext()
