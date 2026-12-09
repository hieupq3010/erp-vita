from __future__ import annotations

from decimal import Decimal as D

from vita_erp.composition import build_ports


def test_off_uses_direct_fallback():
    p = build_ports({"mod_approvals": False})
    assert p.approval.request("PO", "1", D(1), "u").approved


def test_on_uses_real_port_factory():
    p = build_ports({"mod_approvals": True})
    # factory trả FrappeApproval (import frappe lười); ở đây chỉ kiểm cổng được chọn khác fallback
    assert p._approval_impl is not None


def test_business_trip_port_registered_and_null_when_off():
    from datetime import date

    d = date(2027, 1, 5)
    off = build_ports({"mod_approvals": False})
    assert off.business_trip.approved_trip_days("E1", d, d) == frozenset()
    assert build_ports({"mod_approvals": True})._trip_impl is not None
