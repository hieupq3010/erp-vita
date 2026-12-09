from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.ai_copilot.domain import copilot as cp
from vita_erp.modules.ai_copilot.domain import gateway as gw
from vita_erp.modules.ai_copilot.domain.errors import AiDisabledError, BudgetExceededError
from vita_erp.modules.ai_copilot.domain.pii import redact_pii
from vita_erp.modules.ai_copilot.ports import CopilotContext, NullContext

D = Decimal
PRICING = gw.Pricing(D("0.001"), D("0.005"))


def _gw(cap: str = "1", enabled: bool = True, reply: str = "OK") -> gw.AiGateway:
    return gw.AiGateway(gw.MockProvider(reply=reply), PRICING, D(cap), "2026-12", enabled)


def test_redact_samples() -> None:
    s = "SĐT 0912345678, +84 912 345 678, mail a.b@x.com, CCCD 012345678901, thẻ 4111 1111 1111 1111, STK 19036789012"
    out = redact_pii(s)
    for leak in ("0912345678", "912 345 678", "a.b@x.com", "012345678901", "4111", "19036789012"):
        assert leak not in out


def test_secrets_never_sent() -> None:
    g = _gw()
    g.complete(gw.LlmRequest("dùng api_key=sk-ABCDEFGH123456 và Bearer abcdefgh12345678"))
    sent = g.provider.received[0].prompt  # type: ignore[attr-defined]
    assert "sk-ABCDEFGH" not in sent and "abcdefgh12345678" not in sent
    assert "sk-ABCDEFGH" not in g.usage[0].prompt_sent


def test_kill_switch_and_budget() -> None:
    with pytest.raises(AiDisabledError):
        _gw(enabled=False).complete(gw.LlmRequest("hi"))
    with pytest.raises(BudgetExceededError):
        _gw(cap="0").complete(gw.LlmRequest("hi"))
    g = _gw(cap="0.0000001")
    assert g.simulate(gw.LlmRequest("hi"))["allowed"] is False
    assert g.usage == [] and g.spent == D(0)


def test_usage_logged_with_decimal_cost() -> None:
    g = _gw()
    g.complete(gw.LlmRequest("xin chào"), purpose="t")
    assert len(g.usage) == 1 and isinstance(g.usage[0].cost, Decimal) and g.spent == g.usage[0].cost


def test_copilot_fallback_when_disabled_and_no_autosend() -> None:
    ctx = CopilotContext(kb_snippets=("(Nội bộ) bí mật", "Giá 60k", "Ship 2 ngày"))
    s = cp.suggest(_gw(enabled=False), ctx)
    assert s.replies == ("Giá 60k", "Ship 2 ngày") and s.auto_send is False
    out = cp.suggest(
        _gw(
            reply='x {"summary":"s","replies":[{"text":"a"}],"actions":[{"kind":"call"},{"kind":"hack"}]}'
        ),
        ctx,
    )
    assert out.actions == ("call",) and out.replies == ("a",) and out.auto_send is False
    assert cp.parse_suggestion("không phải json") == cp.Suggestion("", (), ())
    assert NullContext().build("c") == CopilotContext()


_digits = st.text(alphabet="0123456789", min_size=1)
_phone = st.tuples(
    st.sampled_from(["0", "+84", "84"]), st.text(alphabet="0123456789", min_size=9, max_size=9)
).map(lambda t: t[0] + t[1])
_email = st.from_regex(r"[a-z]{3,8}@[a-z]{3,8}\.(com|vn)", fullmatch=True)
_card = st.text(alphabet="0123456789", min_size=16, max_size=16)


@settings(max_examples=150)
@given(_phone, _email, _card)
def test_redact_no_leak_property(phone: str, email: str, card: str) -> None:
    out = redact_pii(
        f"gọi {phone} hoặc {email}, thẻ {card[:4]} {card[4:8]} {card[8:12]} {card[12:]}"
    )
    assert email not in out and phone not in out
    assert card[:4] + " " + card[4:8] not in out and card not in out


@settings(max_examples=100)
@given(
    st.lists(st.text(max_size=40), min_size=1, max_size=15), st.integers(min_value=1, max_value=400)
)
def test_over_budget_always_rejected(prompts: list[str], max_tokens: int) -> None:
    g = _gw(cap="0.01")
    for p in prompts:
        req = gw.LlmRequest(p, max_tokens=max_tokens)
        try:
            g.complete(req)
        except BudgetExceededError:
            assert g.spent + g.estimate_cost(req) > g.budget_cap
        assert g.spent <= g.budget_cap
