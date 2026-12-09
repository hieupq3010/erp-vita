# ruff: noqa: E501
"""Copilot gợi ý theo ngữ cảnh: chỉ dùng dữ liệu được cấp, KHÔNG tự nhắn khách, parse JSON an toàn."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, cast

from ..ports import CopilotContext
from .gateway import AiGateway, LlmRequest

ACTION_KINDS = frozenset(
    {
        "ask_phone",
        "send_order_link",
        "create_order",
        "send_payment_link",
        "call",
        "handover_manager",
    }
)
HEATS = ("Nóng", "Ấm", "Lạnh", "Spam")
MAX_MESSAGES = 16
MAX_KB = 6
MAX_PROMOS = 6
_JSON_LINE = re.compile(r"\{.*\}", re.S)
SYSTEM = (
    "Bạn là trợ lý bán hàng. Chỉ dùng dữ liệu được cấp. Không nói chữa bệnh/điều trị. Xưng em, "
    "tối đa 3 câu mỗi tin. Không tự nhắn cho khách: chỉ gợi ý để nhân viên chọn."
)
_FORMAT = 'Trả về JSON một dòng {"summary","replies":[{"text"}],"actions":[{"kind"}]}'


@dataclass(frozen=True)
class Suggestion:
    summary: str
    replies: tuple[str, ...]
    actions: tuple[str, ...]
    auto_send: bool = False  # luôn False


def build_prompt(ctx: CopilotContext) -> str:
    parts = ["Tin gần nhất:", *ctx.recent_messages[-MAX_MESSAGES:]]
    if ctx.customer_brief:
        parts += ["Hồ sơ khách:", ctx.customer_brief]
    parts += ["Kho tri thức:", *ctx.kb_snippets[:MAX_KB], "Giá/tồn:", *ctx.prices]
    parts += ["Khuyến mại:", *ctx.promotions[:MAX_PROMOS]]
    parts.append(_FORMAT)
    return "\n".join(parts)


def _items(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []  # pyright: ignore[reportUnknownVariableType]


def _pick(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, dict) else item  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]


def parse_suggestion(text: str, allowed_actions: Collection[str] = ACTION_KINDS) -> Suggestion:
    """Parse đầu ra LLM; lỗi/không hợp lệ -> gợi ý rỗng (không crash). Hành động lạ bị loại."""
    m = _JSON_LINE.search(text)
    data: Any = {}
    if m:
        try:
            data = json.loads(m.group(0))
        except ValueError:
            data = {}
    if not isinstance(data, dict):
        return Suggestion("", (), ())
    data = cast("dict[str, Any]", data)
    replies = [
        t.strip()
        for t in (_pick(r, "text") for r in _items(data.get("replies")))
        if isinstance(t, str) and t.strip()
    ]
    actions = [
        k
        for k in (_pick(a, "kind") for a in _items(data.get("actions")))
        if isinstance(k, str) and k in allowed_actions
    ]
    summary = data.get("summary")
    return Suggestion(
        summary if isinstance(summary, str) else "", tuple(replies[:3]), tuple(actions)
    )


def fallback_from_kb(ctx: CopilotContext) -> Suggestion:
    """Chưa bật AI: gợi ý từ KB, bỏ bài bắt đầu bằng "(Nội bộ)"."""
    items = [s for s in ctx.kb_snippets if not s.lstrip().startswith("(Nội bộ)")]
    return Suggestion("", tuple(items[:3]), ())


def suggest(gateway: AiGateway, ctx: CopilotContext) -> Suggestion:
    """AI tắt -> fallback KB (không ném lỗi); ngược lại gọi cổng (đã che PII + budget)."""
    if not gateway.enabled:
        return fallback_from_kb(ctx)
    resp = gateway.complete(LlmRequest(build_prompt(ctx), SYSTEM, 512), purpose="copilot")
    return parse_suggestion(resp.text)
