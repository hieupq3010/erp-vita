"""Hypothesis cho domain G072: bảo toàn số lượng, thanh tiến độ 100%, Largest Remainder, parser không crash."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal as D

from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.tender_moq.domain import allocation as al
from vita_erp.modules.tender_moq.domain import control as ct
from vita_erp.modules.tender_moq.domain import minmax_suggest as mm
from vita_erp.modules.tender_moq.domain import pooling as pl
from vita_erp.modules.tender_moq.domain.ai_parse import parse_contract, parse_dispatch
from vita_erp.modules.tender_moq.domain.tower import PoolLineVal

qty = st.decimals(min_value=D(0), max_value=D("1e6"), places=3, allow_nan=False)
levels = st.sampled_from([al.GREEN, al.YELLOW, al.RED, al.NONE])
kinds = st.sampled_from(["INTERNAL_DEMAND", "INTERNAL_PROACTIVE", "EXTERNAL_PARTNER"])
statuses = st.sampled_from(["PROPOSED", "CONFIRMED", "DEPOSITED", "WITHDRAWN"])
lines = st.lists(
    st.builds(PoolLineVal, st.just("p"), kinds, statuses, qty, qty, st.just(D(0)), st.just(D(0))),
    max_size=10,
)


@settings(max_examples=300, deadline=None)
@given(physical=qty, eligible=qty, need=qty, lead=levels)
def test_grid_row_conserves_need(physical: D, eligible: D, need: D, lead: str) -> None:
    r = al.grid_row(physical, eligible, need, lead)
    assert r.allocatable + r.shortage == need
    assert 0 <= r.allocatable <= min(need, eligible)
    assert r.excluded >= 0
    assert (r.shortage == 0) == (r.branch == al.GREEN)


@settings(max_examples=300, deadline=None)
@given(rows=st.lists(st.tuples(qty, qty), max_size=8))
def test_allocation_status_matches_totals(rows: list[tuple[D, D]]) -> None:
    needs = [n for n, _ in rows]
    got = [min(n, a) for n, a in rows]
    s = al.allocation_status(needs, got)
    total_need = sum(needs, D(0))
    if not rows or total_need <= 0:
        assert s == al.RECEIVED
    elif sum(got, D(0)) >= total_need:
        assert s == al.FULLY_ALLOCATED
    elif sum(got, D(0)) > 0:
        assert s == al.PARTIALLY_ALLOCATED
    else:
        assert s == al.SHORTAGE


@settings(max_examples=300, deadline=None)
@given(ls=lines, moq=qty)
def test_segments_always_sum_to_100_or_zero(ls: list[PoolLineVal], moq: D) -> None:
    segs = pl.segments(ls, moq)
    total = sum((s.pct for s in segs), D(0))
    assert total in (D(0), D(100))
    assert all(s.pct >= 0 and s.qty >= 0 for s in segs)
    c = pl.committed(ls)
    shortfall = max(D(0), moq - (c["required"] + c["planned"] + c["partner"]))
    assert segs[3].qty == shortfall


@settings(max_examples=200, deadline=None)
@given(
    moq=qty,
    req=qty,
    planned=qty,
    partner=qty,
    monthly=qty,
    shelf=st.decimals(min_value=D("0.1"), max_value=D(60), places=1),
)
def test_decision_card_is_total_and_consistent(
    moq: D, req: D, planned: D, partner: D, monthly: D, shelf: D
) -> None:
    c = pl.decision_card(moq, req, planned, partner, monthly, shelf, "CO_PURCHASE")
    assert c.gap == max(D(0), moq - req)
    codes = [o.code for o in c.options]
    assert c.recommended in codes
    pick = next(o for o in c.options if o.code == c.recommended)
    assert pick.available
    assert all(o.absorbed_qty >= 0 for o in c.options)
    # mỗi phương án sau không gánh nhiều hơn phương án trước
    assert c.options[0].absorbed_qty >= c.options[1].absorbed_qty >= c.options[2].absorbed_qty


@settings(max_examples=200, deadline=None)
@given(
    weekly=st.lists(qty, min_size=0, max_size=14),
    lead=st.integers(0, 120),
    review=st.integers(0, 90),
    moq=qty,
)
def test_suggest_min_max_bounds(weekly: list[D], lead: int, review: int, moq: D) -> None:
    s = mm.suggest_min_max(weekly, lead, review_days=review, moq=moq)
    if s is None:
        assert len(weekly) < mm.MIN_WEEKS or sum(weekly, D(0)) == 0
        return
    assert (
        s.min_qty >= 0
        and s.max_qty >= s.min_qty + moq.to_integral_value(rounding="ROUND_CEILING") - 0
    )
    assert s.min_qty == s.min_qty.to_integral_value()
    assert s.safety_stock >= 0 and s.sigma_weekly >= 0


@settings(max_examples=200, deadline=None)
@given(
    exp=st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 1, 1)),
    life=st.integers(1, 2000),
    months=st.decimals(min_value=D(0), max_value=D(36), places=1),
    ratio=st.decimals(min_value=D(0), max_value=D(1), places=2),
    today=st.dates(min_value=date(2020, 1, 1), max_value=date(2035, 1, 1)),
)
def test_lot_watch_consistent_with_last_compliant(
    exp: date, life: int, months: D, ratio: D, today: date
) -> None:
    mfg = exp - timedelta(days=life)
    state, days = ct.lot_watch(exp, mfg, months, ratio, today)
    last = ct.last_compliant_delivery(exp, mfg, months, ratio)
    assert days == (last - today).days
    assert (state == ct.LOT_BELOW_NOW) == (days < 0)
    assert (state == ct.LOT_OK) == (days > ct.LOT_WATCH_DAYS)


@settings(max_examples=200, deadline=None)
@given(text=st.text(max_size=300))
def test_parsers_never_crash_on_arbitrary_text(text: str) -> None:
    c = parse_contract(text)
    d = parse_dispatch(text)
    assert isinstance(c["items"], list) and isinstance(d["items"], list)


json_leaf = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-(10**6), 10**6),
    st.floats(allow_nan=True, allow_infinity=True),
    st.text(max_size=20),
)
json_val = st.recursive(
    json_leaf,
    lambda c: st.one_of(
        st.lists(c, max_size=4), st.dictionaries(st.text(max_size=8), c, max_size=4)
    ),
    max_leaves=12,
)


@settings(max_examples=200, deadline=None)
@given(
    payload=st.dictionaries(
        st.sampled_from(
            [
                "items",
                "doc_ref",
                "delivery_date",
                "contract_no",
                "start_date",
                "min_shelf_life_ratio",
            ]
        ),
        json_val,
        max_size=6,
    )
)
def test_parsers_output_is_always_clean(payload: dict[str, object]) -> None:
    text = json.dumps(payload, allow_nan=True)
    for out in (parse_contract(text), parse_dispatch(text)):
        for row in out["items"]:
            assert D(row["qty"]) > 0 and row["item"] != ""
        for k in ("start_date", "end_date", "delivery_date"):
            v = out.get(k, "")
            assert v == "" or date.fromisoformat(v).isoformat() == v
