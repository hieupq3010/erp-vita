"""Test biên sắc để giết mutant sống: money, fefo, hạn mức thầu, SLA lead time, FEFO hạn dùng, yêu cầu mua hàng."""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.tender_moq.domain import contract_quota as cq
from vita_erp.modules.tender_moq.domain import lead_time_sla as lt
from vita_erp.modules.tender_moq.domain import shelf_life_fefo as sl
from vita_erp.vita_core import fefo
from vita_erp.vita_core.money import largest_remainder, quantize

# ---------------------------------------------------------------- money


def test_quantize_half_up_and_places() -> None:
    assert quantize(D("2.345")) == D("2.35")
    assert quantize(D("2.344")) == D("2.34")
    assert quantize(D("-2.345")) == D("-2.35")
    assert quantize(D("2.5"), 0) == D("3")
    assert quantize(D("1.2345"), 3) == D("1.235")
    assert str(quantize(D("7"), 2)) == "7.00"
    assert str(quantize(D("7"), 0)) == "7"


@pytest.mark.parametrize("bad", [1.5, 1, "1.5", None])
def test_quantize_rejects_non_decimal(bad: object) -> None:
    with pytest.raises(TypeError, match="never float"):
        quantize(bad)  # type: ignore[arg-type]


def test_largest_remainder_zero_total_is_positive_zero() -> None:
    out = largest_remainder(D("0"), [D(1), D(1)])
    assert [str(x) for x in out] == ["0.00", "0.00"]


def test_largest_remainder_exact_division_and_tie_order() -> None:
    assert largest_remainder(D("10.00"), [D(1), D(1)]) == [D("5.00"), D("5.00")]
    # 0.01 chia 3 phần bằng nhau: phần dư hoà, dòng chỉ số nhỏ nhận trước
    assert largest_remainder(D("0.01"), [D(1), D(1), D(1)]) == [D("0.01"), D("0.00"), D("0.00")]
    assert largest_remainder(D("0.02"), [D(1), D(1), D(1)]) == [D("0.01"), D("0.01"), D("0.00")]


def test_largest_remainder_negative_total_keeps_sign() -> None:
    out = largest_remainder(D("-0.01"), [D(1), D(1)])
    assert out == [D("-0.01"), D("0.00")]
    assert sum(out) == D("-0.01")


def test_largest_remainder_zero_weight_gets_nothing() -> None:
    assert largest_remainder(D("9.99"), [D(0), D(3)]) == [D("0.00"), D("9.99")]


def test_largest_remainder_errors() -> None:
    with pytest.raises(ValueError, match="empty"):
        largest_remainder(D(1), [])
    with pytest.raises(ValueError, match="non-negative"):
        largest_remainder(D(1), [D(1), D(-1)])
    with pytest.raises(ValueError, match="positive"):
        largest_remainder(D(1), [D(0), D(0)])
    with pytest.raises(ValueError, match="finite"):
        largest_remainder(D("Infinity"), [D(1)])
    with pytest.raises(ValueError, match="more decimals"):
        largest_remainder(D("0.001"), [D(1)])
    # hợp lệ khi places lớn hơn
    assert largest_remainder(D("0.001"), [D(1)], places=3) == [D("0.001")]


def test_largest_remainder_large_total_keeps_every_digit() -> None:
    # 26 chữ số nguyên + 2 lẻ = 28 chữ số có nghĩa: vẫn chính xác tuyệt đối
    total = D("1" * 26 + ".01")
    out = largest_remainder(total, [D(1), D(1)])
    assert sum(int(x.scaleb(2)) for x in out) == int("1" * 26 + "01")
    assert all(x.as_tuple().exponent == -2 for x in out)
    assert largest_remainder(D("9" * 28), [D(1)], places=0) == [D("9" * 28)]


@given(
    units=st.integers(min_value=-(10**9), max_value=10**9),
    ws=st.lists(st.integers(min_value=0, max_value=1000), min_size=1, max_size=8),
)
def test_largest_remainder_conservation_and_proportion(units: int, ws: list[int]) -> None:
    if sum(ws) == 0:
        return
    total = D(units).scaleb(-2)
    out = largest_remainder(total, [D(w) for w in ws])
    assert sum(out) == total
    assert all(x.as_tuple().exponent == -2 for x in out)
    wsum = sum(ws)
    for x, w in zip(out, ws, strict=True):
        exact = abs(units) * w / wsum
        assert abs(abs(int(x.scaleb(2))) - exact) < 1


# ---------------------------------------------------------------- fefo chung

D1, D2, D3 = date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)


def test_fefo_exact_fit_does_not_touch_next_lot() -> None:
    lots = [fefo.Lot("A", D1, D(5)), fefo.Lot("B", D2, D(5))]
    res = fefo.reserve_fefo(lots, D(5))
    assert res.allocations == (("A", D(5)),)
    assert res.shortage == D(0)


def test_fefo_zero_request_allocates_nothing() -> None:
    res = fefo.reserve_fefo([fefo.Lot("A", D1, D(5))], D(0))
    assert res.allocations == ()
    assert res.shortage == D(0)


def test_fefo_skips_zero_and_ineligible_lots() -> None:
    lots = [
        fefo.Lot("Z", D1, D(0)),
        fefo.Lot("X", D1 + timedelta(days=1), D(9), eligible=False),
        fefo.Lot("B", D2, D(4)),
    ]
    res = fefo.reserve_fefo(lots, D(10))
    assert res.allocations == (("B", D(4)),)
    assert res.shortage == D(6)


def test_fefo_orders_by_expiry_then_lot_id_and_partial_take() -> None:
    lots = [
        fefo.Lot("B", D1, D(3)),
        fefo.Lot("A", D1, D(3)),
        fefo.Lot("C", D3, D(9)),
        fefo.Lot("D", D2, D(9)),
    ]
    res = fefo.reserve_fefo(lots, D(7))
    assert res.allocations == (("A", D(3)), ("B", D(3)), ("D", D(1)))
    assert res.shortage == D(0)


def test_fefo_input_errors() -> None:
    with pytest.raises(ValueError, match="requested"):
        fefo.reserve_fefo([], D("-0.0001"))
    with pytest.raises(ValueError, match="duplicate"):
        fefo.reserve_fefo([fefo.Lot("A", D1, D(1)), fefo.Lot("A", D2, D(1))], D(1))
    assert fefo.reserve_fefo([], D(2)).shortage == D(2)


@given(
    avail=st.lists(st.integers(min_value=0, max_value=20), max_size=6),
    req=st.integers(min_value=0, max_value=100),
)
def test_fefo_conservation_property(avail: list[int], req: int) -> None:
    lots = [fefo.Lot(f"L{i}", D1 + timedelta(days=i), D(a)) for i, a in enumerate(avail)]
    res = fefo.reserve_fefo(lots, D(req))
    taken = sum((q for _, q in res.allocations), D(0))
    assert taken + res.shortage == D(req)
    assert taken == min(D(req), D(sum(avail)))
    assert all(q > 0 for _, q in res.allocations)


# ---------------------------------------------------------------- contract_quota


def test_quota_error_metadata_and_message() -> None:
    assert cq.TenderQuotaExceededError.code == "ERR_TENDER_QUOTA_EXCEEDED"
    assert cq.TenderQuotaExceededError.http_status == 409
    with pytest.raises(cq.TenderQuotaExceededError, match=r"call-off 11 exceeds max allowed 10"):
        cq.check_call_off(D(10), D(0), D(0), D(0), D(11))


def test_quota_result_is_frozen() -> None:
    res = cq.check_call_off(D(10), D(0), D(0), D(0), D(1))
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.total_after = D(0)  # type: ignore[misc]


def test_quota_boundaries_and_tolerance_flag() -> None:
    # đúng bằng hạn mức hiệu lực: không dùng biên độ
    r = cq.check_call_off(D(100), D(0), D(10), D(60), D(40))
    assert (r.effective_won_qty, r.max_allowed_qty, r.total_after, r.uses_tolerance) == (
        D(100),
        D(110),
        D(100),
        False,
    )
    # vượt 1 đơn vị: dùng biên độ
    r = cq.check_call_off(D(100), D(0), D(10), D(60), D(41))
    assert r.uses_tolerance is True
    assert r.total_after == D(101)
    # đúng bằng trần biên độ vẫn hợp lệ
    assert cq.check_call_off(D(100), D(0), D(10), D(60), D(50)).total_after == D(110)
    with pytest.raises(cq.TenderQuotaExceededError):
        cq.check_call_off(D(100), D(0), D(10), D(60), D("50.01"))


def test_quota_amended_delta_changes_effective() -> None:
    r = cq.check_call_off(D(100), D(-20), D(0), D(0), D(80))
    assert r.effective_won_qty == D(80)
    assert r.max_allowed_qty == D(80)
    r = cq.check_call_off(D(100), D(20), D(50), D(0), D(1))
    assert r.max_allowed_qty == D(180)


@pytest.mark.parametrize(
    ("called", "new", "tol"),
    [(D(0), D(0), D(0)), (D(0), D(-1), D(0)), (D(-1), D(1), D(0)), (D(0), D(1), D(-1))],
)
def test_quota_invalid_inputs(called: D, new: D, tol: D) -> None:
    with pytest.raises(ValueError, match="invalid quota inputs"):
        cq.check_call_off(D(10), D(0), tol, called, new)


def test_quota_zero_called_and_zero_tolerance_are_valid() -> None:
    assert cq.check_call_off(D(10), D(0), D(0), D(0), D(1)).total_after == D(1)


@pytest.mark.parametrize(
    ("called", "qty", "expected"),
    [
        (D(5), D(5), D(0)),
        (D(3), D(10), D(0)),
        (D(10), D(3), D(7)),
        (D(10), D(0), D(10)),
        (D(0), D(0), D(0)),
    ],
)
def test_release_quota(called: D, qty: D, expected: D) -> None:
    assert cq.release_quota(called, qty) == expected


def test_release_quota_negative_rejected() -> None:
    with pytest.raises(ValueError, match="qty must be >= 0"):
        cq.release_quota(D(5), D("-0.01"))


# ---------------------------------------------------------------- lead_time_sla

LT = lt.LeadTimes(production=10, transit_sea=30, transit_air=5, customs_qc=4, internal_buffer=1)
TODAY = date(2027, 1, 1)


def test_leadtimes_sums_and_frozen() -> None:
    assert LT.sea == 45
    assert LT.air == 20
    with pytest.raises(dataclasses.FrozenInstanceError):
        LT.production = 1  # type: ignore[misc]
    assert lt.GREEN_MIN_SLACK == 7


def _res(slack_sea_days: int) -> lt.SlaResult:
    return lt.evaluate_sla(TODAY + timedelta(days=45 + slack_sea_days), TODAY, LT)


def test_sla_green_exact_boundary_and_full_payload() -> None:
    r = _res(7)
    assert r == lt.SlaResult(
        "GREEN", 7, 32, TODAY + timedelta(days=7), TODAY + timedelta(days=32), "SEA", False, False
    )
    assert _res(100).level == "GREEN"


def test_sla_yellow_range_and_payload() -> None:
    r = _res(6)
    assert r == lt.SlaResult(
        "YELLOW", 6, 31, TODAY + timedelta(days=6), TODAY + timedelta(days=31), "SEA", False, False
    )
    r0 = _res(0)
    assert (
        r0.level,
        r0.recommended_mode,
        r0.needs_exception_approval,
        r0.suggest_extension_request,
    ) == (
        "YELLOW",
        "SEA",
        False,
        False,
    )


def test_sla_red_air_when_sea_late_but_air_ok() -> None:
    r = _res(-1)
    assert r == lt.SlaResult(
        "RED", -1, 24, TODAY - timedelta(days=1), TODAY + timedelta(days=24), "AIR", True, False
    )
    # biên air đúng 0
    r = _res(-25)
    assert (
        r.slack_air,
        r.level,
        r.recommended_mode,
        r.needs_exception_approval,
        r.suggest_extension_request,
    ) == (
        0,
        "RED",
        "AIR",
        True,
        False,
    )


def test_sla_red_local_when_both_late() -> None:
    r = _res(-26)
    assert r == lt.SlaResult(
        "RED", -26, -1, TODAY - timedelta(days=26), TODAY - timedelta(days=1), "LOCAL", False, True
    )


@given(delta=st.integers(min_value=-200, max_value=200))
def test_sla_level_oracle(delta: int) -> None:
    r = _res(delta)
    assert r.slack_sea == delta
    assert r.slack_air == delta + 25
    if delta >= 7:
        assert (r.level, r.recommended_mode) == ("GREEN", "SEA")
    elif delta >= 0:
        assert (r.level, r.recommended_mode) == ("YELLOW", "SEA")
    elif delta + 25 >= 0:
        assert (r.level, r.recommended_mode) == ("RED", "AIR")
    else:
        assert (r.level, r.recommended_mode) == ("RED", "LOCAL")
    assert r.needs_exception_approval == (r.recommended_mode == "AIR")
    assert r.suggest_extension_request == (r.recommended_mode == "LOCAL")


# ---------------------------------------------------------------- shelf_life_fefo

DELIVERY = date(2027, 6, 1)


def _batch(
    expiry: date = DELIVERY + timedelta(days=400),
    mfg: date = DELIVERY - timedelta(days=100),
    co: str = "VERIFIED",
    cqs: str = "VERIFIED",
    reg: str = "REG1",
    bid: str = "B1",
    avail: D = D(10),
) -> sl.Batch:
    return sl.Batch(bid, expiry, mfg, avail, co, cqs, reg)


def test_shelf_dataclasses_frozen() -> None:
    for obj, attr in [
        (_batch(), "available"),
        (sl.Requirement(DELIVERY), "min_months"),
        (sl.Allocation((), D(0), {}), "shortage"),
    ]:
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, attr, 1)
    assert sl.DAYS_PER_MONTH == D("30.4375")
    assert sl.VERIFIED == "VERIFIED"
    b = sl.Batch("X", DELIVERY, DELIVERY, D(1))
    assert (b.co_status, b.cq_status, b.registration_number) == ("MISSING", "MISSING", "")
    r = sl.Requirement(DELIVERY)
    assert (r.min_months, r.min_ratio, r.require_full_compliance) == (D(0), D(0), True)


@pytest.mark.parametrize(
    ("co", "cqs", "reg", "ok"),
    [
        ("VERIFIED", "VERIFIED", "R", True),
        ("MISSING", "VERIFIED", "R", False),
        ("VERIFIED", "MISSING", "R", False),
        ("VERIFIED", "VERIFIED", "", False),
        ("VERIFIED", "VERIFIED", "   ", False),
        ("MISSING", "MISSING", "R", False),
        ("MISSING", "VERIFIED", "", False),
        ("VERIFIED", "MISSING", "", False),
    ],
)
def test_compliance_ready_truth_table(co: str, cqs: str, reg: str, ok: bool) -> None:
    assert sl.compliance_ready(co, cqs, reg) is ok


def test_evaluate_expiry_exactly_on_delivery_is_expired() -> None:
    req = sl.Requirement(DELIVERY)
    assert sl.evaluate_batch(_batch(expiry=DELIVERY), req) == ("EXPIRED_AT_DELIVERY",)
    assert sl.evaluate_batch(_batch(expiry=DELIVERY + timedelta(days=1)), req) == ()
    assert sl.evaluate_batch(_batch(expiry=DELIVERY - timedelta(days=1)), req) == (
        "EXPIRED_AT_DELIVERY",
    )


def test_expired_batch_adds_no_month_or_ratio_reason_when_unset() -> None:
    req = sl.Requirement(DELIVERY, min_months=D(0), min_ratio=D(0), require_full_compliance=False)
    assert sl.evaluate_batch(_batch(expiry=DELIVERY - timedelta(days=50)), req) == (
        "EXPIRED_AT_DELIVERY",
    )


def test_min_months_exact_boundary() -> None:
    # 16 tháng * 30.4375 = 487 ngày đúng
    req = sl.Requirement(DELIVERY, min_months=D(16))
    assert sl.evaluate_batch(_batch(expiry=DELIVERY + timedelta(days=487)), req) == ()
    assert sl.evaluate_batch(_batch(expiry=DELIVERY + timedelta(days=486)), req) == (
        "EXPIRY_BELOW_MONTHS",
    )


def test_min_months_and_expired_both_reported() -> None:
    req = sl.Requirement(DELIVERY, min_months=D(1))
    got = sl.evaluate_batch(_batch(expiry=DELIVERY), req)
    assert got == ("EXPIRED_AT_DELIVERY", "EXPIRY_BELOW_MONTHS")


def test_min_ratio_exact_boundary_and_zero_total() -> None:
    req = sl.Requirement(DELIVERY, min_ratio=D("0.5"))
    mfg = DELIVERY - timedelta(days=50)
    # tổng đời sống 100 ngày, còn đúng 50 ngày = 0.5
    assert sl.evaluate_batch(_batch(expiry=DELIVERY + timedelta(days=50), mfg=mfg), req) == ()
    assert sl.evaluate_batch(_batch(expiry=DELIVERY + timedelta(days=49), mfg=mfg), req) == (
        "EXPIRY_BELOW_RATIO",
    )
    # expiry == manufacturing: tổng 0 -> tỷ lệ 0, không chia cho 0
    same = DELIVERY + timedelta(days=10)
    assert sl.evaluate_batch(_batch(expiry=same, mfg=same), req) == ("EXPIRY_BELOW_RATIO",)
    # expiry trước manufacturing (dữ liệu sai): tổng âm -> tỷ lệ 0
    assert sl.evaluate_batch(_batch(expiry=same, mfg=same + timedelta(days=5)), req) == (
        "EXPIRY_BELOW_RATIO",
    )
    # ratio = 1 đạt mọi ngưỡng <= 1
    assert (
        sl.evaluate_batch(
            _batch(expiry=DELIVERY + timedelta(days=10), mfg=DELIVERY),
            sl.Requirement(DELIVERY, min_ratio=D(1)),
        )
        == ()
    )


def test_zero_total_ratio_is_zero_not_one() -> None:
    same = DELIVERY + timedelta(days=10)
    req = sl.Requirement(DELIVERY, min_ratio=D("0.1"))
    assert "EXPIRY_BELOW_RATIO" in sl.evaluate_batch(_batch(expiry=same, mfg=same), req)


def test_compliance_reasons_individually_and_skipped_when_not_required() -> None:
    req = sl.Requirement(DELIVERY)
    assert sl.evaluate_batch(_batch(co="X"), req) == ("MISSING_CO",)
    assert sl.evaluate_batch(_batch(cqs="X"), req) == ("MISSING_CQ",)
    assert sl.evaluate_batch(_batch(reg="  "), req) == ("MISSING_REG_NO",)
    assert sl.evaluate_batch(_batch(co="X", cqs="X", reg=""), req) == (
        "MISSING_CO",
        "MISSING_CQ",
        "MISSING_REG_NO",
    )
    relaxed = sl.Requirement(DELIVERY, require_full_compliance=False)
    assert sl.evaluate_batch(_batch(co="X", cqs="X", reg=""), relaxed) == ()


def test_allocate_rejections_and_fefo_order() -> None:
    req = sl.Requirement(DELIVERY, min_months=D(1))
    batches = [
        _batch(bid="LATE", expiry=DELIVERY + timedelta(days=300), avail=D(5)),
        _batch(bid="SOON", expiry=DELIVERY + timedelta(days=100), avail=D(5)),
        _batch(bid="SHORT", expiry=DELIVERY + timedelta(days=10), avail=D(5)),
        _batch(bid="NOCO", expiry=DELIVERY + timedelta(days=50), avail=D(5), co="MISSING"),
    ]
    out = sl.allocate(batches, req, D(7))
    assert out.allocations == (("SOON", D(5)), ("LATE", D(2)))
    assert out.shortage == D(0)
    assert out.rejected == {"SHORT": ("EXPIRY_BELOW_MONTHS",), "NOCO": ("MISSING_CO",)}
    short = sl.allocate(batches, req, D(20))
    assert short.shortage == D(10)
    assert sl.allocate([], req, D(0)) == sl.Allocation((), D(0), {})


def test_fefo_dataclasses_frozen() -> None:
    lot = fefo.Lot("A", D1, D(1))
    assert lot.eligible is True
    with pytest.raises(dataclasses.FrozenInstanceError):
        lot.available = D(2)  # type: ignore[misc]
    res = fefo.reserve_fefo([lot], D(1))
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.shortage = D(5)  # type: ignore[misc]


def test_sla_result_frozen() -> None:
    res = _res(10)
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.level = "RED"  # type: ignore[misc]


def test_ratio_with_one_day_lifetime_uses_real_ratio() -> None:
    # tổng đời sống đúng 1 ngày: phải chia thật (ratio 1), không rơi vào nhánh tổng <= 0
    exp = DELIVERY + timedelta(days=1)
    req = sl.Requirement(DELIVERY, min_ratio=D("0.5"))
    assert sl.evaluate_batch(_batch(expiry=exp, mfg=DELIVERY), req) == ()
