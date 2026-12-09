"""Domain thuần của Agent C: SLA deal, nhập lead, bàn giao tiền, thông báo, ghi chú trao đổi."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from vita_erp.modules.crm.domain import deal as dl
from vita_erp.modules.crm.domain import deal_sla as sla
from vita_erp.modules.crm.domain import lead_import as li
from vita_erp.modules.treasury.domain import handover as ho
from vita_erp.modules.treasury.domain.errors import SelfApprovalError, VoucherStateError
from vita_erp.modules.treasury.domain.shift import HandoverItem
from vita_erp.vita_core import notify_logic as notify
from vita_erp.vita_core import shell_logic
from vita_erp.vita_core.errors import InvalidArgumentError

TODAY = date(2026, 12, 9)
PIPE = "Bệnh viện - Thiết bị"


def _first_open() -> dl.Stage:
    return next(s for s in dl.stages_of(PIPE) if s.max_days is not None)


def test_overdue_needs_grace_and_open_status() -> None:
    st = _first_open()
    assert st.max_days is not None
    old = TODAY - timedelta(days=st.max_days + 31)
    recent = TODAY - timedelta(days=st.max_days + 5)
    deals = [
        sla.SlaDeal("a", PIPE, st.name, old, "Open"),
        sla.SlaDeal("b", PIPE, st.name, recent, "Open"),
        sla.SlaDeal("c", PIPE, st.name, old, "Lost"),
    ]
    got = sla.overdue_deals(deals, TODAY, 30)
    assert [o.name for o in got] == ["a"]
    assert got[0].days_over == 31
    assert "31" in got[0].reason


def test_grace_value_is_sanitised() -> None:
    assert sla.clean_grace("15") == 15
    for bad in (0, -3, "x", None):
        assert sla.clean_grace(bad) == sla.DEFAULT_GRACE_DAYS


def test_import_maps_bitrix_and_odoo_columns_and_flags_problems() -> None:
    rows = [
        {"NAME": "An", "COMPANY_TITLE": "Cty A", "PHONE": "0901 234 567", "EMAIL": "a@x.vn"},
        {"contact_name": "Binh", "partner_name": "Cty B", "phone": "0901234567"},
        {"name": "", "company": ""},
        {"name": "Cuong", "phone": "12"},
        {"name": "Dung", "phone": "0912345678"},
    ]
    plan = li.plan_import(rows, frozenset())
    assert [r.status for r in plan.rows] == ["OK", "DUPLICATE", "INVALID", "INVALID", "OK"]
    assert plan.rows[0].fields["company_name"] == "Cty A"
    assert plan.rows[0].line == 2


def test_import_detects_existing_phone_and_caps_rows() -> None:
    existing = frozenset({li.canonical_phone("0933555666") or ""})
    plan = li.plan_import([{"name": "X", "phone": "0933 555 666"}], existing)
    assert plan.rows[0].status == "DUPLICATE"
    with pytest.raises(InvalidArgumentError):
        li.plan_import([{"name": "x"}] * (li.MAX_ROWS + 1), frozenset())


def _items(*amounts: str) -> list[HandoverItem]:
    return [HandoverItem(f"J{i}", Decimal(a)) for i, a in enumerate(amounts)]


def test_handover_net_and_advance_bounds() -> None:
    total, adv, net = ho.build("h", "Chủ A", _items("1000000", "500000"), Decimal(200000), "k", "r")
    assert (total, adv, net) == (Decimal(1500000), Decimal(200000), Decimal(1300000))
    with pytest.raises(InvalidArgumentError):
        ho.build("h", "Chủ A", _items("100"), Decimal(101), "k", "r")
    with pytest.raises(InvalidArgumentError):
        ho.build("h", "Chủ A", _items("100"), Decimal(-1), "k", "r")
    with pytest.raises(InvalidArgumentError):
        ho.build("h", "Chủ A", _items("100"), Decimal(0), "k", "k")  # tự giao tự nhận
    with pytest.raises(InvalidArgumentError):
        ho.build("h", " ", _items("100"), Decimal(0), "k", "r")


def test_handover_confirm_rules() -> None:
    photo = "/private/files/phieu-01.jpg"
    ho.confirm(ho.PENDING, "k", "r", "r", photo)
    with pytest.raises(SelfApprovalError):
        ho.confirm(ho.PENDING, "k", "r", "k", photo)
    with pytest.raises(SelfApprovalError):
        ho.confirm(ho.PENDING, "k", "r", "x", photo)
    with pytest.raises(VoucherStateError):
        ho.confirm(ho.CONFIRMED, "k", "r", "r", photo)
    for bad in ("", "http://evil/x.jpg", "/files/../etc/passwd.jpg", "/files/a.exe"):
        with pytest.raises(InvalidArgumentError):
            ho.confirm(ho.PENDING, "k", "r", "r", bad)


def test_handover_cancel_rules() -> None:
    ho.cancel(ho.PENDING, "k", "k")
    with pytest.raises(SelfApprovalError):
        ho.cancel(ho.PENDING, "k", "r")
    with pytest.raises(VoucherStateError):
        ho.cancel(ho.CONFIRMED, "k", "k")


def test_notify_clean_strips_html_and_checks_route() -> None:
    k, t, b, r = notify.clean("Deal.SLA", "<b>Quá hạn</b>", "x" * 900, "/vita/crm/deals/ab12")
    assert (k, t, r) == ("deal.sla", "Quá hạn", "/vita/crm/deals/ab12")
    assert len(b) == notify.MAX_BODY
    for bad_route in ("http://evil", "//vita/x", "/vita/../x"):
        with pytest.raises(InvalidArgumentError):
            notify.clean("k", "t", "", bad_route)
    with pytest.raises(InvalidArgumentError):
        notify.clean("", "t", "", "")


def test_clean_note_limits() -> None:
    assert shell_logic.clean_note("  chào <i>bạn</i> ") == "chào bạn"
    with pytest.raises(InvalidArgumentError):
        shell_logic.clean_note("   ")
    with pytest.raises(InvalidArgumentError):
        shell_logic.clean_note("a" * (shell_logic.MAX_NOTE + 1))
