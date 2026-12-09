"""Port liên kết CRM (không import mod_crm). Null-object khi CRM tắt."""

from __future__ import annotations

from typing import Protocol


class CrmPort(Protocol):
    def ensure_lead(self, *, source: str, phone: str, name: str) -> str | None: ...


class NullCrm:
    def ensure_lead(self, *, source: str, phone: str, name: str) -> str | None:
        return None
