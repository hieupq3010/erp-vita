"""14 edge-case của vita_tender_moq ở mức domain (phần ORM/FrappeTestCase chạy ở CI)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from vita_erp.modules.tender_moq.domain.contract_quota import (
    TenderQuotaExceededError,
    check_call_off,
    release_quota,
)
from vita_erp.modules.tender_moq.domain.forecast_minmax import MTO, MTS, forecast_qty, reorder_qty
from vita_erp.modules.tender_moq.domain.lead_time_sla import LeadTimes, evaluate_sla
from vita_erp.modules.tender_moq.domain.moq_copurchase import (
    COPURCHASE_OR_EXCEPTION,
    POOL_OR_COPURCHASE,
    SELF_ABSORB,
    CostLine,
    PoolLine,
    allocate_shared_cost,
    can_lock_pool,
    classify_risk,
    expiry_risk_index,
    moq_met,
)
from vita_erp.modules.tender_moq.domain.shelf_life_fefo import (
    Batch,
    Requirement,
    allocate,
    compliance_ready,
    evaluate_batch,
)

TODAY = date(2026, 12, 9)


def months(n: int) -> date:
    return TODAY + timedelta(days=int(n * 30.4375))


def batch(bid: str, remaining_months: float, qty: int, ok: bool = True) -> Batch:
    exp = TODAY + timedelta(days=int(remaining_months * 30.4375))
    s = "VERIFIED" if ok else "PENDING"
    return Batch(bid, exp, exp - timedelta(days=730), D(qty), s, s, "GPLH-1" if ok else "")


# ---- Nhóm A ----
def test_tc_a1_fefo_with_shelf_life():
    req = Requirement(TODAY, min_months=D(12))
    r = allocate([batch("L1", 8, 60), batch("L2", 18, 40)], req, D(50))
    assert r.allocations == (("L2", D(40)),) and r.shortage == D(10)
    assert "EXPIRY_BELOW_MONTHS" in r.rejected["L1"]


def test_tc_a2_cq_pending_rejected():
    b = Batch("X", months(20), TODAY - timedelta(days=100), D(5), "VERIFIED", "PENDING", "GPLH")
    assert not compliance_ready(b.co_status, b.cq_status, b.registration_number)
    assert evaluate_batch(b, Requirement(TODAY, D(12))) == ("MISSING_CQ",)


def test_tc_a3_boundary_uses_delivery_date_not_today():
    b = Batch(
        "B",
        TODAY + timedelta(days=370),
        TODAY - timedelta(days=360),
        D(5),
        "VERIFIED",
        "VERIFIED",
        "R",
    )
    assert evaluate_batch(b, Requirement(TODAY, D(12))) == ()  # hôm nay: 12m5d (>=12)
    assert "EXPIRY_BELOW_MONTHS" in evaluate_batch(
        b, Requirement(TODAY + timedelta(days=15), D(12))
    )


def test_tc_a4_fefo_order():
    req = Requirement(TODAY, min_months=D(12))
    r = allocate([batch("A", 6, 100), batch("C", 22, 50), batch("B", 14, 30)], req, D(45))
    assert r.allocations == (("B", D(30)), ("C", D(15))) and r.shortage == 0


def test_ratio_expired_and_missing_reg():
    b = Batch(
        "R",
        TODAY + timedelta(days=100),
        TODAY - timedelta(days=200),
        D(1),
        "VERIFIED",
        "VERIFIED",
        " ",
    )
    out = evaluate_batch(b, Requirement(TODAY, min_ratio=D("0.6667")))
    assert out == ("EXPIRY_BELOW_RATIO", "MISSING_REG_NO")
    gone = Batch("G", TODAY, TODAY - timedelta(days=9), D(1), "VERIFIED", "VERIFIED", "R")
    assert "EXPIRED_AT_DELIVERY" in evaluate_batch(gone, Requirement(TODAY))
    assert evaluate_batch(gone, Requirement(TODAY, require_full_compliance=False)) == (
        "EXPIRED_AT_DELIVERY",
    )
    zero_span = Batch(
        "Z", TODAY + timedelta(days=5), TODAY + timedelta(days=5), D(1), "VERIFIED", "VERIFIED", "R"
    )
    assert "EXPIRY_BELOW_RATIO" in evaluate_batch(zero_span, Requirement(TODAY, min_ratio=D("0.5")))


# ---- Nhóm B ----
def test_tc_b1_forecast_blocks_reorder():
    f = forecast_qty(D(30), D(80), D(0), D(20), D(10))
    assert f == 120 and reorder_qty(MTS, f, D(50), D(150)) == 0


def test_tc_b2_call_off_mr_not_double_ordered():
    f = forecast_qty(D(0), D(0), D(20), D(0), D(0))  # MR thiếu 20 đã mở
    assert reorder_qty(MTS, f, D(10), D(150)) == 0


def test_tc_b3_idempotent_three_runs():
    open_mr = D(0)
    created = []
    for _ in range(3):
        f = forecast_qty(D(10), D(0), open_mr, D(0), D(0))
        q = reorder_qty(MTS, f, D(50), D(150))
        created.append(q)
        open_mr += q
    assert created == [D(140), D(0), D(0)]


def test_tc_b4_mto_never_reorders():
    assert reorder_qty(MTO, D(0), D(50), D(150)) == 0


def test_tc_b5_concurrency_model_sequential_serialization():
    """Hai giao dịch tuần tự hoá bởi row lock: tổng giữ <= tồn lô (khoá thật ở services/CI)."""
    from vita_erp.vita_core.fefo import Lot, reserve_fefo

    left = D(50)
    got = []
    for _ in range(2):
        r = reserve_fefo([Lot("L", date(2030, 1, 1), left)], D(40))
        taken = sum((q for _, q in r.allocations), D(0))
        got.append((taken, r.shortage))
        left -= taken
    assert got == [(D(40), D(0)), (D(10), D(30))] and left == 0


# ---- Nhóm C ----
def test_tc_c1_quota_tolerance_and_hard_block():
    r = check_call_off(D(1000), D(0), D(20), D(950), D(100))
    assert r.uses_tolerance and r.max_allowed_qty == D(1200)
    with pytest.raises(TenderQuotaExceededError):
        check_call_off(D(1000), D(0), D(20), D(1050), D(200))
    assert not check_call_off(D(1000), D(0), D(20), D(0), D(1000)).uses_tolerance
    assert check_call_off(D(1000), D(100), D(0), D(0), D(1100)).effective_won_qty == D(1100)
    with pytest.raises(ValueError):
        check_call_off(D(1), D(0), D(0), D(0), D(0))


def test_tc_c2_cancel_restores_quota():
    assert release_quota(D(1050), D(100)) == D(950)
    assert release_quota(D(10), D(50)) == 0
    with pytest.raises(ValueError):
        release_quota(D(1), D(-1))


# ---- Nhóm D ----
def test_tc_d1_lead_time_red_air():
    lt = LeadTimes(production=0, transit_sea=28, transit_air=5, customs_qc=5, internal_buffer=2)
    assert (lt.sea, lt.air) == (35, 12)
    r = evaluate_sla(TODAY + timedelta(days=20), TODAY, lt)
    assert (r.level, r.recommended_mode, r.needs_exception_approval) == ("RED", "AIR", True)
    assert (r.slack_sea, r.slack_air) == (-15, 8)


def test_sla_levels_and_local():
    lt = LeadTimes(7, 25, 5, 5, 2)  # sea 39, air 19
    assert evaluate_sla(TODAY + timedelta(days=46), TODAY, lt).level == "GREEN"
    assert evaluate_sla(TODAY + timedelta(days=45), TODAY, lt).level == "YELLOW"
    assert evaluate_sla(TODAY + timedelta(days=39), TODAY, lt).level == "YELLOW"
    r = evaluate_sla(TODAY + timedelta(days=10), TODAY, lt)
    assert (r.recommended_mode, r.suggest_extension_request, r.needs_exception_approval) == (
        "LOCAL",
        True,
        False,
    )


def test_tc_d2_lock_pool_rules():
    lines = [PoolLine("INTERNAL_DEMAND", "CONFIRMED"), PoolLine("EXTERNAL_PARTNER", "PROPOSED")]
    ok, why = can_lock_pool("CO_PURCHASE", "", lines, True, False)
    assert not ok and why == ("MISSING_IMPORTER_ENTITY", "PARTNER_NOT_CONFIRMED")
    lines2 = [PoolLine("EXTERNAL_PARTNER", "DEPOSITED")]
    assert can_lock_pool("CO_PURCHASE", "Cty A", lines2, True, False) == (True, ())
    assert can_lock_pool("INTERNAL", "", lines, False, False) == (False, ("MOQ_NOT_MET",))
    assert can_lock_pool("INTERNAL", "", lines, False, True)[0]
    assert moq_met(D(10), D(10), D(5), D(5)) and not moq_met(D(9), D(10), D(5), D(5))
    assert not moq_met(D(10), D(10), D(4), D(5))


def test_tc_d3_landed_cost_and_risk():
    lines = [CostLine(D(100), D(1), D(1))] * 3
    out = allocate_shared_cost(D("10000000"), lines, "FOB_VALUE", 0)
    assert out == [D("3333334"), D("3333333"), D("3333333")]
    w = allocate_shared_cost(
        D("10"), [CostLine(D(1), D(1), D(3)), CostLine(D(1), D(3), D(1))], "WEIGHT", 0
    )
    c = allocate_shared_cost(
        D("10"), [CostLine(D(1), D(1), D(3)), CostLine(D(1), D(3), D(1))], "CBM", 0
    )
    assert w == [D(2), D(8)] or w == [D(3), D(7)]
    assert c[0] > c[1]
    with pytest.raises(ValueError):
        allocate_shared_cost(D(1), lines, "BAD")
    assert classify_risk(expiry_risk_index(D(18), D(12))) == COPURCHASE_OR_EXCEPTION
    assert classify_risk(D("0.6")) == SELF_ABSORB
    assert classify_risk(D("0.61")) == POOL_OR_COPURCHASE
    assert classify_risk(D(1)) == POOL_OR_COPURCHASE
    with pytest.raises(ValueError):
        expiry_risk_index(D(1), D(0))
