"""mod_hrm_comp domain: bảng công, động cơ lương thưởng, kho chính sách (thuần, không frappe)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal as D
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.hrm_comp.domain import compensation as comp
from vita_erp.modules.hrm_comp.domain import policy as pol
from vita_erp.modules.hrm_comp.domain import timesheet as ts
from vita_erp.modules.hrm_comp.domain.errors import (
    CompRuleError,
    CompRunClosedError,
    PolicyImmutableError,
    PolicyNotApplicableError,
    PolicyStateError,
    SupplementError,
    TimesheetLockedError,
    TimesheetStateError,
)

R = ts.AttendanceRules()
MON = date(2026, 12, 7)  # thứ Hai
SAT = date(2026, 12, 12)
TODAY = date(2026, 12, 30)
H = 60


def day(d: date = MON, *mins: int, **kw: Any) -> ts.DayResult:
    inp = ts.DayInput(d, tuple(ts.Checkin(m) for m in mins), **kw)
    return ts.compute_day(inp, R, today=TODAY)


# ---------------------------------------------------------------- timesheet


def test_full_day_and_hours() -> None:
    r = day(MON, 8 * H + 30, 17 * H + 30)
    assert r.status is ts.DayStatus.FULL and r.cong_lam == 1 and r.gio_lam == D("7.50")


def test_late_beyond_grace_only() -> None:
    assert day(MON, 8 * H + 44, 17 * H + 30).phut_muon == 0  # trong ân hạn 15'
    r = day(MON, 9 * H + 10, 17 * H + 30)
    assert r.phut_muon == 40 and r.status is ts.DayStatus.LATE


def test_half_day_and_short() -> None:
    assert day(MON, 8 * H + 30, 12 * H + 30).status is ts.DayStatus.HALF  # 4h thực -> nửa công
    r = day(MON, 8 * H + 30, 11 * H)
    assert r.status is ts.DayStatus.SHORT and r.cong_lam == 0 and r.can_giai_trinh


def test_lunch_overlap_subtracted() -> None:
    assert ts.worked_hours(8 * H, 14 * H, R) == D("4.50")  # 6h - 1,5h nghỉ trưa


def test_priority_holiday_trip_leave_weekend() -> None:
    assert day(MON, holiday=True, business_trip=True).status is ts.DayStatus.HOLIDAY
    both = day(MON, business_trip=True, leave=ts.LeavePart.FULL)
    assert both.status is ts.DayStatus.BUSINESS_TRIP
    r = day(MON, leave=ts.LeavePart.FULL)
    assert r.status is ts.DayStatus.LEAVE and r.cong_phep == 1 and r.counted == 0
    assert day(SAT, 8 * H, 18 * H).status is ts.DayStatus.WEEKEND
    assert day(SAT, holiday=True).counted == 0  # lễ cuối tuần không tính


def test_half_day_leave_thresholds() -> None:
    r = day(MON, 13 * H + 30, 17 * H + 30, leave=ts.LeavePart.AM)  # 4h >= 3,25
    assert r.cong_lam == D("0.5") and r.cong_phep == D("0.5")
    assert r.status is ts.DayStatus.HALF_LEAVE


def test_missing_and_absent_and_waiting() -> None:
    assert day(MON).status is ts.DayStatus.ABSENT
    assert day(MON, 8 * H + 30).status is ts.DayStatus.MISSING_OUT
    now = ts.compute_day(ts.DayInput(MON), R, today=MON, now_minute=10 * H)
    assert now.status is ts.DayStatus.NOT_CHECKED_YET and not now.can_giai_trinh
    future = ts.compute_day(ts.DayInput(MON), R, today=date(2026, 12, 1))
    assert future.status is ts.DayStatus.NOT_YET


def test_exempt_full_standard() -> None:
    inputs = {d: ts.DayInput(d, exempt=True) for d in ts.month_days(2026, 12)}
    s = ts.build_month("E", 2026, 12, inputs, R, today=TODAY)
    assert s.tong_cong == s.standard == 23


def test_outside_modes() -> None:
    out = (ts.Checkin(8 * H + 30, True), ts.Checkin(17 * H + 30, True))
    only = ts.compute_day(ts.DayInput(MON, out), R, today=TODAY)
    assert only.status is ts.DayStatus.ABSENT
    allowed = ts.compute_day(ts.DayInput(MON, out, outside_allowed=True), R, today=TODAY)
    assert allowed.status is ts.DayStatus.FULL and allowed.outside_flag
    deny = ts.AttendanceRules(outside_mode=ts.OutsideMode.DENY)
    denied = ts.compute_day(ts.DayInput(MON, out, outside_allowed=True), deny, today=TODAY)
    assert denied.cong_lam == 0
    flag = ts.AttendanceRules(outside_mode=ts.OutsideMode.ALLOW_FLAG)
    assert ts.compute_day(ts.DayInput(MON, out), flag, today=TODAY).outside_flag


def test_effective_from_and_standard() -> None:
    rules = ts.AttendanceRules(effective_from=date(2026, 12, 15))
    assert ts.standard_days(2026, 12, rules) == 13
    res = ts.compute_day(ts.DayInput(MON), rules, today=TODAY)
    assert res.status is ts.DayStatus.NOT_APPLICABLE


def test_dedupe() -> None:
    assert ts.dedupe_checkins([510, 510, 511, 700, 701, 900], 1) == [510, 700, 900]


def test_summary_excludes_leave_from_total() -> None:
    d1, d2, d3, d4 = (date(2026, 12, i) for i in (1, 2, 3, 4))
    inputs = {
        d1: ts.DayInput(d1, leave=ts.LeavePart.FULL),
        d2: ts.DayInput(d2, holiday=True),
        d3: ts.DayInput(d3, business_trip=True),
        d4: ts.DayInput(d4, (ts.Checkin(8 * H + 30), ts.Checkin(17 * H + 30))),
    }
    s = ts.build_month("E", 2026, 12, inputs, R, today=d4, now_minute=24 * H)
    assert (s.cong_lam, s.cong_tac, s.cong_le, s.cong_phep, s.tong_cong) == (1, 1, 1, 1, 3)
    assert ts.leave_entitled_cong(s) == 4


def test_accrual_ratio() -> None:
    s = ts.build_month("E", 2026, 12, {}, R, today=date(2026, 12, 1))
    assert not ts.meets_accrual_ratio(s)


def test_period_lock_state_machine() -> None:
    state = ts.PeriodState.OPEN
    ts.assert_writable(state)
    state = ts.close_period(state)
    with pytest.raises(TimesheetLockedError):
        ts.assert_writable(state)
    with pytest.raises(TimesheetStateError):
        ts.close_period(state)
    state = ts.lock_period(state)
    with pytest.raises(TimesheetLockedError):
        ts.unlock_period(state, can_unlock=False)
    assert ts.unlock_period(state, can_unlock=True) is ts.PeriodState.OPEN
    with pytest.raises(TimesheetStateError):
        ts.lock_period(ts.PeriodState.OPEN)


def test_supplement_rules() -> None:
    now = datetime(2026, 12, 9, 10, 0)
    past = datetime(2026, 12, 8, 8, 30)
    op = ts.PeriodState.OPEN
    with pytest.raises(SupplementError):
        ts.validate_supplement("  ", past, now=now, is_admin=False, state=op)
    assert ts.validate_supplement("", past, now=now, is_admin=True, state=op) == ""
    with pytest.raises(SupplementError):
        ts.validate_supplement("x", datetime(2026, 12, 10), now=now, is_admin=True, state=op)
    with pytest.raises(TimesheetLockedError):
        ts.validate_supplement("x", past, now=now, is_admin=True, state=ts.PeriodState.LOCKED)


def test_visibility() -> None:
    emps = ["a", "b", "c"]
    none: frozenset[str] = frozenset()
    assert ts.visible_employees("a", all_access=False, subordinates=none, employees=emps) == ["a"]
    sub = frozenset({"c"})
    assert ts.visible_employees("a", all_access=False, subordinates=sub, employees=emps) == [
        "a",
        "c",
    ]
    assert ts.visible_employees("a", all_access=True, subordinates=none, employees=emps) == emps


def test_export_rows_total() -> None:
    inputs = {MON: ts.DayInput(MON, (ts.Checkin(8 * H + 30), ts.Checkin(17 * H + 30)))}
    s = ts.build_month("E1", 2026, 12, inputs, R, today=MON, now_minute=24 * H)
    sheet = ts.export_rows(2026, 12, [("E1", "An", "KD")], {"E1": s}, R)
    assert sheet.header[:4] == ("STT", "Mã NV", "Họ tên", "Phòng/nhóm")
    assert len(sheet.header) == 4 + 31 + 1
    assert sheet.total_row[2] == "Cộng" and sheet.total_row[-1] == "1"
    assert sheet.weekend_columns[0] == 4 + 4  # 5/12 là thứ Bảy
    assert sheet.landscape


minute = st.integers(min_value=0, max_value=1439)
leave_st = st.sampled_from([None, ts.LeavePart.FULL, ts.LeavePart.AM, ts.LeavePart.PM])


def _mk_input(
    d: int, mins: list[int], hol: bool, trip: bool, lv: ts.LeavePart | None, ex: bool
) -> ts.DayInput:
    return ts.DayInput(date(2026, 12, d), tuple(ts.Checkin(m) for m in mins), hol, trip, lv, ex)


day_input = st.builds(
    _mk_input, st.integers(1, 31), st.lists(minute, max_size=6),
    st.booleans(), st.booleans(), leave_st, st.booleans(),
)  # fmt: skip


@settings(max_examples=150, deadline=None)
@given(st.lists(day_input, max_size=31, unique_by=lambda x: x.day))
def test_property_month_bounds(items: list[ts.DayInput]) -> None:
    s = ts.build_month("E", 2026, 12, {i.day: i for i in items}, R, today=TODAY)
    assert 0 <= s.tong_cong <= s.standard
    assert 0 <= ts.leave_entitled_cong(s) <= s.standard
    for r in s.days:
        assert r.cong_lam + r.cong_phep <= 1 and r.counted <= 1 and r.gio_lam >= 0


@settings(max_examples=100, deadline=None)
@given(minute, minute)
def test_property_worked_hours_non_negative(a: int, b: int) -> None:
    assert ts.worked_hours(a, b, R) >= 0


# ---------------------------------------------------------------- compensation

TECH = comp.Rule(
    "TECH", comp.RuleKind.PERCENT, date(2026, 11, 1), metric="revenue", rate=D("0.5"),
    floor=D(10_000_000), floor_gates=(comp.Gate("T", "<=", D(7)),), cap=D(30_000_000),
)  # fmt: skip
TP = comp.Rule(
    "TP_HH", comp.RuleKind.TIERED, date(2026, 11, 1), metric="total",
    tiers=(comp.Tier(D(2_000_000_000), None), comp.Tier(D(5_000_000_000), D(1)),
           comp.Tier(None, D("0.6"))),
    mix=(("ctvb2b", D("1.5")), ("online", D(2))), mix_total_metric="total",
)  # fmt: skip
SLA = comp.Rule(
    "SLA", comp.RuleKind.BRACKET, date(2026, 11, 1), metric="total",
    tiers=(comp.Tier(D(10**9), D(3_000_000)), comp.Tier(D(3 * 10**9), D(8_000_000)),
           comp.Tier(D(6 * 10**9), D(15_000_000)), comp.Tier(None, D(25_000_000))),
    gates=(comp.Gate("late_orders", "==", D(0)), comp.Gate("complaint_pct", "<", D("0.5"))),
)  # fmt: skip
MKT = comp.Rule(
    "MKT", comp.RuleKind.PERCENT, date(2026, 11, 1), metric="pool", rate=D(5),
    disposition_metric="cir",
    disposition_tiers=(comp.DispositionTier(D(25), comp.Disposition.PAY),
                       comp.DispositionTier(D(30), comp.Disposition.HOLD),
                       comp.DispositionTier(None, comp.Disposition.CUT)),
)  # fmt: skip


def test_tp_tiered_with_mix() -> None:
    m = {"total": D(6_000_000_000), "ctvb2b": D(3_000_000_000), "online": D(3_000_000_000)}
    # mix = 1,75% ; 2tỷ*1,75% + 3tỷ*1% + 1tỷ*0,6% = 35tr + 30tr + 6tr
    assert comp.evaluate_rule(TP, m).paid == D(71_000_000)
    small = {"total": D(10**9), "ctvb2b": D(0), "online": D(10**9)}
    assert comp.evaluate_rule(TP, small).paid == D(20_000_000)
    assert comp.evaluate_rule(TP, {}).paid == 0


def test_tech_floor_and_cap() -> None:
    assert comp.evaluate_rule(TECH, {"revenue": D(10**8), "T": D(5)}).paid == D(10_000_000)
    assert comp.evaluate_rule(TECH, {"revenue": D(10**8), "T": D(9)}).paid == D(500_000)
    assert comp.evaluate_rule(TECH, {"revenue": D(10**10), "T": D(9)}).paid == D(30_000_000)


def test_sla_bracket_and_gates() -> None:
    ok = {"total": D(2 * 10**9), "late_orders": D(0), "complaint_pct": D("0.2")}
    assert comp.evaluate_rule(SLA, ok).paid == D(8_000_000)
    assert comp.evaluate_rule(SLA, {**ok, "late_orders": D(1)}).paid == 0
    assert comp.evaluate_rule(SLA, {**ok, "complaint_pct": D("0.5")}).paid == 0
    assert comp.evaluate_rule(SLA, {**ok, "total": D(10**9)}).paid == D(8_000_000)  # cận loại trừ


def test_disposition_pay_hold_cut() -> None:
    base = {"pool": D(10**9)}
    pay = comp.evaluate_rule(MKT, {**base, "cir": D(25)})
    assert pay == comp.RuleResult("MKT", D(50_000_000), D(0))
    assert comp.evaluate_rule(MKT, {**base, "cir": D(28)}).held == D(50_000_000)
    assert comp.evaluate_rule(MKT, {**base, "cir": D(31)}).total == 0


def test_multiplier_quarter_bonus() -> None:
    r = comp.Rule(
        "Q", comp.RuleKind.PERCENT, date(2026, 11, 1), metric="ebit", rate=D(3), metric_min=D(0),
        multiplier_metric="ratio",
        multiplier_tiers=(comp.Tier(D(85), D(0)), comp.Tier(D(100), D("0.8")),
                          comp.Tier(D(115), D(1)), comp.Tier(None, D("1.15"))),
    )  # fmt: skip
    m = {"ebit": D(10**9)}
    assert comp.evaluate_rule(r, {**m, "ratio": D(84)}).paid == 0
    assert comp.evaluate_rule(r, {**m, "ratio": D(90)}).paid == D(24_000_000)
    assert comp.evaluate_rule(r, {**m, "ratio": D(100)}).paid == D(30_000_000)
    assert comp.evaluate_rule(r, {**m, "ratio": D(120)}).paid == D(34_500_000)
    assert comp.evaluate_rule(r, {"ebit": D(-5), "ratio": D(120)}).paid == 0
    assert comp.quarter_coefficient_pct(D(90), D(100)) == 90


def test_rule_validation_and_parse() -> None:
    bad_tiers = comp.Rule(
        "X", comp.RuleKind.TIERED, date(2026, 1, 1), tiers=(comp.Tier(D(1), D(1)),)
    )
    with pytest.raises(CompRuleError):
        comp.validate_rule(bad_tiers)
    bad_gate = comp.Rule(
        "X",
        comp.RuleKind.PERCENT,
        date(2026, 1, 1),
        metric="m",
        gates=(comp.Gate("a", "!=", D(1)),),
    )
    with pytest.raises(CompRuleError):
        comp.validate_rule(bad_gate)
    r = comp.rule_from_dict({
        "code": "C", "kind": "PERCENT", "effective_from": "2026-12-01", "metric": "rev",
        "rate": "1.5", "cap": "1000", "positions": ["CEO"],
        "gates": [{"metric": "T", "op": ">=", "value": 8}],
    })  # fmt: skip
    assert comp.evaluate_rule(r, {"rev": D(10**6), "T": D(9)}).paid == D(1000)
    assert comp.evaluate_rule(r, {"rev": D(10**6), "T": D(7)}).paid == 0


def test_select_effective_versions() -> None:
    old = comp.Rule("A", comp.RuleKind.FIXED, date(2026, 1, 1), rate=D(1))
    new = comp.Rule(
        "A", comp.RuleKind.FIXED, date(2026, 6, 1), rate=D(2), positions=frozenset({"CEO"})
    )
    assert comp.select_effective([old, new], date(2026, 5, 1)) == [old]
    assert comp.select_effective([old, new], date(2026, 7, 1)) == [new]
    assert comp.select_effective([old, new], date(2026, 7, 1), "Kho") == []
    assert comp.select_effective([old, new], date(2025, 7, 1)) == []


def test_income_sheet_and_manual_lines() -> None:
    s = comp.compute_income(
        "E", D(10_000_000), [TECH], {"revenue": D(10**9), "T": D(9)},
        manual_lines={"BONUS": D(500_000)}, pit=D(100_000),
    )  # fmt: skip
    assert s.gross == D(10_000_000) + D(5_000_000) + D(500_000)
    assert s.net == s.gross - D(100_000)
    assert [ln.code for ln in s.lines] == ["TECH", "BONUS"] and s.lines[1].manual


def test_pit_for() -> None:
    p = comp.PitParams()
    assert comp.pit_for(D(5_000_000), p, eligible=True) == D(500_000)
    assert comp.pit_for(D(4_999_999), p, eligible=True) == 0
    assert comp.pit_for(D(4_999_999), p, eligible=True, requested=True) == D(500_000)
    assert comp.pit_for(D(9_000_000), p, eligible=True, committed_form08=True) == 0
    assert comp.pit_for(D(9_000_000), p, eligible=False) == 0


def _hold(hold: int, **over: Any) -> tuple[D, D]:
    kw: dict[str, Any] = {
        "price_violation": False, "shares": 4, "min_shares": 4, "enforce_share": True,
        "return_ratio_pct": D(0), "max_ratio_pct": D(10), "orders": 5, "min_orders": 3,
    }  # fmt: skip
    kw.update(over)
    return comp.evaluate_hold(D(hold), **kw)


def test_evaluate_hold() -> None:
    assert _hold(1000, price_violation=True) == (0, 1000)
    assert _hold(1000) == (1000, 0)
    assert _hold(1000, shares=1) == (500, 500)
    assert _hold(1001, shares=1, return_ratio_pct=D(20)) == (0, 1001)
    assert _hold(1000, shares=1, enforce_share=False) == (1000, 0)


def test_commission() -> None:
    assert comp.commission_base(D(1_100_000), D(30_000), D(0), D(10_000)) == D(1_080_000)
    assert comp.commission_base(D(10), D(100), D(0), D(0)) == 0
    rates = {"seller": D(10), "referrer": D(5), "marketing": D(2)}
    r = comp.compute_commission(D(1_000_001), D(1), rates, D(25))
    assert sum(r.parts.values(), D(0)) == r.total and r.company_keep == r.cap_amount - r.total
    assert comp.ledger_delta(D(100), D("99.5")) == 0 and comp.ledger_delta(D(100), D(90)) == 10


def test_split_pool_and_installments() -> None:
    assert comp.installments(D(100), 3) == [D(34), D(33), D(33)]
    assert sum(comp.split_pool(D(1001), [D(1), D(2), D(3)]), D(0)) == 1001
    assert comp.split_pool(D(10), [D(0), D(0)]) == [D(5), D(5)]
    with pytest.raises(ValueError):
        comp.installments(D(1), 0)


def test_plan_run_idempotent() -> None:
    existing = {comp.run_key("2026-12", "A"): "OPEN", comp.run_key("2026-12", "B"): "CLOSED"}
    plan = comp.plan_run("2026-12", ["A", "B", "C", "C"], existing)
    assert (plan.create, plan.recompute, plan.skipped_closed) == (("C",), ("A",), ("B",))
    done = {**existing, comp.run_key("2026-12", "C"): "OPEN"}
    assert comp.plan_run("2026-12", ["A", "B", "C"], done).create == ()
    with pytest.raises(CompRunClosedError):
        comp.assert_run_open("CLOSED")


money = st.integers(min_value=0, max_value=10**12).map(D)


@settings(max_examples=150, deadline=None)
@given(money, st.lists(st.integers(0, 10**9), min_size=1, max_size=12))
def test_property_split_pool_conserves(total: D, weights: list[int]) -> None:
    parts = comp.split_pool(total, [D(w) for w in weights])
    assert sum(parts, D(0)) == total and all(p >= 0 for p in parts)


@settings(max_examples=100, deadline=None)
@given(money, st.integers(1, 12))
def test_property_installments_sum(total: D, n: int) -> None:
    assert sum(comp.installments(total, n), D(0)) == total


@settings(max_examples=120, deadline=None)
@given(
    st.lists(st.tuples(money, money, st.integers(0, 3)), min_size=1, max_size=6),
    st.lists(money, min_size=1, max_size=4),
)
def test_property_run_total_equals_components(
    emps: list[tuple[D, D, int]], manual: list[D]
) -> None:
    sheets = [
        comp.compute_income(
            f"E{i}", base, [TECH], {"revenue": rev, "T": D(9)},
            manual_lines={f"M{j}": m for j, m in enumerate(manual[:k])},
        )
        for i, (base, rev, k) in enumerate(emps)
    ]  # fmt: skip
    t = comp.run_totals(sheets)
    paid = sum((ln.paid for s in sheets for ln in s.lines), D(0))
    assert t.gross == sum((s.base_salary for s in sheets), D(0)) + paid and t.net == t.gross


@settings(max_examples=100, deadline=None)
@given(money, st.lists(st.integers(0, 100), min_size=1, max_size=5))
def test_property_commission_parts_equal_total(base: D, rates: list[int]) -> None:
    r = comp.compute_commission(base, D(1), {f"r{i}": D(x) for i, x in enumerate(rates)}, D(50))
    assert sum(r.parts.values(), D(0)) == r.total and r.company_keep >= 0


@settings(max_examples=100, deadline=None)
@given(money, money)
def test_property_rule_amount_non_negative(rev: D, ebt: D) -> None:
    for rule in (TECH, TP, MKT):
        m = {"revenue": rev, "total": rev, "pool": rev, "cir": ebt % 40, "T": D(5)}
        res = comp.evaluate_rule(rule, m)
        assert res.paid >= 0 and res.held >= 0


# ---------------------------------------------------------------- policy

NOW = datetime(2026, 12, 9, 9, 0)
KHO: frozenset[str] = frozenset({"Kho"})


def pub(
    code: str = "P", prev: pol.PolicyVersion | None = None, positions: frozenset[str] = KHO
) -> pol.PolicyVersion:
    return pol.publish(pol.new_draft(code, prev, "Nội quy", "Nội dung", positions), NOW)


def test_publish_immutable_and_versioning() -> None:
    d = pol.new_draft("P", None, "T", "B", KHO)
    d2 = pol.edit_draft(d, "T2", "B2", frozenset({"Kho", "KD"}))
    v1 = pol.publish(d2, NOW)
    assert v1.version == 1 and v1.status is pol.PolicyStatus.PUBLISHED and pol.verify_integrity(v1)
    with pytest.raises(PolicyImmutableError):
        pol.edit_draft(v1, "X", "Y", KHO)
    with pytest.raises(PolicyStateError):
        pol.publish(v1, NOW)
    tampered = pol.PolicyVersion(**{**v1.__dict__, "body": "đổi lén"})
    assert not pol.verify_integrity(tampered)
    v2 = pub("P", v1)
    assert v2.version == 2 and pol.current_version([v1, v2]) == v2
    assert pol.retire(v1).status is pol.PolicyStatus.RETIRED
    with pytest.raises(PolicyStateError):
        pol.publish(pol.new_draft("P", None, "", "x", KHO), NOW)
    with pytest.raises(PolicyStateError):
        pol.publish(pol.new_draft("P", None, "T", "x", frozenset()), NOW)


def test_acknowledge_idempotent_and_scope() -> None:
    v = pub()
    acks, created = pol.acknowledge({}, v, "E1", KHO, NOW)
    assert created
    acks2, created2 = pol.acknowledge(acks, v, "E1", KHO, datetime(2026, 12, 10))
    assert not created2 and acks2 == acks and acks2[pol.ack_key(v, "E1")].at == NOW
    with pytest.raises(PolicyNotApplicableError):
        pol.acknowledge(acks, v, "E2", frozenset({"KD"}), NOW)
    draft = pol.new_draft("P", None, "T", "B", KHO)
    with pytest.raises(PolicyStateError):
        pol.acknowledge(acks, draft, "E1", KHO, NOW)


def test_unread_report() -> None:
    v = pub(positions=frozenset({"Kho", "KT"}))
    emps = [
        pol.EmployeeRef("E1", KHO), pol.EmployeeRef("E2", frozenset({"KT"})),
        pol.EmployeeRef("E3", frozenset({"KD"})), pol.EmployeeRef("E4", KHO, active=False),
        pol.EmployeeRef("E5", KHO),
    ]  # fmt: skip
    acks, _ = pol.acknowledge({}, v, "E1", KHO, NOW)
    rep = pol.unread_report(v, emps, acks)
    assert (rep.required, rep.read, rep.unread) == (3, 1, ("E2", "E5"))
    assert rep.by_position == {"KT": 1, "Kho": 1} and rep.percent_read == 33
    assert pol.unread_report(v, [], {}).percent_read == 100


@settings(max_examples=100, deadline=None)
@given(st.lists(st.sampled_from(["E1", "E2", "E3"]), min_size=1, max_size=15))
def test_property_ack_idempotent(seq: list[str]) -> None:
    v = pub()
    acks: dict[pol.AckKey, pol.Ack] = {}
    for e in seq:
        acks, _ = pol.acknowledge(acks, v, e, KHO, NOW)
    assert len(acks) == len(set(seq))
    again = dict(acks)
    for e in seq:
        again, created = pol.acknowledge(again, v, e, KHO, NOW)
        assert not created
    assert again == acks
