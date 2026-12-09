"""Hàm thuần của services/ (HRM + Thầu/MOQ). Lớp Frappe kiểm ở CI."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from vita_erp.modules.hrm.services import logic as h
from vita_erp.modules.tender_moq.domain.shelf_life_fefo import allocate
from vita_erp.modules.tender_moq.services import logic as t
from vita_erp.vita_core.errors import InvariantViolation

# ---------- HRM ----------


def test_settings_from_row_uses_row_and_defaults() -> None:
    s = h.leave_settings_from(
        {"base_annual_leave_days": 14, "tenure_step_years": 0, "carry_over_max": None}
    )
    assert s.base_annual_leave_days == D(14)
    assert s.tenure_step_years == 1  # 0 -> không chia cho 0
    assert s.carry_over_max == D(5)


def test_chain_config_from_json_and_empty() -> None:
    c = h.chain_config_from({"by_person": {"a": ["TRUONG", "HR"]}})
    assert c.by_person["a"] == ("TRUONG", "HR")
    assert h.chain_config_from(None).by_group == {}


def test_select_fences_by_branch() -> None:
    rows = [
        {"geofence_name": "A", "lat": 1, "lng": 2, "radius_m": 50, "branch": "HN"},
        {"geofence_name": "B", "lat": 1, "lng": 2, "radius_m": 50, "branch": "HCM"},
    ]
    assert [f.name for f in h.select_fences(rows, "HN")] == ["A"]
    assert len(h.select_fences(rows, None)) == 2
    assert h.select_fences(rows, "DN") == []


def test_validate_checkin() -> None:
    assert h.validate_checkin("10.5", 106, None) == (10.5, 106.0, 0.0)
    for bad in [(91, 0, 1), (0, 181, 1), (float("nan"), 0, 1), (0, 0, -1)]:
        with pytest.raises(ValueError):
            h.validate_checkin(*bad)


def test_half_code_and_day_leave_code() -> None:
    a, b = date(2026, 12, 7), date(2026, 12, 9)
    assert h.half_code(a, a, b, True, False) == "AFTERNOON"
    assert h.half_code(b, a, b, False, True) == "MORNING"
    assert h.half_code(date(2026, 12, 8), a, b, True, True) == "FULL"
    assert h.half_code(date(2026, 12, 10), a, b, False, False) is None
    am = {"from_date": a, "to_date": a, "from_half": False, "to_half": True}
    pm = {"from_date": a, "to_date": a, "from_half": True, "to_half": False}
    assert h.day_leave_code(a, [am]) == "MORNING"
    assert h.day_leave_code(a, [am, pm]) == "FULL"
    assert h.day_leave_code(b, [am]) is None


def test_leave_year_rejects_cross_year() -> None:
    assert h.leave_year(date(2026, 1, 1), date(2026, 12, 31)) == 2026
    with pytest.raises(ValueError):
        h.leave_year(date(2026, 12, 31), date(2027, 1, 2))


def test_transition_balance_flow() -> None:
    used, pend = h.transition_balance(D(0), D(0), D(2), "reserve")
    assert (used, pend) == (D(0), D(2))
    assert h.transition_balance(used, pend, D(2), "approve") == (D(2), D(0))
    assert h.transition_balance(used, pend, D(2), "reject") == (D(0), D(0))
    assert h.transition_balance(D(2), D(0), D(2), "release_approved") == (D(0), D(0))


def test_transition_balance_never_negative() -> None:
    with pytest.raises(InvariantViolation):
        h.transition_balance(D(0), D(1), D(2), "approve")
    with pytest.raises(ValueError):
        h.transition_balance(D(0), D(0), D(0), "reserve")
    with pytest.raises(ValueError):
        h.transition_balance(D(0), D(0), D(1), "nope")


def test_cancel_action_by_status() -> None:
    assert h.cancel_action("Pending Approval") == "reject"
    assert h.cancel_action("Approved") == "release_approved"
    with pytest.raises(ValueError):
        h.cancel_action("Rejected")


def test_draws_balance_only_annual() -> None:
    assert h.draws_balance("Phép năm")
    assert not h.draws_balance("Không hưởng lương")


def test_completed_months() -> None:
    assert h.completed_months(date(2026, 4, 1)) == (2026, range(1, 4))
    assert h.completed_months(date(2026, 1, 1)) == (2025, range(1, 13))


def test_month_ratio_and_working_days() -> None:
    assert h.working_days_in_month(2026, 12) == 23
    assert h.month_ratio(D(30), 23) == D(1)  # trần 1
    assert h.month_ratio(D(0), 0) == D(0)
    assert h.month_ratio(D("11.5"), 23) == D("0.5")


def test_carry_helpers_and_tenure() -> None:
    assert h.year_start_carry(D(9), D(5)) == D(5)
    assert h.year_start_carry(D(-1), D(5)) == D(0)
    assert h.carry_used_proxy(D(4), D(10)) == D(4)
    assert h.tenure_years(date(2020, 6, 15), date(2026, 6, 14)) == 5
    assert h.tenure_years(date(2020, 6, 15), date(2026, 6, 15)) == 6
    assert h.tenure_years(None, date(2026, 1, 1)) == 0


def test_reverse_geocode_url_validates() -> None:
    assert h.reverse_geocode_url("http://geo.local/", 10.0, 106.0).startswith(
        "http://geo.local/reverse?"
    )
    with pytest.raises(ValueError):
        h.reverse_geocode_url("http://geo.local", 100, 0)


def test_default_checkin_path_has_no_http_imports() -> None:
    import vita_erp.modules.hrm.services.logic as logic

    src = open(logic.__file__, encoding="utf-8").read()
    assert "import requests" not in src and "import urllib" not in src
    assert "nominatim" not in src.lower()


# ---------- Thầu / MOQ ----------


def test_lot_id_roundtrip() -> None:
    assert t.split_lot_id(t.lot_id("B1", "WH-A")) == ("B1", "WH-A")


def _rows() -> list[dict[str, object]]:
    ok = {"co_status": "VERIFIED", "cq_status": "VERIFIED", "registration_number": "R1"}
    return [
        {"batch": "B2", "warehouse": "W", "on_hand": 10, "expiry": "2027-12-01", **ok},
        {"batch": "B1", "warehouse": "W", "on_hand": 10, "expiry": "2027-06-01", **ok},
        {"batch": "B3", "warehouse": "W", "on_hand": 50, "expiry": "2027-01-01"},  # thiếu CO/CQ
    ]


def test_build_batches_subtracts_reserved_and_fefo_allocates() -> None:
    batches = t.build_batches(_rows(), {t.lot_id("B1", "W"): D(4)})
    assert {b.batch_id: b.available for b in batches}["B1|W"] == D(6)
    req = t.build_requirement("2026-12-10", None)
    alloc = allocate(batches, req, D(12))
    assert alloc.allocations == (("B1|W", D(6)), ("B2|W", D(6)))
    assert alloc.shortage == D(0)
    assert "B3|W" in alloc.rejected
    assert t.check_allocation(alloc, batches, D(12)) == D(12)


def test_build_batches_available_never_negative() -> None:
    b = t.build_batches(_rows()[:1], {"B2|W": D(99)})
    assert b[0].available == D(0)


def test_check_allocation_detects_oversell() -> None:
    batches = t.build_batches(_rows()[:1], {})
    from vita_erp.modules.tender_moq.domain.shelf_life_fefo import Allocation

    bad = Allocation((("B2|W", D(11)),), D(0), {})
    with pytest.raises(InvariantViolation):
        t.check_allocation(bad, batches, D(11))


def test_full_stock_means_zero_material_request() -> None:
    batches = t.build_batches(_rows()[:2], {})
    alloc = allocate(batches, t.build_requirement("2026-12-10", None), D(20))
    assert alloc.shortage == D(0)


def test_build_lead_times_and_validation() -> None:
    lt = t.build_lead_times(10, 30, 5, 7, 3)
    assert lt.sea == 50 and lt.air == 25
    with pytest.raises(ValueError):
        t.build_lead_times(-1, 0, 0, 0, 0)


def test_parse_pool_lines() -> None:
    lines = t.parse_pool_lines([{"participant_type": "EXTERNAL_PARTNER", "commitment_status": "X"}])
    assert lines[0].participant_type == "EXTERNAL_PARTNER"
    assert t.parse_pool_lines(None) == []


def test_tender_ceiling_and_cancel_rules() -> None:
    assert t.tender_ceiling_ok(D(110), D(100), D(0), D(10))
    assert not t.tender_ceiling_ok(D(111), D(100), D(0), D(10))
    assert not t.tender_ceiling_ok(D(-1), D(100), D(0), D(10))
    assert t.can_cancel_call_off("Open")
    assert not t.can_cancel_call_off("Cancelled")
