"""Domain G072 (Thầu/MOQ): lưới phân bổ, hàng đợi nhu cầu, gợi ý Min/Max, tháp điều khiển, gom MOQ, AI parse.

Test sắc (biên, từng nhánh) để mutation score >= 80%. Không chạm frappe.
"""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from vita_erp.modules.tender_moq.domain import allocation as al
from vita_erp.modules.tender_moq.domain import control as ct
from vita_erp.modules.tender_moq.domain import demand as dm
from vita_erp.modules.tender_moq.domain import minmax_suggest as mm
from vita_erp.modules.tender_moq.domain import pooling as pl
from vita_erp.modules.tender_moq.domain.ai_parse import parse_contract, parse_dispatch
from vita_erp.modules.tender_moq.domain.tower import PoolLineVal

Z = D(0)


# ---------------------------------------------------------------- allocation
def test_classify_branch_green_when_fully_allocated() -> None:
    assert al.classify_branch(D(10), D(10), al.RED) == al.GREEN
    assert al.classify_branch(D(0), D(0), al.RED) == al.GREEN
    assert al.classify_branch(D(10), D(11), al.RED) == al.GREEN


def test_classify_branch_shortage_follows_lead_light() -> None:
    assert al.classify_branch(D(10), D(9), al.RED) == al.RED
    assert al.classify_branch(D(10), D(9), al.GREEN) == al.YELLOW
    assert al.classify_branch(D(10), D(0), al.YELLOW) == al.YELLOW
    # chưa có đèn lead time: giữ được một phần là Vàng, không giữ được gì là Đỏ
    assert al.classify_branch(D(10), D(1), al.NONE) == al.YELLOW
    assert al.classify_branch(D(10), D(0), al.NONE) == al.RED


def test_classify_branch_rejects_negative() -> None:
    with pytest.raises(ValueError):
        al.classify_branch(D(-1), D(0), al.GREEN)
    with pytest.raises(ValueError):
        al.classify_branch(D(1), D(-1), al.GREEN)
    # biên 0 hợp lệ
    assert al.classify_branch(D(0), D(0), al.GREEN) == al.GREEN


def test_worst() -> None:
    assert al.worst([]) == al.GREEN
    assert al.worst([al.GREEN, al.GREEN]) == al.GREEN
    assert al.worst([al.GREEN, al.YELLOW]) == al.YELLOW
    assert al.worst([al.YELLOW, al.RED, al.GREEN]) == al.RED
    assert al.worst([al.RED, al.YELLOW]) == al.RED
    assert al.worst(["LẠ"]) == al.GREEN


def test_allocation_status() -> None:
    assert al.allocation_status([], []) == al.RECEIVED
    assert al.allocation_status([D(0)], [D(0)]) == al.RECEIVED
    assert al.allocation_status([D(10), D(5)], [D(10), D(5)]) == al.FULLY_ALLOCATED
    assert al.allocation_status([D(10)], [D(11)]) == al.FULLY_ALLOCATED
    assert al.allocation_status([D(10), D(5)], [D(10), D(0)]) == al.PARTIALLY_ALLOCATED
    assert al.allocation_status([D(10)], [D(0)]) == al.SHORTAGE
    with pytest.raises(ValueError):
        al.allocation_status([D(1)], [])


def test_grid_row_invariants() -> None:
    r = al.grid_row(D(100), D(60), D(80), al.GREEN)
    assert (r.allocatable, r.shortage, r.excluded, r.branch) == (D(60), D(20), D(40), al.YELLOW)
    assert r.allocatable + r.shortage == r.need
    full = al.grid_row(D(100), D(100), D(80), al.RED)
    assert (full.allocatable, full.shortage, full.excluded, full.branch) == (D(80), Z, Z, al.GREEN)
    # eligible > physical (không xảy ra thực tế): excluded không âm
    assert al.grid_row(D(5), D(9), D(3), al.GREEN).excluded == Z
    red = al.grid_row(D(10), D(0), D(4), al.RED)
    assert (red.shortage, red.branch) == (D(4), al.RED)
    for bad in ((-1, 0, 0), (0, -1, 0), (0, 0, -1)):
        with pytest.raises(ValueError):
            al.grid_row(D(bad[0]), D(bad[1]), D(bad[2]), al.GREEN)


# -------------------------------------------------------------------- demand
def test_next_actions_by_status() -> None:
    assert dm.next_actions(dm.OPEN, "GREEN", "SEA", D(10), Z) == (dm.ACT_VERIFY,)
    assert dm.next_actions(dm.AIR_APPROVAL, "RED", "AIR", D(10), Z) == (dm.ACT_APPROVE_AIR,)
    for st in (dm.IN_POOL, dm.PO_CREATED, dm.RECEIVED, dm.CANCELLED):
        assert dm.next_actions(st, "GREEN", "SEA", D(10), Z) == ()


def test_next_actions_verified_rules() -> None:
    v = dm.VERIFIED
    assert dm.next_actions(v, "RED", "AIR", D(10), Z) == (dm.ACT_AIR,)
    # đèn Đỏ nhưng không phải Air: vẫn đi đường thường
    assert dm.next_actions(v, "RED", "LOCAL", D(10), Z) == (dm.ACT_PO, dm.ACT_POOL)
    assert dm.next_actions(v, "GREEN", "AIR", D(10), Z) == (dm.ACT_PO, dm.ACT_POOL)
    # dưới MOQ phải vào rổ
    assert dm.next_actions(v, "GREEN", "SEA", D(99), D(100)) == (dm.ACT_POOL,)
    # đúng bằng MOQ: được PO
    assert dm.next_actions(v, "GREEN", "SEA", D(100), D(100)) == (dm.ACT_PO, dm.ACT_POOL)
    # MOQ = 0: không ràng buộc
    assert dm.next_actions(v, "GREEN", "SEA", D(1), Z) == (dm.ACT_PO, dm.ACT_POOL)


def test_demand_constants() -> None:
    assert dm.ACT_VERIFY in dm.WAREHOUSE_ACTIONS
    assert (
        dm.ACT_PO in dm.BUYER_ACTIONS
        and dm.ACT_POOL in dm.BUYER_ACTIONS
        and dm.ACT_AIR in dm.BUYER_ACTIONS
    )
    assert (
        dm.ACT_APPROVE_AIR not in dm.BUYER_ACTIONS
        and dm.ACT_APPROVE_AIR not in dm.WAREHOUSE_ACTIONS
    )
    assert set(dm.OPEN_STATES).isdisjoint(dm.INCOMING_STATES)


def test_verified_need() -> None:
    # đơn gọi thiếu: không đổi
    assert dm.verified_need(dm.SOURCE_CALL_OFF, D(7), D(1000), Z, D(10), D(20)) == D(7)
    # Min/Max: tồn thực tế + dự báo khác < Min thì bù tới Max
    assert dm.verified_need(dm.SOURCE_MIN_MAX, D(7), D(3), D(2), D(10), D(20)) == D(15)
    # đủ trên Min: 0 (huỷ nhu cầu ma)
    assert dm.verified_need(dm.SOURCE_MIN_MAX, D(7), D(10), Z, D(10), D(20)) == Z
    assert dm.verified_need(dm.SOURCE_MIN_MAX, D(7), D(30), Z, D(10), D(20)) == Z
    with pytest.raises(ValueError):
        dm.verified_need(dm.SOURCE_MIN_MAX, D(7), D(-1), Z, D(10), D(20))
    assert dm.verified_need(dm.SOURCE_MIN_MAX, D(7), Z, Z, D(10), D(20)) == D(20)


# -------------------------------------------------------------- minmax_suggest
def test_weekly_buckets() -> None:
    today = date(2026, 12, 10)
    ev = [
        (today, D(5)),  # tuần 0
        (today - timedelta(days=6), D(1)),  # tuần 0
        (today - timedelta(days=7), D(2)),  # tuần 1
        (today - timedelta(days=83), D(4)),  # tuần 11 (84 ngày = 12 tuần)
        (today - timedelta(days=84), D(100)),  # ngoài cửa sổ
        (today + timedelta(days=1), D(100)),  # tương lai
    ]
    b = mm.weekly_buckets(ev, today)
    assert len(b) == 12
    assert b[0] == D(6) and b[1] == D(2) and b[11] == D(4)
    assert sum(b, Z) == D(12)
    assert mm.weekly_buckets([(today, D(3))], today, weeks=1) == [D(3)]
    with pytest.raises(ValueError):
        mm.weekly_buckets([], today, weeks=0)


def test_suggest_none_when_insufficient() -> None:
    assert mm.suggest_min_max([D(1)] * 3, 14) is None
    assert mm.suggest_min_max([Z] * 8, 14) is None
    assert mm.suggest_min_max([D(1), D(1), D(1), D(-1)], 14) is None


def test_suggest_constant_demand_has_no_safety() -> None:
    s = mm.suggest_min_max([D(10)] * 8, 14, review_days=28)
    assert s is not None
    assert (s.mean_weekly, s.sigma_weekly, s.safety_stock, s.weeks) == (D(10), Z, Z, 8)
    assert s.min_qty == D(20)  # 10 * 2 tuần
    assert s.max_qty == D(60)  # Min + 10 * 28/7


def test_suggest_with_variance_and_moq_floor() -> None:
    s = mm.suggest_min_max([D(0), D(20)] * 4, 7, z=D(2), review_days=0)
    assert s is not None
    assert s.mean_weekly == D(10)
    assert s.sigma_weekly > 0 and s.safety_stock == D(2) * s.sigma_weekly * D(1)
    assert s.min_qty == (D(10) + s.safety_stock).to_integral_value(rounding="ROUND_CEILING")
    # MOQ nâng Max
    big = mm.suggest_min_max([D(10)] * 8, 7, review_days=0, moq=D(500))
    assert big is not None and big.max_qty == big.min_qty + 500
    # Max >= Min luôn đúng với MOQ = 0
    flat = mm.suggest_min_max([D(10)] * 8, 7, review_days=0)
    assert flat is not None and flat.max_qty == flat.min_qty


def test_suggest_rejects_negative_params() -> None:
    for kw in ({"lead_days": -1}, {"review_days": -1}, {"z": D(-1)}, {"moq": D(-1)}):
        args: dict[str, object] = {"weekly": [D(1)] * 8, "lead_days": 7}
        args.update(kw)
        with pytest.raises(ValueError):
            mm.suggest_min_max(**args)  # type: ignore[arg-type]
    # lead = 0 hợp lệ
    s = mm.suggest_min_max([D(7)] * 4, 0, review_days=0)
    assert s is not None and s.min_qty == Z


# ------------------------------------------------------------------- control
def test_called_value_and_running_value() -> None:
    c = ct.ContractValue(D(1000), D(100), D(40))
    assert ct.called_value(c) == D(400)
    assert ct.called_value(ct.ContractValue(D(1000), D(100), D(150))) == D(
        1000
    )  # dung sai không làm vượt
    assert ct.called_value(ct.ContractValue(D(1000), Z, D(5))) == Z
    assert ct.called_value(ct.ContractValue(Z, D(10), D(5))) == Z
    total, called, pct = ct.running_value([c, ct.ContractValue(D(500), D(10), D(10))])
    assert (total, called, pct) == (D(1500), D(900), D("60.0"))
    assert ct.running_value([]) == (Z, Z, Z)


def test_last_compliant_delivery() -> None:
    exp, mfg = date(2027, 6, 30), date(2026, 6, 30)
    # chỉ yêu cầu tháng: ceil(6 * 30.4375) = 183 ngày
    assert ct.last_compliant_delivery(exp, mfg, D(6), Z) == exp - timedelta(days=183)
    # chỉ yêu cầu tỷ lệ: ceil(0.4 * 365) = 146
    assert ct.last_compliant_delivery(exp, mfg, Z, D("0.4")) == exp - timedelta(days=146)
    # lấy mức chặt hơn
    assert ct.last_compliant_delivery(exp, mfg, D(1), D("0.4")) == exp - timedelta(days=146)
    assert ct.last_compliant_delivery(exp, mfg, D(6), D("0.1")) == exp - timedelta(days=183)
    # không có yêu cầu: tối thiểu còn 1 ngày
    assert ct.last_compliant_delivery(exp, mfg, Z, Z) == exp - timedelta(days=1)
    # vòng đời không hợp lệ + có tỷ lệ: không bao giờ đạt
    assert ct.last_compliant_delivery(mfg, exp, Z, D("0.4")) < date(1950, 1, 1)
    with pytest.raises(ValueError):
        ct.last_compliant_delivery(exp, mfg, D(-1), Z)
    with pytest.raises(ValueError):
        ct.last_compliant_delivery(exp, mfg, Z, D(-1))


def test_lot_watch_states_and_boundaries() -> None:
    mfg, exp = date(2026, 1, 1), date(2027, 1, 1)
    today = date(2026, 12, 10)
    # last = exp - 1 ngày = 2026-12-31 => còn 21 ngày => SOON
    assert ct.lot_watch(exp, mfg, Z, Z, today) == (ct.LOT_SOON, 21)
    # đúng biên 60 ngày: vẫn SOON; 61: OK
    last = date(2026, 12, 31)
    assert ct.lot_watch(exp, mfg, Z, Z, last - timedelta(days=60))[0] == ct.LOT_SOON
    assert ct.lot_watch(exp, mfg, Z, Z, last - timedelta(days=61))[0] == ct.LOT_OK
    # hôm nay đúng ngày cuối: 0 ngày => SOON; quá 1 ngày => BELOW_NOW
    assert ct.lot_watch(exp, mfg, Z, Z, last) == (ct.LOT_SOON, 0)
    assert ct.lot_watch(exp, mfg, Z, Z, last + timedelta(days=1)) == (ct.LOT_BELOW_NOW, -1)
    # horizon tuỳ chỉnh
    assert ct.lot_watch(exp, mfg, Z, Z, today, horizon_days=20)[0] == ct.LOT_OK
    assert ct.lot_watch(exp, mfg, Z, Z, today, horizon_days=21)[0] == ct.LOT_SOON


def test_strictest_and_queue_order_and_severity() -> None:
    assert ct.strictest([]) == (Z, Z)
    assert ct.strictest([(D(3), D("0.5")), (D(6), D("0.2"))]) == (D(6), D("0.5"))
    items = [
        ct.QueueItem("c", ct.SEV_MEDIUM, 1),
        ct.QueueItem("b", ct.SEV_HIGH, 5),
        ct.QueueItem("a", ct.SEV_HIGH, 5),
        ct.QueueItem("z", ct.SEV_CRITICAL, 9),
        ct.QueueItem("y", ct.SEV_HIGH, 2),
        ct.QueueItem("x", "lạ", 0),
    ]
    assert [i.key for i in ct.queue_order(items)] == ["z", "y", "a", "b", "c", "x"]
    assert ct.deadline_severity(None) is None
    assert ct.deadline_severity(73) is None
    assert ct.deadline_severity(72) == ct.SEV_HIGH
    assert ct.deadline_severity(25) == ct.SEV_HIGH
    assert ct.deadline_severity(24) == ct.SEV_CRITICAL
    assert ct.deadline_severity(-5) == ct.SEV_CRITICAL


# ------------------------------------------------------------------- pooling
def _ln(kind: str, status: str, qty: int) -> PoolLineVal:
    return PoolLineVal("p", kind, status, D(qty), D(qty * 10), Z, Z)


def test_hours_left() -> None:
    now = datetime(2026, 12, 10, 8, 0, 0)
    assert pl.hours_left(None, now) is None
    assert pl.hours_left(now + timedelta(hours=72, minutes=59), now) == 72
    assert pl.hours_left(now + timedelta(hours=1), now) == 1
    assert pl.hours_left(now, now) == 0
    assert pl.hours_left(now - timedelta(minutes=1), now) == -1


def test_committed_groups() -> None:
    lines = [
        _ln("INTERNAL_DEMAND", "PROPOSED", 10),
        _ln("INTERNAL_PROACTIVE", "PROPOSED", 20),
        _ln("EXTERNAL_PARTNER", "CONFIRMED", 30),
        _ln("EXTERNAL_PARTNER", "DEPOSITED", 5),
        _ln("EXTERNAL_PARTNER", "PROPOSED", 40),
        _ln("EXTERNAL_PARTNER", "WITHDRAWN", 99),
        _ln("INTERNAL_DEMAND", "WITHDRAWN", 99),
    ]
    assert pl.committed(lines) == {
        "required": D(10),
        "planned": D(20),
        "partner": D(35),
        "pending": D(40),
    }
    assert pl.committed([]) == {"required": Z, "planned": Z, "partner": Z, "pending": Z}


def test_segments_sum_to_100_and_shortfall() -> None:
    lines = [_ln("INTERNAL_DEMAND", "PROPOSED", 30), _ln("EXTERNAL_PARTNER", "CONFIRMED", 20)]
    segs = pl.segments(lines, D(100))
    assert [s.key for s in segs] == [
        pl.SEG_REQUIRED,
        pl.SEG_PLANNED,
        pl.SEG_PARTNER,
        pl.SEG_SHORTFALL,
    ]
    assert [s.qty for s in segs] == [D(30), Z, D(20), D(50)]
    assert sum((s.pct for s in segs), Z) == D(100)
    assert [s.pct for s in segs] == [D("30.0"), Z, D("20.0"), D("50.0")]
    # đã vượt MOQ: không có đoạn thiếu, vẫn đầy 100%
    over = pl.segments(lines, D(10))
    assert over[3].qty == Z and sum((s.pct for s in over), Z) == D(100)
    # lẻ: Largest Remainder vẫn cộng đúng 100.0
    odd = pl.segments(
        [_ln("INTERNAL_DEMAND", "PROPOSED", 1), _ln("INTERNAL_PROACTIVE", "PROPOSED", 1)], D(3)
    )
    assert sum((s.pct for s in odd), Z) == D(100)
    # rỗng + MOQ 0: không có số liệu
    empty = pl.segments([], Z)
    assert all(s.pct == Z and s.qty == Z for s in empty)
    with pytest.raises(ValueError):
        pl.segments([], D(-1))


def test_segments_tiny_fractional_moq_regression() -> None:
    """MOQ lẻ 0,001 trước đây làm Largest Remainder chia cho 0 (trọng số bị cắt về nguyên)."""
    segs = pl.segments([], D("0.001"))
    assert segs[3].qty == D("0.001") and sum((x.pct for x in segs), Z) == D(100)
    one = pl.segments([_ln("INTERNAL_DEMAND", "PROPOSED", 1)], D("0.001"))
    assert one[0].pct == D(100)


def test_pool_status_precedence() -> None:
    kw = {
        "locked": False,
        "po_reference": "",
        "exception_requested": False,
        "moq_ok": False,
        "remaining_hours": None,
    }

    def st(pool_type: str = "INTERNAL", **over: object) -> str:
        return pl.pool_status(pool_type, **{**kw, **over})  # type: ignore[arg-type]

    assert st() == pl.OPEN_INTERNAL
    assert st("CO_PURCHASE") == pl.OPEN_COPURCHASE
    assert st(po_reference="PO-1", locked=True, moq_ok=True) == pl.PO_ISSUED
    assert st(locked=True, exception_requested=True) == pl.LOCKED
    assert st(exception_requested=True, moq_ok=True) == pl.EXCEPTION_APPROVAL
    assert st(moq_ok=True, remaining_hours=1) == pl.MOQ_MET
    assert st(remaining_hours=72) == pl.DEADLINE_ALERT
    assert st(remaining_hours=-3) == pl.DEADLINE_ALERT
    assert st(remaining_hours=73) == pl.OPEN_INTERNAL
    assert st("CO_PURCHASE", remaining_hours=73) == pl.OPEN_COPURCHASE
    assert set(pl.POOL_STATUSES) >= {pl.PO_ISSUED, pl.LOCKED, pl.MOQ_MET}


def test_safe_window() -> None:
    assert pl.safe_window_months(D(36)) == D("36") * pl.SAFE_WINDOW_RATIO
    assert pl.safe_window_months(D(12), D("0.5")) == D(6)
    with pytest.raises(ValueError):
        pl.safe_window_months(Z)
    with pytest.raises(ValueError):
        pl.safe_window_months(D(12), Z)


def test_decision_card_picks_self_absorb_when_safe() -> None:
    # gap = 100 - 60 = 40; nhu cầu 40/tháng => 1 tháng; cửa sổ 12*0.6667 = 8.0004 => chỉ số ~0.125
    c = pl.decision_card(D(100), D(60), Z, Z, D(40), D(12), "INTERNAL")
    assert c.gap == D(40) and c.recommended == "SELF_ABSORB" and not c.needs_exception
    assert [o.code for o in c.options] == ["SELF_ABSORB", "INTERNAL_POOL", "CO_PURCHASE"]
    assert c.options[0].available and not c.options[1].available and not c.options[2].available
    assert c.options[0].m_consume == D(1)


def test_decision_card_prefers_copurchase_when_selfabsorb_risky() -> None:
    # gap 1000, nhu cầu 100/tháng => 10 tháng; cửa sổ 12*.6667=8.0004 => chỉ số 1.25 (>1)
    c = pl.decision_card(D(1000), Z, Z, D(900), D(100), D(12), "CO_PURCHASE")
    assert c.options[0].index is not None and c.options[0].index > 1
    co = c.options[2]
    assert (
        co.available and co.absorbed_qty == D(100) and co.index is not None and co.index <= D("0.6")
    )
    assert c.recommended == "CO_PURCHASE" and not c.needs_exception


def test_decision_card_internal_pool_and_exception() -> None:
    # INTERNAL_POOL khả dụng khi có phần dự kiến; gap 100, planned 50 => 50
    c = pl.decision_card(D(200), D(100), D(50), Z, D(25), D(12), "INTERNAL")
    assert c.options[1].available and c.options[1].absorbed_qty == D(50)
    # tự gánh 100/25 = 4 tháng (0.4999) <= 0.6 => chọn SELF_ABSORB (thứ tự ưu tiên)
    assert c.recommended == "SELF_ABSORB"
    # mọi phương án đều > 1: cần ngoại lệ, chọn chỉ số thấp nhất
    hard = pl.decision_card(D(10000), Z, D(1000), Z, D(10), D(12), "INTERNAL")
    assert hard.needs_exception and hard.recommended == "INTERNAL_POOL"
    # không có nhu cầu nền: không tính được chỉ số
    none = pl.decision_card(D(100), Z, Z, Z, Z, D(12), "INTERNAL")
    assert (
        none.options[0].index is None and none.needs_exception and none.recommended == "SELF_ABSORB"
    )
    # đủ nhu cầu bắt buộc: gap 0
    zero = pl.decision_card(D(100), D(100), Z, Z, D(5), D(12), "INTERNAL")
    assert zero.gap == Z and zero.recommended == "SELF_ABSORB" and not zero.needs_exception
    for bad in (
        (D(-1), Z, Z, Z, Z),
        (Z, D(-1), Z, Z, Z),
        (Z, Z, D(-1), Z, Z),
        (Z, Z, Z, D(-1), Z),
        (Z, Z, Z, Z, D(-1)),
    ):
        with pytest.raises(ValueError):
            pl.decision_card(bad[0], bad[1], bad[2], bad[3], bad[4], D(12), "INTERNAL")


def test_decision_card_limit_boundaries() -> None:
    # chỉ số đúng 0.6 chọn tự gánh: cửa sổ = 10 * 0.6 = 6 tháng (ratio tuỳ chỉnh qua shelf 9, 6.0003) -> dùng số nguyên:
    # shelf 15 => window 10.0005; m = 6.00030 => index 0.6 xấp xỉ; dùng bất đẳng thức qua classify.
    c = pl.decision_card(
        D(60), Z, Z, Z, D(10), D(15), "INTERNAL"
    )  # m = 6, window = 10.0005 => 0.59997
    assert c.recommended == "SELF_ABSORB"
    c2 = pl.decision_card(
        D(70), Z, Z, Z, D(10), D(15), "INTERNAL"
    )  # m = 7 => 0.69993 (<=1) vẫn chọn do không có phương án tốt hơn
    assert c2.recommended == "SELF_ABSORB" and not c2.needs_exception
    c3 = pl.decision_card(D(110), Z, Z, Z, D(10), D(15), "INTERNAL")  # m = 11 => 1.0999 > 1
    assert c3.needs_exception


def test_unit_landed_cost() -> None:
    assert pl.unit_landed_cost(D(1000), D(500), D(3)) == D(500)
    assert pl.unit_landed_cost(D(100), Z, D(3)) == D(33)
    assert pl.unit_landed_cost(D(101), Z, D(2)) == D(50) or pl.unit_landed_cost(
        D(101), Z, D(2)
    ) == D(51)
    for q in (Z, D(-1)):
        with pytest.raises(ValueError):
            pl.unit_landed_cost(D(1), D(1), q)


# ------------------------------------------------------------------ ai_parse
def test_parse_contract_valid_and_hostile() -> None:
    raw = json.dumps(
        {
            "contract_no": "  215/2026/HĐ  ",
            "bid_decision_no": 5,
            "start_date": "2026-01-02T00:00:00",
            "end_date": "2027-13-45",
            "min_shelf_life_months": "6",
            "min_shelf_life_ratio": "0.4",
            "delivery_sla_days": 7,
            "items": [
                {"item": "GT-01", "qty": "1,000", "unit_price": "5000.5"},
                {"name": "KL-22", "qty": 20},
                {"item": "BAD", "qty": -5},
                {"item": "", "qty": 5},
                {"item": "ZERO", "qty": 0},
                {"item": "NAN", "qty": "nan"},
                {"item": "BOOL", "qty": True},
                "rác",
            ],
            "extra": "bị bỏ",
        }
    )
    out = parse_contract(f"Đây là kết quả: ```json\n{raw}\n``` hết")
    assert out["contract_no"] == "215/2026/HĐ"
    assert out["bid_decision_no"] == ""
    assert out["start_date"] == "2026-01-02" and out["end_date"] == ""
    assert (
        out["min_shelf_life_months"],
        out["min_shelf_life_ratio"],
        out["delivery_sla_days"],
    ) == ("6", "0.4", "7")
    assert out["items"] == [
        {"item": "GT-01", "qty": "1000", "unit_price": "5000.5"},
        {"item": "KL-22", "qty": "20", "unit_price": ""},
    ]
    assert "extra" not in out


def test_parse_contract_ratio_and_garbage() -> None:
    assert parse_contract(json.dumps({"min_shelf_life_ratio": "1"}))["min_shelf_life_ratio"] == "1"
    assert (
        parse_contract(json.dumps({"min_shelf_life_ratio": "1.01"}))["min_shelf_life_ratio"] == ""
    )
    assert parse_contract(json.dumps({"min_shelf_life_ratio": "0"}))["min_shelf_life_ratio"] == ""
    for junk in ("", "không phải json", "{hỏng", "[1,2]", "{}", "null"):
        out = parse_contract(junk)
        assert out["items"] == [] and out["contract_no"] == "" and out["start_date"] == ""
    assert parse_contract(None)["items"] == []  # type: ignore[arg-type]
    assert parse_contract(json.dumps({"items": "x"}))["items"] == []


def test_parse_dispatch() -> None:
    raw = json.dumps(
        {
            "doc_ref": " CV 1233 ",
            "delivery_date": "2026-12-24",
            "items": [{"item": "GT", "qty": "4000"}, {"item": "X", "qty": "0"}],
        }
    )
    out = parse_dispatch(raw)
    assert out == {
        "doc_ref": "CV 1233",
        "delivery_date": "2026-12-24",
        "items": [{"item": "GT", "qty": "4000"}],
    }
    assert parse_dispatch("không có json")["items"] == []
    assert parse_dispatch(json.dumps({"delivery_date": 5}))["delivery_date"] == ""
    long = "x" * 500
    assert len(parse_dispatch(json.dumps({"doc_ref": long}))["doc_ref"]) == 200


def test_parse_item_cap() -> None:
    items = [{"item": f"I{i}", "qty": 1} for i in range(300)]
    assert len(parse_dispatch(json.dumps({"items": items}))["items"]) == 200


# ------------------------------------------------ sắc hoá mutation: control.py
def test_control_dataclasses_are_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        ct.ContractValue(D(1), D(1), D(1)).value = D(2)  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        ct.QueueItem("k", ct.SEV_HIGH, 1).key = "z"  # type: ignore[misc]


def test_called_value_exact_boundaries() -> None:
    # SL hiệu lực đúng 1 và giá trị đúng 1 vẫn tính theo tỷ lệ (không bị coi là rỗng)
    assert ct.called_value(ct.ContractValue(D(1000), D(1), D(1))) == D(1000)
    assert ct.called_value(ct.ContractValue(D(1), D(10), D(5))) == D("0.5")
    assert ct.called_value(ct.ContractValue(D(1000), D(4), D(1))) == D(250)
    assert ct.called_value(ct.ContractValue(D(1000), D(4), Z)) == Z
    assert ct.called_value(ct.ContractValue(D(1000), D(4), D(4))) == D(1000)


def test_running_value_pct_exact() -> None:
    assert ct.running_value([ct.ContractValue(D(1), D(1), D(1))]) == (D(1), D(1), D("100.0"))
    assert ct.running_value([ct.ContractValue(D(3), D(3), D(1))])[2] == D("33.3")
    assert ct.running_value([ct.ContractValue(D(8), D(8), D(1))])[2] == D("12.5")
    assert str(ct.running_value([ct.ContractValue(D(8), D(8), D(1))])[2]) == "12.5"
    assert ct.running_value([ct.ContractValue(Z, D(8), D(1))]) == (Z, Z, Z)


def test_last_compliant_delivery_exact_thresholds() -> None:
    exp, mfg = date(2027, 6, 30), date(2026, 6, 30)
    # tháng đúng 1: ceil(30,4375) = 31 ngày (không rơi về mặc định 1 ngày)
    assert ct.last_compliant_delivery(exp, mfg, D(1), Z) == exp - timedelta(days=31)
    # tỷ lệ đúng 1: toàn bộ vòng đời 365 ngày
    assert ct.last_compliant_delivery(exp, mfg, Z, D(1)) == exp - timedelta(days=365)
    # tỷ lệ 0 + vòng đời không hợp lệ: chỉ cần còn 1 ngày, không bị coi là "không bao giờ đạt"
    assert ct.last_compliant_delivery(mfg, exp, Z, Z) == mfg - timedelta(days=1)
    # vòng đời đúng 1 ngày: 0,5 * 1 -> 1 ngày; vòng đời 0 hoặc âm: NEVER_DAYS đúng 36500 ngày
    assert ct.last_compliant_delivery(mfg + timedelta(days=1), mfg, Z, D("0.5")) == mfg
    assert ct.last_compliant_delivery(mfg, mfg, Z, D("0.5")) == mfg - timedelta(days=36500)
    assert ct.last_compliant_delivery(mfg, exp, Z, D("0.5")) == mfg - timedelta(days=36500)
    assert ct.NEVER_DAYS == 36500


def test_queue_order_severity_ranks_are_strict() -> None:
    # cùng hạn: critical < high < medium, không phụ thuộc khoá
    assert [
        i.key
        for i in ct.queue_order(
            [ct.QueueItem("a", ct.SEV_HIGH, 5), ct.QueueItem("z", ct.SEV_CRITICAL, 5)]
        )
    ] == ["z", "a"]
    assert [
        i.key
        for i in ct.queue_order(
            [ct.QueueItem("a", ct.SEV_MEDIUM, 5), ct.QueueItem("z", ct.SEV_HIGH, 5)]
        )
    ] == ["z", "a"]
    assert [
        i.key
        for i in ct.queue_order([ct.QueueItem("a", "lạ", 5), ct.QueueItem("z", ct.SEV_MEDIUM, 5)])
    ] == ["z", "a"]


# ------------------------------------------------ sắc hoá mutation: pooling.py
def test_pooling_dataclasses_are_frozen() -> None:
    seg = pl.segments([], Z)[0]
    with pytest.raises(FrozenInstanceError):
        seg.pct = D(1)  # type: ignore[misc]
    card = pl.decision_card(D(10), Z, Z, Z, D(5), D(12), "INTERNAL")
    with pytest.raises(FrozenInstanceError):
        card.gap = D(1)  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        card.options[0].code = "X"  # type: ignore[misc]


def test_segments_exact_one_decimal_largest_remainder() -> None:
    segs = pl.segments(
        [_ln("INTERNAL_DEMAND", "PROPOSED", 1), _ln("INTERNAL_PROACTIVE", "PROPOSED", 1)], D(3)
    )
    pcts = [s.pct for s in segs]
    assert pcts == [D("33.4"), D("33.3"), Z, D("33.3")]
    assert all(p.as_tuple().exponent == -1 for p in pcts)  # đúng 1 chữ số thập phân
    assert sum(pcts, Z) == D(100)
    assert len(segs) == 4
    # trọng số rất nhỏ vẫn chia đúng, không bị cắt về 0
    tiny = pl.segments(
        [_ln("INTERNAL_DEMAND", "PROPOSED", 0), _ln("EXTERNAL_PARTNER", "CONFIRMED", 0)], D("0.002")
    )
    assert [s.pct for s in tiny] == [Z, Z, Z, D("100.0")]


def test_decision_card_option_availability_matrix() -> None:
    def av(planned: int, partner: int, pool_type: str) -> tuple[bool, bool]:
        c = pl.decision_card(D(1000), Z, D(planned), D(partner), D(100), D(12), pool_type)
        return c.options[1].available, c.options[2].available

    assert av(0, 0, "CO_PURCHASE") == (False, False)
    assert av(1, 1, "CO_PURCHASE") == (True, True)  # đúng 1 vẫn khả dụng
    assert av(5, 0, "CO_PURCHASE") == (True, False)  # không có đối tác cam kết
    assert av(0, 5, "CO_PURCHASE") == (False, True)
    assert av(5, 5, "INTERNAL") == (True, False)  # rổ nội bộ: không có phương án mua chung
    assert av(0, 5, "INTERNAL") == (False, False)
    assert av(0, 0, "INTERNAL") == (False, False)


def test_decision_card_option_values_exact() -> None:
    # absorbed đúng 1 và nhu cầu đúng 1/tháng: tiêu thụ 1 tháng (không bị coi là 0)
    c = pl.decision_card(D(1), Z, Z, Z, D(2), D(12), "INTERNAL")
    o = c.options[0]
    assert (o.absorbed_qty, o.m_consume) == (D(1), D("0.5"))
    c = pl.decision_card(D(5), Z, Z, Z, D(1), D(12), "INTERNAL")
    assert c.options[0].m_consume == D(5)
    # phần cần gánh bằng 0 và không có nhu cầu nền: chỉ số 0, rủi ro thấp, không phải "ngoại lệ"
    z = pl.decision_card(D(10), D(10), Z, Z, Z, D(12), "INTERNAL")
    o0 = z.options[0]
    assert (o0.absorbed_qty, o0.m_consume, o0.index) == (Z, Z, Z)
    assert o0.risk == "SELF_ABSORB_TO_MOQ" and not z.needs_exception
    # có phần cần gánh nhưng không có nhu cầu nền: chỉ số None, cần duyệt ngoại lệ
    n = pl.decision_card(D(10), Z, Z, Z, Z, D(12), "INTERNAL").options[0]
    assert n.index is None and n.m_consume is None and n.risk == "COPURCHASE_OR_APPROVAL_EXCEPTION"


def test_decision_card_exact_limit_boundaries() -> None:
    # shelf 15 => cửa sổ 10,0005. Chỉ số SELF = 0,6 đúng; INTERNAL_POOL (trừ 100000) thấp hơn.
    c = pl.decision_card(D(600030), Z, D(100000), Z, D(100000), D(15), "INTERNAL")
    assert c.options[0].index == D("0.6")
    assert c.recommended == "SELF_ABSORB" and not c.needs_exception  # <= 0,6, không phải < 0,6
    # chỉ số đúng 1,0 vẫn chấp nhận, không cần ngoại lệ
    one = pl.decision_card(D(1000050), Z, Z, Z, D(100000), D(15), "INTERNAL")
    assert one.options[0].index == D(1)
    assert one.recommended == "SELF_ABSORB" and not one.needs_exception
    # vượt 1 một chút: cần ngoại lệ
    over = pl.decision_card(D(1000060), Z, Z, Z, D(100000), D(15), "INTERNAL")
    assert over.needs_exception


def test_decision_card_exception_picks_lowest_index() -> None:
    c = pl.decision_card(D(100000), Z, D(60000), Z, D(10), D(12), "INTERNAL")
    assert c.needs_exception and c.recommended == "INTERNAL_POOL"
    assert c.options[1].index is not None and c.options[0].index is not None
    assert c.options[1].index < c.options[0].index


def test_unit_landed_cost_exact() -> None:
    assert pl.unit_landed_cost(D(7), D(2), D(1)) == D(9)
    assert pl.unit_landed_cost(D(101), Z, D(2)) == D(50) or pl.unit_landed_cost(
        D(101), Z, D(2)
    ) == D(51)
    with pytest.raises(ValueError):
        pl.unit_landed_cost(D(1), D(1), Z)
    with pytest.raises(ValueError):
        pl.unit_landed_cost(D(1), D(1), D(-1))
