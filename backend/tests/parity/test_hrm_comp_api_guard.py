"""Smoke: api/ nạp được với `frappe` giả; module tắt => 403; ports mặc định là null-object."""

from __future__ import annotations

import importlib
from datetime import date
from typing import Any

import pytest

API = "vita_erp.modules.hrm_comp.api.hrm_comp"
CASES: list[tuple[str, tuple[Any, ...]]] = [
    ("timesheet_month", ("E1", "2026-12")),
    ("timesheet_close", ("2026-12",)),
    ("timesheet_unlock", ("2026-12", "x")),
    ("comp_run", ("2026-12", "[]")),
    ("comp_simulate_run", ("2026-12", "[]")),
    ("comp_simulate_employee", ("2026-12", "TP", "10000000", "{}", "{}", "0", "")),
    ("comp_rule_versions", ()),
    ("policy_overview", ()),
    ("policy_versions", ("P",)),
    ("policy_my_list", ()),
    ("policy_discard_draft", ("P", 1)),
    ("policy_position_options", ()),
    ("policy_publish", ("P", 1)),
    ("policy_acknowledge", ("P", 1)),
    ("policy_unread_report", ("P", 1)),
]


@pytest.mark.parametrize(("fn", "args"), CASES)
def test_disabled_module_is_403(fake_frappe: Any, fn: str, args: tuple[Any, ...]) -> None:
    mod = importlib.import_module(API)
    with pytest.raises(Exception) as ei:
        getattr(mod, fn)(*args)
    assert (
        "ERR_MODULE_DISABLED" in str(ei.value)
        or fake_frappe.local.response.get("http_status_code") == 403
    )


def test_null_ports_and_registration() -> None:
    from vita_erp.modules.hrm_comp import ports

    ps = ports.resolve_ports()
    assert ps.attendance.checkins("E", date(2026, 12, 1), date(2026, 12, 31)) == {}
    assert ps.leave.paid_leave("E", date(2026, 12, 1), date(2026, 12, 31)) == {}
    assert ps.trips.approved_trip_days("E", date(2026, 12, 1), date(2026, 12, 31)) == frozenset()
    assert ps.holidays.holidays(date(2026, 12, 1), date(2026, 12, 31)) == frozenset()
    assert ps.exemption.is_exempt("E", date(2026, 12, 1)) is False
    custom = ports.PortSet(exemption=_AlwaysExempt())
    ports.register_ports(lambda: custom)
    try:
        assert ports.resolve_ports().exemption.is_exempt("E", date(2026, 12, 1))
    finally:
        ports.register_ports(None)
    assert ports.resolve_ports().exemption.is_exempt("E", date(2026, 12, 1)) is False


class _AlwaysExempt:
    def is_exempt(self, employee: str, on: date) -> bool:
        return True
