"""Cờ track_balance, miễn chấm công, công tác (BUSINESS_TRIP) và chuỗi duyệt từ get_setting."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.approvals.domain import ticket_types as tt
from vita_erp.modules.hrm.domain.leave import resolve_chain
from vita_erp.modules.hrm.domain.leave_balance import (
    LeaveSettings,
    is_exempt_designation,
    month_entitled_ratio,
    tracks_balance,
)
from vita_erp.modules.hrm.services import logic as h
from vita_erp.vita_core.contracts import NoBusinessTrips, Ports
from vita_erp.vita_core.errors import ApprovalError

dec = st.decimals(min_value=0, max_value=40, places=1)


# ---- track_balance ----
def test_tracks_balance_default_only_annual() -> None:
    s = LeaveSettings()
    assert tracks_balance(s, "Phép năm")
    assert not tracks_balance(s, "Ốm đau")
    assert not tracks_balance(s, "không có")


def test_track_map_from_settings_json_enables_other_type() -> None:
    s = h.leave_settings_from({"leave_types_track_balance": '{"Phép năm": true, "Ốm đau": true}'})
    assert h.draws_balance("Ốm đau", s) and h.draws_balance("Phép năm", s)
    off = h.leave_settings_from({"leave_types_track_balance": '{"Phép năm": false}'})
    assert not h.draws_balance("Phép năm", off)


@pytest.mark.parametrize("bad", [None, "", "not json", "[1]", "{}", 5])
def test_track_map_bad_value_falls_back_to_default(bad: object) -> None:
    s = h.leave_settings_from({"leave_types_track_balance": bad})
    assert h.draws_balance("Phép năm", s) and not h.draws_balance("Ốm đau", s)


def test_draws_balance_without_settings_uses_default() -> None:
    assert h.draws_balance("Phép năm") and not h.draws_balance("Khác")


# ---- exempt designations ----
def test_exempt_designations_default_and_override() -> None:
    s = LeaveSettings()
    assert is_exempt_designation(s, "CEO") and not is_exempt_designation(s, "Kế toán")
    assert not is_exempt_designation(s, None)
    s2 = h.leave_settings_from({"exempt_designations": '["Kế toán"]'})
    assert is_exempt_designation(s2, "Kế toán") and not is_exempt_designation(s2, "CEO")
    assert h.leave_settings_from({"exempt_designations": ""}).exempt_designations == (
        LeaveSettings().exempt_designations
    )


# ---- month_entitled_ratio ----
def test_ratio_basic_and_cap() -> None:
    assert month_entitled_ratio(D(10), D(5), D(2), D(3), 20) == D(1)
    assert month_entitled_ratio(D(10), D(0), D(0), D(0), 20) == D("0.5")
    assert month_entitled_ratio(D(30), D(0), D(0), D(0), 20) == D(1)
    assert month_entitled_ratio(D(5), D(0), D(0), D(0), 0) == D(0)
    assert month_entitled_ratio(D(0), D(0), D(0), D(0), 22) == D(0)


def test_ratio_exempt_requires_active_and_standard_days() -> None:
    assert month_entitled_ratio(D(0), D(0), D(0), D(0), 22, exempt=True, active=True) == D(1)
    assert month_entitled_ratio(D(0), D(0), D(0), D(0), 22, exempt=True, active=False) == D(0)
    assert month_entitled_ratio(D(0), D(0), D(0), D(0), 0, exempt=True, active=True) == D(0)


@given(dec, dec, dec, dec, st.integers(-3, 31), st.booleans(), st.booleans())
def test_ratio_in_unit_interval(a: D, b: D, c: D, d: D, std: int, ex: bool, act: bool) -> None:
    assert D(0) <= month_entitled_ratio(a, b, c, d, std, ex, act) <= D(1)


@given(dec, dec, dec, dec, st.integers(1, 31))
def test_ratio_exempt_active_is_one(a: D, b: D, c: D, d: D, std: int) -> None:
    assert month_entitled_ratio(a, b, c, d, std, True, True) == D(1)


@given(dec, dec, dec, dec, dec, st.integers(1, 31), st.integers(0, 3))
def test_ratio_monotonic_in_each_input(
    a: D, b: D, c: D, d: D, extra: D, std: int, which: int
) -> None:
    base = [a, b, c, d]
    more = list(base)
    more[which] = more[which] + extra
    lo = month_entitled_ratio(*base, std)
    hi = month_entitled_ratio(*more, std)
    assert hi >= lo


# ---- BUSINESS_TRIP domain + port ----
def test_ticket_types_and_trip_range() -> None:
    assert tt.BUSINESS_TRIP == "BUSINESS_TRIP" and tt.is_standard_type(tt.BUSINESS_TRIP)
    assert not tt.is_standard_type("X")
    tt.validate_trip_range(date(2027, 1, 4), date(2027, 1, 4))
    with pytest.raises(ApprovalError):
        tt.validate_trip_range(date(2027, 1, 5), date(2027, 1, 4))
    with pytest.raises(ApprovalError):
        tt.validate_trip_range(date(2027, 1, 1), date(2027, 3, 4))  # 63 ngày


def test_expand_trip_days_clips_to_range() -> None:
    trips = [(date(2027, 1, 3), date(2027, 1, 6)), (date(2027, 1, 20), date(2027, 1, 21))]
    out = tt.expand_trip_days(trips, date(2027, 1, 5), date(2027, 1, 20))
    assert out == {date(2027, 1, 5), date(2027, 1, 6), date(2027, 1, 20)}
    assert tt.expand_trip_days(trips, date(2027, 2, 1), date(2027, 2, 2)) == frozenset()


class _FakeTrips:
    def approved_trip_days(self, employee: str, start: date, end: date) -> frozenset[date]:
        return frozenset({date(2027, 1, 5)}) if employee == "E1" else frozenset()


def test_ports_business_trip_null_object_when_approvals_off_or_unregistered() -> None:
    off = Ports({})
    off.register_business_trip(_FakeTrips)
    d = date(2027, 1, 5)
    assert off.business_trip.approved_trip_days("E1", d, d) == frozenset()
    on = Ports({"mod_approvals": True})
    assert isinstance(on.business_trip, NoBusinessTrips)  # chưa đăng ký -> null-object
    on.register_business_trip(_FakeTrips)
    assert on.business_trip.approved_trip_days("E1", d, d) == {d}
    assert on.business_trip.approved_trip_days("E2", d, d) == frozenset()


# ---- chuỗi duyệt từ get_setting ----
def test_chain_config_accepts_list_default_and_json_string() -> None:
    c = h.chain_config_from(["Direct Manager", "HR Manager"])
    assert resolve_chain("u", "p", "g", c) == ("Direct Manager", "HR Manager", "TGD")
    c2 = h.chain_config_from('{"by_person": {"a": ["HR"]}}')
    assert resolve_chain("a", "", "", c2) == ("HR", "TGD")
    for empty in (None, "", "garbage", 7):
        assert resolve_chain("u", "p", "g", h.chain_config_from(empty)) == ("TRUONG", "HR", "TGD")
