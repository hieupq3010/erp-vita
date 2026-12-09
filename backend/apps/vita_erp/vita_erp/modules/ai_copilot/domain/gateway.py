"""Cổng LLM dùng chung: kill-switch, budget cap theo kỳ (Decimal), che PII trước khi gọi, usage log.

Provider chỉ là Protocol; bản thật (Anthropic HTTP) nằm ở services, secret từ ENV. MockProvider
chạy offline. Không bao giờ gửi secret: prompt qua `redact_pii` (gồm redact_secrets) trước khi gọi.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import quantize

from .errors import AiDisabledError, BudgetExceededError
from .pii import redact_pii

_THOUSAND = Decimal(1000)


@dataclass(frozen=True)
class LlmRequest:
    prompt: str
    system: str = ""
    max_tokens: int = 512


@dataclass(frozen=True)
class LlmResponse:
    text: str
    input_tokens: int
    output_tokens: int


class LlmProvider(Protocol):
    name: str

    def complete(self, request: LlmRequest) -> LlmResponse: ...


@dataclass(frozen=True)
class Pricing:
    input_per_1k: Decimal
    output_per_1k: Decimal


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def cost_of(pricing: Pricing, input_tokens: int, output_tokens: int) -> Decimal:
    raw = (
        Decimal(input_tokens) * pricing.input_per_1k
        + Decimal(output_tokens) * pricing.output_per_1k
    ) / _THOUSAND
    return quantize(raw, 6)


@dataclass
class MockProvider:
    name: str = "mock"
    reply: str = "OK"
    received: list[LlmRequest] = field(default_factory=lambda: [])

    def complete(self, request: LlmRequest) -> LlmResponse:
        self.received.append(request)
        return LlmResponse(
            self.reply,
            estimate_tokens(request.prompt + request.system),
            estimate_tokens(self.reply),
        )


@dataclass(frozen=True)
class UsageEntry:
    period: str
    provider: str
    purpose: str
    input_tokens: int
    output_tokens: int
    cost: Decimal
    prompt_sent: str  # bản ĐÃ che PII (an toàn để lưu log)


@dataclass
class AiGateway:
    provider: LlmProvider
    pricing: Pricing
    budget_cap: Decimal
    period: str
    enabled: bool = True
    spent: Decimal = Decimal(0)
    usage: list[UsageEntry] = field(default_factory=lambda: [])

    @staticmethod
    def _sanitize(request: LlmRequest) -> LlmRequest:
        return LlmRequest(
            redact_pii(request.prompt), redact_pii(request.system), request.max_tokens
        )

    def _estimate(self, safe: LlmRequest) -> Decimal:
        return cost_of(self.pricing, estimate_tokens(safe.prompt + safe.system), safe.max_tokens)

    def estimate_cost(self, request: LlmRequest) -> Decimal:
        """Chi phí tối đa dự kiến (input ước lượng + max_tokens đầu ra)."""
        return self._estimate(self._sanitize(request))

    def simulate(self, request: LlmRequest) -> dict[str, object]:
        """Không gọi LLM, không ghi: cho biết có được phép và chi phí dự kiến."""
        est = self.estimate_cost(request)
        return {
            "allowed": self.enabled and self.spent + est <= self.budget_cap,
            "estimated_cost": est,
            "remaining": self.budget_cap - self.spent,
        }

    def complete(self, request: LlmRequest, *, purpose: str = "") -> LlmResponse:
        if not self.enabled:
            raise AiDisabledError("AI đang tắt (kill-switch)")
        safe = self._sanitize(request)
        if self.spent + self._estimate(safe) > self.budget_cap:
            raise BudgetExceededError(f"Vượt ngân sách kỳ {self.period}")
        before = self.spent
        resp = self.provider.complete(safe)
        actual = cost_of(self.pricing, resp.input_tokens, resp.output_tokens)
        self.spent += actual
        self.usage.append(
            UsageEntry(
                self.period,
                self.provider.name,
                purpose,
                resp.input_tokens,
                resp.output_tokens,
                actual,
                safe.prompt,
            )
        )
        assert_invariant(self.spent >= before, "ai_spent_monotonic")
        return resp
