"""Domain retail gap L: CTV/Partner, voucher/thẻ quà tặng, giai đoạn đơn, gói định kỳ."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.hrm_comp.domain import compensation as hc
from vita_erp.modules.retail.domain import order_stage as os_
from vita_erp.modules.retail.domain import partner as pt
from vita_erp.modules.retail.domain import subscription as sub
from vita_erp.modules.retail.domain import voucher as vc

money = st.integers(min_value=0, max_value=5_000_000_000).map(D)


# ------------------------------------------------------------ partner
def test_status_machine():
    assert pt.next_status(pt.PENDING, "approve") == pt.ACTIVE
    assert pt.next_status(pt.ACTIVE, "lock") == pt.LOCKED
    assert pt.next_status(pt.LOCKED, "unlock") == pt.ACTIVE
    for cur, act in [(pt.ACTIVE, "approve"), (pt.REJECTED, "approve"), (pt.PENDING, "lock")]:
        with pytest.raises(pt.PartnerError):
            pt.next_status(cur, act)


@pytest.mark.parametrize("raw", ["0912345678", "+84 912 345 678", "84912345678", "091-234-5678"])
def test_mobile_ok(raw):
    assert pt.normalize_mobile(raw) == "0912345678"


@pytest.mark.parametrize("raw", ["", "12345", "0212345678", "09123456789"])
def test_mobile_bad(raw):
    with pytest.raises(pt.PartnerError):
        pt.normalize_mobile(raw)


def test_registration_requires_terms():
    with pytest.raises(pt.PartnerError):
        pt.validate_registration("An", "0912345678", False)
    assert pt.validate_registration(" An Nguyen ", "0912345678", True) == (
        "An Nguyen",
        "0912345678",
    )


def test_referral_code_deterministic_and_attempts_differ():
    assert pt.referral_code("0912345678") == pt.referral_code("0912345678")
    assert pt.referral_code("0912345678", 1) != pt.referral_code("0912345678", 0)
    assert len(pt.referral_code("0912345678")) == 8


def test_otp_verdicts():
    h = pt.hash_otp("0912345678", "123456", "s")
    kw = dict(
        stored_hash=h,
        now_epoch=100,
        expires_epoch=200,
        attempts=0,
        used=False,
        mobile="0912345678",
        salt="s",
    )
    assert pt.otp_verdict(code="123456", **kw) == "OK"
    assert pt.otp_verdict(code="000000", **kw) == "MISMATCH"
    assert pt.otp_verdict(code="123456", **{**kw, "now_epoch": 201}) == "EXPIRED"
    assert pt.otp_verdict(code="123456", **{**kw, "attempts": 5}) == "LOCKED"
    assert pt.otp_verdict(code="123456", **{**kw, "used": True}) == "USED"


def test_pit_threshold_boundary():
    p = pt.PitParams()
    assert pt.pit_for(D(4_999_999), p, eligible=True) == 0
    assert pt.pit_for(D(5_000_000), p, eligible=True) == D(500_000)
    assert pt.pit_for(D(1_000_000), p, eligible=True, requested=True) == D(100_000)
    assert pt.pit_for(D(9_000_000), p, eligible=True, committed_form08=True) == 0
    assert pt.pit_for(D(9_000_000), p, eligible=False) == 0


@settings(max_examples=200)
@given(money, st.booleans(), st.booleans(), st.booleans())
def test_pit_matches_hrm_comp_and_is_bounded(gross, eligible, committed, requested):
    mine = pt.pit_for(
        gross, pt.PitParams(), eligible=eligible, committed_form08=committed, requested=requested
    )
    ref = hc.pit_for(
        gross, hc.PitParams(), eligible=eligible, committed_form08=committed, requested=requested
    )
    assert mine == ref
    assert 0 <= mine <= gross


def _cand(partner="P1", amounts=(D(300_000),), **kw):
    base = dict(
        partner=partner,
        partner_type=pt.CTV,
        status=pt.ACTIVE,
        frequency=pt.FREQ_WEEKLY,
        min_custom=D(0),
        has_bank=True,
        commit_year=0,
        commit_limit=D(0),
        pit_request=False,
        ytd_gross=D(0),
        entries=tuple((f"{partner}-{i}", a) for i, a in enumerate(amounts)),
    )
    base.update(kw)
    return pt.PayoutCandidate(**base)


def test_plan_skips_locked_below_min_and_negative():
    plan = pt.plan_payout(
        [
            _cand("A", status=pt.LOCKED),
            _cand("B", amounts=(D(100_000),)),
            _cand("C", amounts=(D(-5),)),
            _cand("D"),
        ],
        year=2026,
        min_payout=D(200_000),
        pit=pt.PitParams(),
    )
    assert [x.partner for x in plan.lines] == ["D"]
    assert len(plan.skipped) == 3


def test_plan_pit_and_form08_limit():
    plan = pt.plan_payout(
        [_cand("A", amounts=(D(6_000_000),))], year=2026, min_payout=D(200_000), pit=pt.PitParams()
    )
    (ln,) = plan.lines
    assert (ln.pit, ln.net) == (D(600_000), D(5_400_000))
    # cam kết mẫu 08 còn hạn mức: không khấu trừ; vượt hạn mức: khấu trừ lại
    ok = pt.plan_payout(
        [_cand("A", amounts=(D(6_000_000),), commit_year=2026, commit_limit=D(100_000_000))],
        year=2026,
        min_payout=D(200_000),
        pit=pt.PitParams(),
    )
    assert ok.lines[0].pit == 0
    over = pt.plan_payout(
        [
            _cand(
                "A",
                amounts=(D(6_000_000),),
                commit_year=2026,
                commit_limit=D(7_000_000),
                ytd_gross=D(2_000_000),
            )
        ],
        year=2026,
        min_payout=D(200_000),
        pit=pt.PitParams(),
    )
    assert over.lines[0].pit == D(600_000) and "mẫu 08" in over.lines[0].note


def test_plan_sale_type_has_no_pit_and_pays_via_payroll():
    plan = pt.plan_payout(
        [_cand("S", amounts=(D(9_000_000),), partner_type=pt.SALE)],
        year=2026,
        min_payout=D(1),
        pit=pt.PitParams(),
    )
    assert plan.lines[0].pit == 0 and plan.lines[0].pay_via == "PAYROLL"


@settings(max_examples=100)
@given(
    st.lists(
        st.lists(st.integers(-1_000_000, 20_000_000).map(D), min_size=1, max_size=5),
        min_size=1,
        max_size=6,
    )
)
def test_plan_conservation(batches):
    cands = [_cand(f"P{i}", amounts=tuple(b)) for i, b in enumerate(batches)]
    plan = pt.plan_payout(cands, year=2026, min_payout=D(200_000), pit=pt.PitParams())
    assert plan.total_gross == plan.total_pit + plan.total_net
    for ln in plan.lines:
        assert ln.gross == ln.pit + ln.net and ln.net > 0


def test_evaluate_hold_rules():
    kw = dict(
        violation=False,
        shares=10,
        enforce_shares=True,
        min_shares=4,
        orders=10,
        returns=0,
        min_orders=5,
        max_return_pct=D(10),
    )
    assert pt.evaluate_hold(D(1000), **kw) == (D(1000), D(0), [])
    assert pt.evaluate_hold(D(1000), **{**kw, "violation": True})[:2] == (D(0), D(1000))
    r, f, why = pt.evaluate_hold(D(1000), **{**kw, "shares": 1, "returns": 2})
    assert (r, f, len(why)) == (D(0), D(1000), 2)
    assert pt.evaluate_hold(D(1000), **{**kw, "returns": 1})[:2] == (
        D(500),
        D(500),
    )  # 10% đúng ngưỡng


@settings(max_examples=150)
@given(money, st.booleans(), st.integers(0, 10), st.integers(0, 50), st.integers(0, 50))
def test_hold_conservation(hold, violation, shares, orders, returns):
    returns = min(returns, orders)
    rel, forf, _ = pt.evaluate_hold(
        hold,
        violation=violation,
        shares=shares,
        enforce_shares=True,
        min_shares=4,
        orders=orders,
        returns=returns,
        min_orders=5,
        max_return_pct=D(10),
    )
    assert rel + forf == hold and rel >= 0 and forf >= 0


# ------------------------------------------------------------ voucher
TODAY = date(2026, 12, 10)


def _v(**kw):
    base = dict(kind=vc.VOUCHER, mode=vc.PERCENT, value=D(10))
    base.update(kw)
    return vc.Voucher(**base)


def test_percent_with_cap_and_single_use():
    r = vc.evaluate(_v(max_discount=D(50_000)), D(1_000_000), "C1", TODAY)
    assert (r.discount, r.new_status) == (D(50_000), vc.USED)
    assert vc.evaluate(_v(usage_limit=0), D(1_000_001), "C1", TODAY).discount == D(100_000)


@pytest.mark.parametrize(
    "kw",
    [
        {"status": vc.VOID},
        {"valid_to": date(2026, 12, 9)},
        {"valid_from": date(2026, 12, 11)},
        {"customer": "OTHER"},
        {"min_order": D(2_000_000)},
        {"used_count": 1},
    ],
)
def test_voucher_rejections(kw):
    with pytest.raises(vc.VoucherError):
        vc.evaluate(_v(**kw), D(1_000_000), "C1", TODAY)


def test_gift_card_partial_then_exhausted():
    g = vc.Voucher(vc.GIFT_CARD, vc.FIXED, D(0), balance=D(500_000))
    r = vc.evaluate(g, D(200_000), "C", TODAY)
    assert (r.discount, r.new_balance, r.new_status) == (D(200_000), D(300_000), vc.ACTIVE)
    r2 = vc.evaluate(g, D(900_000), "C", TODAY)
    assert (r2.discount, r2.new_balance, r2.new_status) == (D(500_000), D(0), vc.USED)
    back = vc.restore(
        vc.Voucher(vc.GIFT_CARD, vc.FIXED, D(0), balance=D(0), status=vc.USED), D(500_000)
    )
    assert (back.new_balance, back.new_status) == (D(500_000), vc.ACTIVE)


def test_definition_validation():
    for bad in [
        _v(value=D(0)),
        _v(value=D(101)),
        _v(kind="X"),
        _v(min_order=D(-1)),
        vc.Voucher(vc.GIFT_CARD, vc.FIXED, D(0), balance=D(0)),
    ]:
        with pytest.raises(vc.VoucherError):
            vc.validate_definition(bad)
    vc.validate_definition(_v())


def test_generate_codes_unique_and_bounded():
    seq = iter(["ABCDEFGH", "ABCDEFGH", "JKLMNPQR", "23456789"])
    codes = vc.generate_codes("tết 26", 2, {"TT26-JKLM-NPQR"}, lambda: next(seq))
    assert codes == ["TT26-ABCD-EFGH", "TT26-2345-6789"]
    assert "TT26-JKLM-NPQR" not in codes
    with pytest.raises(vc.VoucherError):
        vc.generate_codes("X", 0, set(), lambda: "ABCDEFGH")
    with pytest.raises(vc.VoucherError):
        vc.generate_codes("X", 2, set(), lambda: "ABCDEFGH")  # hết mã duy nhất


@settings(max_examples=200)
@given(money, st.lists(st.integers(1, 10_000_000).map(D), min_size=1, max_size=8))
def test_allocate_discount_conserved(disc, lines):
    out = vc.allocate_discount(min(disc, sum(lines, D(0))), lines)
    assert sum(out, D(0)) == min(disc, sum(lines, D(0)))
    assert all(x >= 0 for x in out)


@settings(max_examples=200)
@given(
    st.integers(1, 100).map(D),
    st.integers(0, 3_000_000).map(D),
    st.integers(1, 20_000_000).map(D),
    st.sampled_from(["PERCENT", "FIXED"]),
)
def test_discount_never_exceeds_order(value, cap, total, mode):
    v = _v(
        mode=mode,
        value=value if mode == "PERCENT" else value * 10_000,
        max_discount=cap,
        usage_limit=0,
    )
    r = vc.evaluate(v, total, "C", TODAY)
    assert 0 <= r.discount <= total


def test_birthday_due():
    assert vc.birthday_due(date(1990, 12, 15), TODAY, 2025)
    assert not vc.birthday_due(date(1990, 12, 25), TODAY, 2025)  # còn 15 ngày
    assert not vc.birthday_due(date(1990, 12, 15), TODAY, 2026)  # đã phát năm nay
    assert not vc.birthday_due(date(1990, 12, 1), TODAY, 2025)  # đã qua
    assert vc.birthday_due(date(2000, 2, 29), date(2027, 2, 25), 2026)  # 29/02 -> 28/02


# ------------------------------------------------------------ order stage
def test_stage_machine():
    s = os_.NEW
    for to in (os_.CONFIRMED, os_.PACKING, os_.SHIPPING, os_.DELIVERED, os_.RETURNED):
        s = os_.transition(s, to)
    for cur, to in [
        (os_.NEW, os_.SHIPPING),
        (os_.CANCELLED, os_.NEW),
        (os_.DELIVERED, os_.CANCELLED),
        (os_.RETURNED, os_.NEW),
    ]:
        with pytest.raises(os_.OrderStageError):
            os_.transition(cur, to)


def test_cancel_reason_rules():
    assert os_.validate_cancel_reason("OUT_OF_STOCK", " ")[0] == "OUT_OF_STOCK"
    with pytest.raises(os_.OrderStageError):
        os_.validate_cancel_reason("OTHER", "x")
    with pytest.raises(os_.OrderStageError):
        os_.validate_cancel_reason("bogus", "")


def test_edit_mode():
    assert [
        os_.edit_mode(s) for s in (os_.NEW, os_.CONFIRMED, os_.PACKING, os_.SHIPPING, os_.CANCELLED)
    ] == ["DIRECT", "APPROVAL", "APPROVAL", "LOCKED", "LOCKED"]


def test_auto_cancel_due():
    kw = dict(
        stage=os_.NEW,
        payment_mode=os_.PREPAID,
        paid=D(0),
        created=datetime(2026, 12, 9, 8),
        timeout_hours=24,
    )
    assert os_.auto_cancel_due(now=datetime(2026, 12, 10, 8), **kw)
    assert not os_.auto_cancel_due(now=datetime(2026, 12, 10, 7, 59), **kw)
    assert not os_.auto_cancel_due(now=datetime(2026, 12, 12), **{**kw, "paid": D(1)})
    assert not os_.auto_cancel_due(now=datetime(2026, 12, 12), **{**kw, "payment_mode": os_.COD})
    assert not os_.auto_cancel_due(now=datetime(2026, 12, 12), **{**kw, "stage": os_.CONFIRMED})


@settings(max_examples=150)
@given(
    st.integers(1, 10**9).map(D), st.sampled_from(os_.PAYMENT_MODES), st.integers(0, 10**9).map(D)
)
def test_settle_delivery_conservation(total, mode, collected):
    collected = min(collected, total)
    paid, debt = os_.settle_delivery(total, mode, collected)
    assert paid + debt == total and debt >= 0
    if mode == os_.DEBT:
        assert debt == total


def test_debt_payment():
    assert os_.apply_debt_payment(D(100), D(40)) == D(60)
    for bad in (D(0), D(101)):
        with pytest.raises(os_.OrderStageError):
            os_.apply_debt_payment(D(100), bad)
    with pytest.raises(os_.OrderStageError):
        os_.settle_delivery(D(100), os_.COD, D(101))


# ------------------------------------------------------------ subscription
def test_next_after_variants():
    d = date(2026, 1, 31)
    assert sub.next_after(d, sub.WEEKLY) == date(2026, 2, 7)
    assert sub.next_after(d, sub.BIWEEKLY) == date(2026, 2, 14)
    assert sub.next_after(d, sub.EVERY_N, 10) == date(2026, 2, 10)
    assert sub.next_after(d, sub.MONTHLY) == date(2026, 2, 28)
    assert sub.next_after(date(2026, 2, 28), sub.MONTHLY, anchor_day=31) == date(2026, 3, 31)
    assert sub.next_after(date(2026, 12, 15), sub.MONTHLY) == date(2027, 1, 15)


@settings(max_examples=200)
@given(
    st.dates(min_value=date(2020, 1, 1), max_value=date(2040, 12, 31)),
    st.sampled_from(sub.FREQUENCIES),
    st.integers(1, 365),
)
def test_next_after_strictly_later(d, f, n):
    assert sub.next_after(d, f, n) > d


def test_validate_and_due():
    sub.validate(sub.WEEKLY, 1, TODAY, None)
    with pytest.raises(sub.SubscriptionError):
        sub.validate(sub.EVERY_N, 0, TODAY, None)
    with pytest.raises(sub.SubscriptionError):
        sub.validate(sub.WEEKLY, 1, TODAY, date(2026, 1, 1))
    assert sub.is_due(sub.ACTIVE, TODAY, None, TODAY)
    assert not sub.is_due(sub.PAUSED, TODAY, None, TODAY)
    assert not sub.is_due(sub.ACTIVE, date(2026, 12, 11), None, TODAY)
    assert not sub.is_due(sub.ACTIVE, TODAY, date(2026, 12, 9), TODAY)


# ------------------------------------------------------------ catalog (trình soạn KM, giá niêm yết)
from vita_erp.modules.retail.domain import catalog as cg  # noqa: E402


def test_promotion_phase():
    t = date(2026, 12, 10)
    assert cg.phase(False, None, None, t) == cg.OFF
    assert cg.phase(True, date(2026, 12, 11), None, t) == cg.UPCOMING
    assert cg.phase(True, None, date(2026, 12, 9), t) == cg.EXPIRED
    assert cg.phase(True, date(2026, 12, 10), date(2026, 12, 10), t) == cg.RUNNING


def test_validate_promotion_ok_and_normalised():
    out = cg.validate_promotion(
        {
            "title": " Tết ",
            "percent": "7.5",
            "tiers": [{"name": "Bạc", "min_bags": 50}, {"name": "Vàng", "min_bags": "120"}],
        }
    )
    assert (
        out["title"] == "Tết" and out["percent"] == "7.5" and out["stacking_mode"] == "COMPOUNDING"
    )
    assert '"min_bags": "50"' in out["accumulation_tiers_json"]


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "x", "percent": 5},
        {"title": "Ok", "percent": 101},
        {"title": "Ok", "percent": -1},
        {"title": "Ok", "percent": "abc"},
        {"title": "Ok", "percent": 5, "stacking_mode": "NOPE"},
        {"title": "Ok", "percent": 5, "max_discount_cap": 150},
        {"title": "Ok", "percent": 5, "valid_from": "2026-12-10", "valid_to": "2026-12-01"},
        {
            "title": "Ok",
            "percent": 5,
            "tiers": [{"name": "A", "min_bags": 5}, {"name": "B", "min_bags": 5}],
        },
        {"title": "Ok", "percent": 5, "tiers": [{"name": "", "min_bags": 5}]},
        {"title": "Ok", "percent": 5, "tiers": [{"name": "A", "min_bags": i} for i in range(13)]},
    ],
)
def test_validate_promotion_rejects(bad):
    with pytest.raises(cg.CatalogError):
        cg.validate_promotion(bad)


def test_tiers_roundtrip_with_items():
    items, tiers = cg.validate_tiers(
        {"items": ["A", "B"], "tiers": [{"name": "Bạc", "min_bags": 10}]}
    )
    assert items == ["A", "B"]
    assert cg.validate_tiers(cg.tiers_json(items, tiers)) == (items, tiers)
    assert cg.tiers_json(None, []) == ""


@settings(max_examples=100)
@given(st.lists(st.integers(0, 10_000), min_size=0, max_size=12, unique=True))
def test_tiers_strictly_increasing_accepted(mins):
    mins.sort()
    items, tiers = cg.validate_tiers([{"name": f"T{m}", "min_bags": m} for m in mins])
    assert [int(t["min_bags"]) for t in tiers] == mins and items is None


def test_validate_price():
    assert cg.validate_price("390000") == D(390000)
    for bad in ("0", "-5", "12.5", "x"):
        with pytest.raises(cg.CatalogError):
            cg.validate_price(bad)
