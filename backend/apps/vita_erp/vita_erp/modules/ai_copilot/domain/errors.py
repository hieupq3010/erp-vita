"""Mã lỗi riêng của mod_ai_copilot."""

from __future__ import annotations

from vita_erp.vita_core.errors import VitaError


class AiDisabledError(VitaError):
    """Kill-switch đang bật: không gọi LLM."""

    code = "ERR_AI_DISABLED"
    http_status = 403


class BudgetExceededError(VitaError):
    code = "ERR_AI_BUDGET_EXCEEDED"
    http_status = 429
