"""Test domain báo giá (sales) + tích hợp logic retail (chồng KM, tích luỹ Túi, hoa hồng)."""

from __future__ import annotations

from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.retail.domain.accumulation import AccLine, Tier, accumulated_bags, pick_tier
from vita_erp.modules.retail.domain.commission import Rates, compute
from vita_erp.modules.retail.domain.promo_stack import PercentPromo, stack_percent
from vita_erp.modules.sales.domain import quotation as q
from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.money import quantize


# ---- quotation_totals ----
def test_exclusive_totals():
    t = q.quotation_totals([q.QuoteLine(D(2), D(100), D(10)), q.QuoteLine(D(1), D(50))], False)
    assert (t.net, t.tax, t.total) == (D("250.00"), D("20.00"), D("270.00"))


def test_inclusive_totals():
    t = q.quotation_totals([q.QuoteLine(D(1), D(110), D(10))], True)
    assert (t.net, t.tax, t.total) == (D("100.00"), D("10.00"), D("110.00"))


def test_empty_lines_zero():
    t = q.quotation_totals([], False)
    assert t.total == D(0)


@pytest.mark.parametrize(
    "line",
    [
        q.QuoteLine(D(-1), D(1)),
        q.QuoteLine(D(1), D(-1)),
        q.QuoteLine(D(1), D(1), D(-1)),
        q.QuoteLine(D(1), D(1), D(101)),
    ],
)
def test_invalid_lines(line: q.QuoteLine):
    with pytest.raises(ValueError):
        q.quotation_totals([line], False)


@settings(max_examples=100, deadline=None)
@given(
    qty=st.decimals(min_value=0, max_value=1000, places=2),
    price=st.decimals(min_value=0, max_value=10**6, places=2),
    rate=st.decimals(min_value=0, max_value=100, places=2),
    inclusive=st.booleans(),
)
def test_total_is_net_plus_tax(qty: D, price: D, rate: D, inclusive: bool):
    t = q.quotation_totals([q.QuoteLine(qty, price, rate)], inclusive)
    assert t.total == t.net + t.tax and t.net >= 0 and t.tax >= 0
    if inclusive:
        assert t.total == quantize(
            qty * price, 2
        )  # HALF_UP chuẩn VND, không phải HALF_EVEN mặc định


# ---- transitions ----
LEGAL = [
    (q.DRAFT, q.PENDING),
    (q.PENDING, q.APPROVED),
    (q.PENDING, q.REJECTED),
    (q.REJECTED, q.DRAFT),
]


@pytest.mark.parametrize(("a", "b"), LEGAL)
def test_legal_transitions(a: str, b: str):
    q.assert_transition(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (q.DRAFT, q.APPROVED),
        (q.APPROVED, q.DRAFT),
        (q.APPROVED, q.REJECTED),
        (q.REJECTED, q.APPROVED),
        (q.DRAFT, q.DRAFT),
        ("Bogus", q.DRAFT),
    ],
)
def test_illegal_transitions(a: str, b: str):
    with pytest.raises(q.BadTransitionError) as e:
        q.assert_transition(a, b)
    assert e.value.code == "ERR_BAD_TRANSITION" and e.value.http_status == 409
    assert isinstance(e.value, VitaError)


def test_can_edit():
    assert q.can_edit(q.DRAFT) and q.can_edit(q.REJECTED)
    assert not q.can_edit(q.PENDING) and not q.can_edit(q.APPROVED)


# ---- retail domain (quy tắc chốt) ----
def test_stack_compounding_default_and_cap():
    r = stack_percent(D(1000), [PercentPromo("a", 1, D(20)), PercentPromo("b", 2, D(20))])
    assert r.final_price == D(640) and not r.capped
    r = stack_percent(D(1000), [PercentPromo("a", 1, D(40)), PercentPromo("b", 2, D(40))])
    assert r.final_price == D(500) and r.capped


def test_stack_floor_at_cost_unless_override():
    p = [PercentPromo("a", 1, D(50))]
    assert stack_percent(D(100), p, cost=D(70)).final_price == D(70)
    assert stack_percent(D(100), p, cost=D(70), can_override_price=True).final_price == D(50)


def test_accumulation_bag_tier_boundary_and_return():
    lines = [AccLine("A", D(10)), AccLine("A", D(2), is_return=True), AccLine("X", D(5))]
    acc = accumulated_bags(lines, {"A": D(12), "X": None}, frozenset({"A", "X"}))
    assert acc.bags == D(96) and acc.skipped_skus == ("X",)
    tiers = [Tier("S", D(96)), Tier("G", D(200))]
    t = pick_tier(acc.bags, tiers)
    assert t is not None and t.name == "S"
    assert pick_tier(D("95.99"), tiers) is None


def test_commission_zero_weekly_share_is_zero():
    r = Rates(D(5), D(1), D(1), D(1), D(1), D(1), D(10), seller_weekly_share=D(0))
    assert compute(D(1000), r).seller_weekly == D(0)
