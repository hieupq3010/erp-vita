from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.hrm_comp.domain import compensation as comp

PERCENT = comp.Rule(
    "TECH", comp.RuleKind.PERCENT, date(2026, 11, 1), metric="revenue", rate=D("0.5"),
    gates=(comp.Gate("late_orders", "==", D(0)),), cap=D(30_000_000),
)  # fmt: skip
BRACKET = comp.Rule(
    "SLA", comp.RuleKind.BRACKET, date(2026, 11, 1), metric="total",
    tiers=(comp.Tier(D(10**9), D(3_000_000)), comp.Tier(None, D(8_000_000))),
)  # fmt: skip
MANUAL = comp.Rule("BONUS", comp.RuleKind.FIXED, date(2026, 11, 1), manual=True)
METRICS = {"revenue": D(2_000_000_000), "late_orders": D(0), "total": D(1_500_000_000)}


def test_rule_metrics_lists_every_input() -> None:
    r = comp.Rule(
        "X", comp.RuleKind.TIERED, date(2026, 1, 1), metric="total",
        tiers=(comp.Tier(None, None),), mix=(("online", D(2)),), mix_total_metric="total",
        gates=(comp.Gate("late", "==", D(0)),), multiplier_metric="m", disposition_metric="cir",
    )  # fmt: skip
    assert comp.rule_metrics(r) == {"total", "online", "late", "m", "cir"}
    assert comp.rule_metrics(MANUAL) == frozenset()


def test_with_draft_rule_replaces_same_code_or_appends() -> None:
    draft = comp.Rule("TECH", comp.RuleKind.PERCENT, date(2026, 12, 1), metric="revenue", rate=D(1))
    out = comp.with_draft_rule([PERCENT, BRACKET], draft)
    assert [r.code for r in out] == ["SLA", "TECH"] and out[1].rate == D(1)
    new = comp.Rule("NEW", comp.RuleKind.FIXED, date(2026, 12, 1), rate=D(5))
    assert [r.code for r in comp.with_draft_rule([PERCENT], new)] == ["NEW", "TECH"]
    assert comp.with_draft_rule([PERCENT], None) == [PERCENT]


def test_simulate_matches_compute_income_and_traces_gates() -> None:
    sheet, traces = comp.simulate_income("E1", D(10_000_000), [PERCENT, BRACKET], METRICS)
    ref = comp.compute_income("E1", D(10_000_000), [PERCENT, BRACKET], METRICS)
    assert sheet == ref
    assert {t.code for t in traces} == {"TECH", "SLA"}
    assert sheet.gross == sheet.base_salary + sum((ln.paid for ln in sheet.lines), D(0))


def test_failed_gate_is_explained_and_pays_zero() -> None:
    sheet, traces = comp.simulate_income("E1", D(0), [PERCENT], {**METRICS, "late_orders": D(2)})
    tech = next(t for t in traces if t.code == "TECH")
    assert not tech.gates_ok and tech.failed_gates == ("late_orders == 0",) and tech.paid == 0
    assert sheet.gross == 0


def test_manual_lines_pit_and_validation() -> None:
    sheet, traces = comp.simulate_income(
        "E1", D(1_000_000), [MANUAL], {}, manual_lines={"BONUS": D(500_000)}, pit=D(100_000)
    )
    assert sheet.gross == D(1_500_000) and sheet.net == D(1_400_000) and traces == ()
    with pytest.raises(ValueError, match="pit"):
        comp.simulate_income("E1", D(1000), [PERCENT], METRICS, pit=D(-1))
    with pytest.raises(Exception, match=r"comp.pit_le_gross"):
        comp.simulate_income("E1", D(1000), [PERCENT], METRICS, pit=D(10**12))
    bad = comp.Rule("BAD", comp.RuleKind.PERCENT, date(2026, 1, 1), metric="", rate=D(-1))
    with pytest.raises(Exception, match=r"."):
        comp.with_draft_rule([], bad)


@settings(max_examples=80, deadline=None)
@given(st.integers(0, 10**10), st.integers(0, 5), st.integers(0, 50_000_000))
def test_property_simulation_has_no_float_and_conserves_gross(
    revenue: int, late: int, base: int
) -> None:
    m = {"revenue": D(revenue), "late_orders": D(late), "total": D(revenue)}
    sheet, _ = comp.simulate_income("E", D(base), [PERCENT, BRACKET], m)
    assert isinstance(sheet.gross, D) and sheet.gross >= D(base)
    assert sheet.gross - sheet.base_salary == sum((ln.paid for ln in sheet.lines), D(0))
    again, _ = comp.simulate_income("E", D(base), [PERCENT, BRACKET], m)
    assert again == sheet  # tất định, không ghi gì
