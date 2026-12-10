"""Adapter composition root: Port AI của `tender_moq` trên cổng LLM của `ai_copilot`.

`tender_moq` không import `ai_copilot`; file này (ngoài `modules/`) nối hai module. Mọi prompt đi qua
`AiGateway` (kill-switch, ngân sách theo kỳ, che PII, usage log). `frappe` và `ai_copilot` chỉ import trễ
để file vẫn import được khi chạy test thuần.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

_CONTRACT_SYSTEM = (
    "Bạn đọc văn bản hợp đồng thầu thiết bị y tế. Chỉ trích xuất dữ liệu có trong văn bản, không suy đoán. "
    "Trả về đúng MỘT đối tượng JSON."
)
_CONTRACT_FORMAT = (
    '{"contract_no","bid_decision_no","start_date":"YYYY-MM-DD","end_date":"YYYY-MM-DD",'
    '"min_shelf_life_months","min_shelf_life_ratio":0..1,"delivery_sla_days",'
    '"items":[{"item","qty","unit_price"}]}'
)
_DISPATCH_SYSTEM = (
    "Bạn bóc tách công văn gọi hàng của bệnh viện. Chỉ trích xuất dữ liệu có trong văn bản. "
    "Trả về đúng MỘT đối tượng JSON."
)
_DISPATCH_FORMAT = '{"doc_ref","delivery_date":"YYYY-MM-DD","items":[{"item","qty"}]}'
_NARRATE_SYSTEM = (
    "Bạn là trợ lý điều phối thầu và mua hàng. Chỉ dùng các dữ kiện được cấp, tối đa 4 câu, tiếng Việt, "
    "nêu việc cần làm trước. Không bịa số liệu."
)


class GatewayTenderAi:
    """TenderAiPort trên AiGateway của ai_copilot."""

    def _gateway(self) -> Any:
        from vita_erp.modules.ai_copilot.services import build_gateway

        return build_gateway()

    def available(self) -> tuple[bool, str]:
        from vita_erp.modules.tender_moq.ports import OFF_REASON
        from vita_erp.modules.tender_moq.services.common import AI_MODULE, module_on

        if not module_on(AI_MODULE):
            return False, OFF_REASON
        g = self._gateway()
        if not g.enabled:
            return False, "AI đang tắt trong Cài đặt (kill-switch ai_enabled)"
        if g.spent >= g.budget_cap:
            return False, "Đã hết ngân sách AI của kỳ này"
        return True, ""

    def _complete(self, system: str, prompt: str, purpose: str) -> str:
        from vita_erp.modules.ai_copilot.domain.gateway import LlmRequest
        from vita_erp.modules.ai_copilot.services import _log  # pyright: ignore[reportPrivateUsage]

        g = self._gateway()
        before = len(g.usage)
        resp = g.complete(LlmRequest(prompt, system, 1024), purpose=purpose)
        _log(g, before)
        text: str = resp.text
        return text

    def extract_contract(self, text: str) -> dict[str, Any]:
        from vita_erp.modules.tender_moq.domain.ai_parse import parse_contract

        out = self._complete(
            _CONTRACT_SYSTEM,
            f"Văn bản:\n{text[:12000]}\nĐịnh dạng: {_CONTRACT_FORMAT}",
            "tender_contract",
        )
        return parse_contract(out)

    def parse_dispatch(self, text: str) -> dict[str, Any]:
        from vita_erp.modules.tender_moq.domain.ai_parse import parse_dispatch

        out = self._complete(
            _DISPATCH_SYSTEM,
            f"Công văn:\n{text[:8000]}\nĐịnh dạng: {_DISPATCH_FORMAT}",
            "tender_dispatch",
        )
        return parse_dispatch(out)

    def narrate(self, facts: Sequence[str]) -> str:
        return self._complete(
            _NARRATE_SYSTEM,
            "Dữ kiện:\n" + "\n".join(f"- {f}" for f in facts[:30]),
            "tender_narrate",
        ).strip()


def build_tender_ai() -> GatewayTenderAi:
    return GatewayTenderAi()
