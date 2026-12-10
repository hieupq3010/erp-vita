"""Dịch vụ AI/Copilot (ORM Frappe + HTTP Anthropic). Secret chỉ từ ENV; mọi prompt qua AiGateway."""

from __future__ import annotations

import json
import os
import urllib.request
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, get_setting, write_audit

from ..domain.copilot import suggest as _suggest
from ..domain.gateway import AiGateway, LlmRequest, LlmResponse, Pricing, estimate_tokens
from ..ports import ContextPort, NullContext

M = "mod_ai_copilot"
USAGE = "Vita AI Usage Log"
_ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


class AnthropicProvider:
    """Provider thật: key chỉ từ ENV `ANTHROPIC_API_KEY`; prompt đã được che PII bởi AiGateway."""

    name = "anthropic"

    def __init__(self, model: str) -> None:
        self._model = model

    def complete(self, request: LlmRequest) -> LlmResponse:
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        body = json.dumps(
            {
                "model": self._model,
                "max_tokens": request.max_tokens,
                "system": request.system,
                "messages": [{"role": "user", "content": request.prompt}],
            }
        ).encode()
        req = urllib.request.Request(  # URL https cố định, không nhận từ người dùng
            _ANTHROPIC_URL,
            data=body,
            method="POST",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            data: dict[str, Any] = json.loads(r.read())
        text = "".join(b.get("text", "") for b in data.get("content", []))
        u = data.get("usage", {})
        return LlmResponse(
            text,
            int(u.get("input_tokens", estimate_tokens(request.prompt))),
            int(u.get("output_tokens", estimate_tokens(text))),
        )


def _period() -> str:
    return date.today().strftime("%Y-%m")


def _spent(period: str) -> Decimal:
    # v16 chặn hàm SQL dạng chuỗi trong fields: cộng bằng Decimal phía Python.
    rows = frappe.get_all(USAGE, filters={"period": period}, fields=["cost"])
    return sum((Decimal(str(r.get("cost") or 0)) for r in rows), Decimal(0))


def build_gateway() -> AiGateway:
    period = _period()
    return AiGateway(
        provider=AnthropicProvider(str(get_setting("ai_model") or "claude-haiku-5-5")),
        pricing=Pricing(
            Decimal(str(get_setting("ai_price_in_per_1k") or "0.001")),
            Decimal(str(get_setting("ai_price_out_per_1k") or "0.005")),
        ),
        budget_cap=Decimal(str(get_setting("ai_budget_cap") or "0")),
        period=period,
        enabled=bool(int(get_setting("ai_enabled") or 0)),
        spent=_spent(period),
    )


def _log(g: AiGateway, before: int) -> None:
    for e in g.usage[before:]:
        frappe.get_doc(
            {
                "doctype": USAGE,
                "period": e.period,
                "provider": e.provider,
                "purpose": e.purpose,
                "input_tokens": e.input_tokens,
                "output_tokens": e.output_tokens,
                "cost": str(e.cost),
                "prompt_sent": e.prompt_sent,
            }
        ).insert(ignore_permissions=True)


def settings_status() -> dict[str, Any]:
    check(M, "read")
    g = build_gateway()
    return {
        "enabled": g.enabled,
        "period": g.period,
        "budget_cap": str(g.budget_cap),
        "spent": str(g.spent),
    }


def simulate(prompt: str) -> dict[str, Any]:
    check(M, "read")
    r = build_gateway().simulate(LlmRequest(prompt))
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()}


def copilot_suggest(conversation_id: str, ctx_port: ContextPort | None = None) -> dict[str, Any]:
    check(M, "read")
    g = build_gateway()
    ctx = (ctx_port or NullContext()).build(conversation_id)
    n = len(g.usage)
    s = _suggest(g, ctx)
    _log(g, n)
    write_audit(USAGE, conversation_id, "copilot_suggest", {"replies": len(s.replies)})
    return {
        "summary": s.summary,
        "replies": list(s.replies),
        "actions": list(s.actions),
        "auto_send": False,
    }
