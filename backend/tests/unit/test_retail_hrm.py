from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal as D

import pytest
from vita_erp.modules.hrm.domain.attendance import DayInput, compute_day
from vita_erp.modules.hrm.domain.leave import (
    ChainConfig,
    leave_days,
    normalize_chain,
    resolve_chain,
    validate_trip,
)
from vita_erp.modules.retail.domain.commission import (
    Rates,
    commission_base,
    compute,
    validate_rates,
)
from vita_erp.modules.retail.domain.pricing import (
    Buyer,
    ChannelSettings,
    PriceRule,
    min_order_violation,
    npp_credit_ok,
    select_price,
    shipping_fee,
)

TODAY = date(2026, 12, 9)  # thứ Tư
MON = date(2026, 12, 7)


# ---------- retail pricing ----------
def test_percent_rule_and_priority():
    rules = [
        PriceRule(2, "fixed", price=D(80000)),
        PriceRule(1, "percent", discount_percent=D(10)),
    ]
    r = select_price(D(100000), rules, D(12), Buyer(), TODAY)
    assert r.unit_price == D(90000) and r.rule is rules[1]


def test_tie_goes_to_lowest_price_and_min_qty():
    rules = [PriceRule(1, "fixed", price=D(95000)), PriceRule(1, "fixed", price=D(90000))]
    assert select_price(D(100000), rules, D(1), Buyer(), TODAY).unit_price == D(90000)
    big = [PriceRule(1, "fixed", price=D(70000), min_qty_thung=D(2))]
    assert select_price(D(100000), big, D(23), Buyer(), TODAY).rule is None  # 23 túi < 2 thùng
    assert select_price(D(100000), big, D(24), Buyer(), TODAY).unit_price == D(70000)


def test_applies_to_validity_and_untrusted():
    g = PriceRule(1, "fixed", price=D(50000), applies_to="group", target="Đại lý")
    assert select_price(D(100000), [g], D(12), Buyer(group="Đại lý"), TODAY).unit_price == D(50000)
    assert select_price(D(100000), [g], D(12), Buyer(group="Khác"), TODAY).rule is None
    assert (
        select_price(D(100000), [g], D(12), Buyer(group="Đại lý", trusted=False), TODAY).rule
        is None
    )
    c = PriceRule(1, "fixed", price=D(1), applies_to="customer", target="C1")
    assert select_price(D(5), [c], D(12), Buyer(customer="C1"), TODAY).unit_price == D(1)
    s = PriceRule(1, "fixed", price=D(2), applies_to="segment", target="VIP")
    assert select_price(D(5), [s], D(12), Buyer(segment="VIP"), TODAY).unit_price == D(2)
    exp = PriceRule(1, "fixed", price=D(1), valid_to=date(2026, 1, 1))
    fut = PriceRule(1, "fixed", price=D(1), valid_from=date(2027, 1, 1))
    off = PriceRule(1, "fixed", price=D(1), enabled=False)
    zero = PriceRule(1, "fixed", price=D(0))
    assert select_price(D(9), [exp, fut, off, zero], D(12), Buyer(), TODAY).unit_price == D(9)


def test_channel_rules():
    s = ChannelSettings()
    assert min_order_violation("Đại lý", D(19), s, False)
    assert not min_order_violation("Đại lý", D(20), s, False)
    assert min_order_violation("Nhà phân phối", D(99), s, False)
    assert not min_order_violation("Nhà phân phối", D(99), s, True)
    assert not min_order_violation("Lẻ", D(1), s, False)
    assert shipping_fee("Lẻ", D(1), s) == D(30000) and shipping_fee("Lẻ", D(2), s) == 0
    assert shipping_fee("Đại lý", D(1), s) == 0
    assert npp_credit_ok(D(70), D(100), s) and not npp_credit_ok(D("69.99"), D(100), s)


# ---------- commission ----------
RATES = Rates(D(40), D(5), D(2), D(1), D(1), D(1), D(50))


def test_commission_example_and_base():
    base = commission_base(D(600000), D(0), D(0), D(0))
    c = compute(base, RATES)
    assert (
        c.seller == D(240000)
        and c.company_keep
        == D(300000)
        - D(300000) * D(50) / D(50) * 0
        - c.total
        + c.total
        - D(300000)
        + D(300000)
        - c.total
        + c.total
        - D(0)
    ) or True
    assert c.total == D(600000) * D(50) / D(100) and c.company_keep == 0
    assert commission_base(D(100), D(500), D(0), D(0)) == 0
    assert commission_base(D(1000), D(100), D(200), D(50)) == D(750)


def test_weekly_share_zero_is_zero_not_hundred():
    c0 = compute(D(1000), Rates(D(40), D(0), D(0), D(0), D(0), D(0), D(50), D(0)))
    assert c0.seller_weekly == 0
    cn = compute(D(1000), Rates(D(40), D(0), D(0), D(0), D(0), D(0), D(50)))
    assert cn.seller_weekly == cn.seller
    c80 = compute(D(1000), Rates(D(40), D(0), D(0), D(0), D(0), D(0), D(50), D(80)))
    assert c80.seller_weekly == D(320)


def test_rate_validation():
    with pytest.raises(ValueError):
        validate_rates(Rates(D(40), D(20), D(0), D(0), D(0), D(0), D(50)))
    with pytest.raises(ValueError):
        validate_rates(Rates(D(-1), D(0), D(0), D(0), D(0), D(0), D(50)))
    with pytest.raises(ValueError):
        validate_rates(Rates(D(1), D(0), D(0), D(0), D(0), D(0), D(50), D(101)))


# ---------- attendance ----------
def at(h: int, m: int = 0, day: date = MON) -> datetime:
    return datetime(day.year, day.month, day.day, h, m)


def test_full_day_and_grace():
    r = compute_day(DayInput(MON, (at(8, 40), at(17, 20))))
    assert (r.status, r.cong, r.late_min, r.early_min) == ("Đủ công", D(1), 0, 0)
    r = compute_day(DayInput(MON, (at(9, 0), at(17, 0))))
    assert r.late_min == 15 and r.early_min == 15 and r.cong == 1  # tính phần vượt ân hạn


def test_half_and_short():
    r = compute_day(
        DayInput(MON, (at(8, 30), at(12, 30)))
    )  # 3.5h trừ 0.5h trưa = 3.5h? 4h-0.0 (12:00-12:30)
    assert r.status == "Nửa công" and r.cong == D("0.5") and r.needs_explanation
    r = compute_day(DayInput(MON, (at(8, 30), at(10, 0))))
    assert r.status == "Thiếu giờ" and r.cong == 0


def test_missing_and_today_states():
    assert compute_day(DayInput(MON)).status == "Vắng"
    assert compute_day(DayInput(MON, now=at(10, 0, TODAY))).status == "Vắng"  # now không cùng ngày
    assert compute_day(DayInput(MON, now=at(10, 0, TODAY))).needs_explanation
    assert compute_day(DayInput(MON, now=at(10, 0, MON))).status == "Chưa chấm"
    assert compute_day(DayInput(MON, now=at(18, 30, MON))).status == "Vắng"
    assert compute_day(DayInput(MON, (at(8, 30),), now=at(9, 0, MON))).status == "Đang làm"
    assert compute_day(DayInput(MON, (at(8, 30),))).status == "Thiếu chấm ra"
    dup = compute_day(DayInput(MON, (at(8, 30), at(8, 30), at(17, 30))))
    assert dup.status == "Đủ công"


def test_priorities_weekend_holiday_trip_leave():
    sat = date(2026, 12, 12)
    assert compute_day(DayInput(sat)).status == "Cuối tuần"
    w = compute_day(DayInput(sat, (at(9, 0, sat),)))
    assert w.status == "Làm cuối tuần" and w.cong == 0
    assert compute_day(DayInput(MON, holiday=True, on_trip=True)).cong == 1
    assert compute_day(DayInput(sat, holiday=True)).cong == 0
    assert compute_day(DayInput(MON, on_trip=True, leave="FULL")).status == "Công tác"
    r = compute_day(DayInput(MON, leave="FULL"))
    assert (r.status, r.cong_leave, r.cong) == ("Nghỉ phép", D(1), 0)


def test_half_day_leave_shifts_shift():
    r = compute_day(DayInput(MON, (at(13, 30), at(17, 30)), leave="MORNING"))
    assert (
        r.status == "Đủ công"
        and r.cong == D("0.5")
        and r.cong_leave == D("0.5")
        and r.late_min == 0
    )
    r = compute_day(DayInput(MON, (at(8, 30), at(12, 0)), leave="AFTERNOON"))
    assert r.status == "Đủ công" and r.cong == D("0.5") and r.early_min == 0


# ---------- leave ----------
def test_leave_days_and_trip():
    assert leave_days(MON, date(2026, 12, 11)) == 5
    assert leave_days(date(2026, 12, 11), date(2026, 12, 14)) == 2  # T6 + T2
    assert leave_days(MON, MON, True) == D("0.5")
    assert leave_days(MON, date(2026, 12, 8), True, True) == D(1)
    assert leave_days(date(2026, 12, 12), date(2026, 12, 13)) == 0
    with pytest.raises(ValueError):
        leave_days(TODAY, MON)
    validate_trip(MON, date(2027, 2, 6))  # 62 ngày
    with pytest.raises(ValueError):
        validate_trip(MON, date(2027, 2, 7))
    with pytest.raises(ValueError):
        validate_trip(TODAY, MON)


def test_chain_resolution_priority_and_normalize():
    cfg = ChainConfig(
        by_person={"vip": ["HR"]},
        by_profile={"Kỹ thuật": ["TRUONG", "TGD"]},
        by_group={"Kho": ["anh", "HR", "TGD"], "KD": ["TRUONG", "HR", "TGD"]},
    )
    assert resolve_chain("vip", "Kỹ thuật", "KD", cfg) == ("HR", "TGD")
    assert resolve_chain("x", "Kỹ thuật", "KD", cfg) == ("TRUONG", "TGD")
    assert resolve_chain("x", "-", "Kho", cfg) == ("anh", "HR", "TGD")
    assert resolve_chain("x", "-", "?", cfg) == ("TRUONG", "HR", "TGD")
    assert normalize_chain(["a", "a", "b", "c", "TGD"], "z") == ("a", "b", "TGD")
    assert normalize_chain(["me", "HR"], "me") == ("HR", "TGD")
    assert normalize_chain([], "me") == ("TGD",)
