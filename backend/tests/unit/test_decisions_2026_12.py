"""Test 5 quyết định nghiệp vụ chốt ngày 2026-12-09."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.approvals.domain.delegation import (
    PENDING_CEO_T5,
    Delegation,
    decide_with_delegation,
    t5_state,
)
from vita_erp.modules.approvals.domain.engine import Flow, Level, Status
from vita_erp.modules.hrm.domain.geofence import (
    Geofence,
    check_geofence,
    grid_key,
    haversine_m,
    validate_coord,
)
from vita_erp.modules.hrm.domain.leave_balance import (
    LeaveBalanceError,
    LeaveSettings,
    MonthAttendance,
    accrued_ytd,
    annual_entitlement,
    carry_over_effective,
    check_request,
    remaining,
)
from vita_erp.modules.retail.domain.accumulation import AccLine, Tier, accumulated_bags, pick_tier
from vita_erp.modules.retail.domain.promo_stack import PercentPromo, stack_percent
from vita_erp.vita_core.errors import ApprovalError

NOW = datetime(2026, 12, 9, 9, 0)


# ---- 1. Delegation + T5 ----
def flow() -> Flow:
    return Flow("req", (Level(frozenset({"mgr"})), Level(frozenset({"ceo"}))))


def deleg(delegator: str = "ceo", delegate: str = "dep") -> Delegation:
    return Delegation(delegator, delegate, NOW - timedelta(hours=1), NOW + timedelta(days=1))


def test_delegate_approves_t5_with_audit():
    f, _ = decide_with_delegation(flow(), "mgr", True, [], NOW)
    f, audit = decide_with_delegation(f, "dep", True, [deleg()], NOW)
    assert f.status is Status.APPROVED
    assert (audit.actor, audit.acted_for, audit.via_delegation) == ("dep", "ceo", True)
    assert "ceo" in f.approvals[1]


def test_delegation_rules():
    f, _ = decide_with_delegation(flow(), "mgr", True, [], NOW)
    with pytest.raises(ApprovalError):  # chưa có ủy quyền
        decide_with_delegation(f, "dep", True, [], NOW)
    expired = Delegation("ceo", "dep", NOW - timedelta(days=2), NOW - timedelta(days=1))
    with pytest.raises(ApprovalError):
        decide_with_delegation(f, "dep", True, [expired], NOW)
    with pytest.raises(ApprovalError):  # delegate == requester
        decide_with_delegation(f, "req", True, [deleg(delegate="req")], NOW)
    with pytest.raises(ApprovalError):  # đã duyệt ở cấp trước (four-eyes)
        decide_with_delegation(f, "mgr", True, [deleg(delegate="mgr")], NOW)
    with pytest.raises(ApprovalError):
        decide_with_delegation(f, "dep", True, [deleg()], NOW, prior_actors=frozenset({"dep"}))
    with pytest.raises(ApprovalError):
        Delegation("a", "a", NOW, NOW + timedelta(days=1))
    with pytest.raises(ApprovalError):
        Delegation("a", "b", NOW, NOW)
    rej, a = decide_with_delegation(f, "ceo", False, [], NOW)
    assert rej.status is Status.REJECTED and not a.via_delegation
    with pytest.raises(ApprovalError):
        decide_with_delegation(rej, "ceo", True, [], NOW)


def test_delegator_seat_not_reusable():
    two = Flow("req", (Level(frozenset({"ceo", "cfo"}), quorum=2),))
    f, _ = decide_with_delegation(two, "ceo", True, [], NOW)
    with pytest.raises(
        ApprovalError
    ):  # ceo đã duyệt, delegate của ceo không thể duyệt thêm lần nữa
        decide_with_delegation(f, "dep", True, [deleg()], NOW)


def test_t5_never_auto_approves():
    f, _ = decide_with_delegation(flow(), "mgr", True, [], NOW)
    late = t5_state(f, 1, NOW + timedelta(days=30), NOW)
    assert (late.state, late.reminder_due, late.can_execute) == (PENDING_CEO_T5, True, False)
    assert f.status is Status.PENDING
    early = t5_state(f, 1, NOW, NOW + timedelta(days=1))
    assert not early.reminder_due
    assert t5_state(f, 1, NOW, NOW, allow_post_approval=True).can_execute
    assert t5_state(flow(), 1, NOW, NOW).state == "IN_PROGRESS"
    done, _ = decide_with_delegation(f, "ceo", True, [], NOW)
    assert t5_state(done, 1, NOW, NOW).can_execute
    rej, _ = decide_with_delegation(f, "ceo", False, [], NOW)
    assert t5_state(rej, 1, NOW, NOW).state == "REJECTED"


# ---- 2. stacking ----
P = [PercentPromo("a", 2, D(10)), PercentPromo("b", 1, D(20))]


def test_compounding_default_order_and_round():
    r = stack_percent(D(100000), P)
    assert r.applied == ("b", "a") and r.final_price == D(72000) and r.total_discount == D(28000)
    assert stack_percent(D(999), [PercentPromo("x", 1, D(33))]).final_price == D(669)


def test_additive_and_exclusive():
    assert stack_percent(D(100000), P, "ADDITIVE").final_price == D(70000)
    r = stack_percent(D(100000), P, "EXCLUSIVE_BEST_WINS")
    assert r.applied == ("b",) and r.final_price == D(80000)
    assert stack_percent(D(100), [], "EXCLUSIVE_BEST_WINS").final_price == D(100)


def test_cap_floor_override():
    big = [PercentPromo("a", 1, D(40)), PercentPromo("b", 2, D(40))]
    r = stack_percent(D(100000), big)
    assert r.capped and r.final_price == D(50000)
    over = stack_percent(D(100000), [PercentPromo("z", 1, D(100))], max_discount_cap=D(100))
    assert over.final_price == 0
    cost = stack_percent(D(100000), P, cost=D(80000))
    assert cost.floored and cost.final_price == D(80000)
    ok = stack_percent(D(100000), P, cost=D(80000), can_override_price=True)
    assert not ok.floored and ok.final_price == D(72000)
    assert stack_percent(D(100), [], cost=D(150)).final_price == D(100)  # không vượt giá gốc


def test_stack_validation():
    with pytest.raises(ValueError):
        stack_percent(D(1), P, "BAD")
    with pytest.raises(ValueError):
        stack_percent(D(-1), P)
    with pytest.raises(ValueError):
        stack_percent(D(1), P, max_discount_cap=D(101))
    with pytest.raises(ValueError):
        stack_percent(D(1), [PercentPromo("a", 1, D(101))])


@settings(max_examples=200, deadline=None)
@given(
    price=st.decimals(D(0), D(10_000_000), places=0),
    pcts=st.lists(st.decimals(D(0), D(100), places=1), max_size=6),
    mode=st.sampled_from(["COMPOUNDING", "ADDITIVE", "EXCLUSIVE_BEST_WINS"]),
)
def test_stack_invariants(price: D, pcts: list[D], mode: str) -> None:
    promos = [PercentPromo(f"p{i}", i, p) for i, p in enumerate(pcts)]
    r = stack_percent(price, promos, mode)
    assert 0 <= r.final_price <= price
    assert r.final_price >= (price * D("0.5")).quantize(D(1)) - 1  # trần 50% (±1 do làm tròn)


# ---- 3. tích luỹ túi ----
def test_accumulation_bags():
    fac = {"A": D(12), "B": D(1), "C": None}
    part = frozenset({"A", "B", "C", "D"})
    lines = [
        AccLine("A", D(2)),
        AccLine("B", D(5)),
        AccLine("C", D(9)),
        AccLine("X", D(9)),
        AccLine("D", D(1)),
    ]
    acc = accumulated_bags(lines, fac, part)
    assert acc.bags == D(29) and acc.skipped_skus == ("C", "D")
    ret = accumulated_bags([*lines, AccLine("A", D(1), is_return=True)], fac, part)
    assert ret.bags == D(17)
    assert accumulated_bags([AccLine("A", D(1), True)], fac, part).bags == 0
    dup = accumulated_bags([AccLine("C", D(1)), AccLine("C", D(2))], fac, part)
    assert dup.skipped_skus == ("C",)
    zero = accumulated_bags([AccLine("Z", D(1))], {"Z": D(0)}, frozenset({"Z"}))
    assert zero.skipped_skus == ("Z",)


def test_tier_closed_lower_bound():
    tiers = [Tier("T1", D(100)), Tier("T2", D(300)), Tier("T3", D(600))]
    assert pick_tier(D(99), tiers) is None
    t = pick_tier(D(100), tiers)
    assert t is not None and t.name == "T1"
    t = pick_tier(D(599), tiers)
    assert t is not None and t.name == "T2"
    t = pick_tier(D(600), tiers)
    assert t is not None and t.name == "T3"


# ---- 4. geofence ----
HQ = Geofence("HQ", 21.0285, 105.8542, 100.0)


def test_haversine_and_geofence():
    assert haversine_m(21.0, 105.0, 21.0, 105.0) == 0
    d = haversine_m(21.0285, 105.8542, 21.0285, 105.8552)  # ~0.001° kinh độ ≈ 104 m
    assert 95 < d < 115
    assert check_geofence(21.0285, 105.8542, [HQ]).inside
    far = check_geofence(21.0385, 105.8542, [HQ])
    assert not far.inside and far.nearest == "HQ" and far.distance_m > 1000
    none = check_geofence(21.0, 105.0, [])
    assert not none.inside and none.nearest is None
    near = Geofence("B", 21.0290, 105.8542, 100.0)
    assert check_geofence(21.0289, 105.8542, [HQ, near]).nearest == "B"
    assert haversine_m(0, 0, 0, 180) == pytest.approx(20_015_086, rel=1e-3)


def test_coord_validation_and_grid():
    for bad in [(91, 0), (0, 181), (float("nan"), 0), (0, float("inf"))]:
        with pytest.raises(ValueError):
            validate_coord(*bad)
    assert grid_key(21.02851, 105.85421) == grid_key(21.02853, 105.85424)
    assert grid_key(21.0285, 105.8542) != grid_key(21.0286, 105.8542)


# ---- 5. phép năm ----
S = LeaveSettings()


def test_entitlement_and_accrual():
    assert annual_entitlement(S, 0) == 12 and annual_entitlement(S, 4) == 12
    assert annual_entitlement(S, 5) == 13 and annual_entitlement(S, 10) == 14
    assert annual_entitlement(S, 5, D(14)) == 15
    with pytest.raises(ValueError):
        annual_entitlement(S, -1)
    full = [MonthAttendance(D(1))] * 12
    assert accrued_ytd(S, D(12), full, True) == D("12.00")
    half = [MonthAttendance(D("0.5"))] * 6 + [MonthAttendance(D("0.49"))] * 6
    assert accrued_ytd(S, D(12), half, True) == D("6.00")
    prob = [MonthAttendance(D(1), True)] * 2 + [MonthAttendance(D(1))] * 10
    assert accrued_ytd(S, D(12), prob, True) == D("12.00")
    assert accrued_ytd(S, D(12), prob, False) == D("10.00")
    off = LeaveSettings(include_probation_after_confirmed=False)
    assert accrued_ytd(off, D(12), prob, True) == D("10.00")


def test_carry_over_cap_and_expiry():
    assert carry_over_effective(S, D(8), D(0), date(2026, 3, 31), 2026) == 5
    assert carry_over_effective(S, D(8), D(2), date(2026, 4, 1), 2026) == 2
    assert carry_over_effective(S, D(3), D(5), date(2026, 4, 1), 2026) == 3
    assert carry_over_effective(S, D(-1), D(0), date(2026, 1, 1), 2026) == 0


def test_balance_invariant_blocks_overdraw():
    assert remaining(D(2), D(6), D(3), D(1)) == 4
    assert check_request(D(2), D(6), D(3), D(1), D(4)) == 0
    with pytest.raises(LeaveBalanceError):
        check_request(D(2), D(6), D(3), D(1), D("4.5"))
    with pytest.raises(ValueError):
        check_request(D(1), D(1), D(0), D(0), D(0))
