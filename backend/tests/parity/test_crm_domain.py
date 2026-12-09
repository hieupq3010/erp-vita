from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from vita_erp.modules.crm import ports
from vita_erp.modules.crm.domain import c360, deal, lead, party
from vita_erp.vita_core.errors import InvalidArgumentError, VitaError

D = Decimal


# ---- party ----
def test_normalize_name_strips_prefix_and_accents() -> None:
    assert party.normalize_name("Công ty TNHH Đại Phát") == "dai phat"
    assert party.normalize_name("BV Bạch Mai") == party.normalize_name("Bệnh viện Bạch Mai")


def test_phone_rules() -> None:
    assert party.canonical_phone("+84 912 345 678") == "0912345678"
    assert party.canonical_phone("1800 1234") == "18001234"
    assert party.canonical_phone("12345") is None
    assert party.phone_key("0912345678") == "912345678"
    assert party.phone_key("1234567") == ""  # < 8 số: không dùng so trùng


def test_find_duplicates_by_each_key() -> None:
    ex = [party.Party("C1", "Công ty Đại Phát", "0912345678", "0101234567")]
    assert party.find_duplicates("DAI PHAT", "", "", ex)[0].reasons == ("name",)
    assert party.find_duplicates("X", "+84912345678", "", ex)[0].reasons == ("phone",)
    assert party.find_duplicates("X", "", "0101-234-567", ex)[0].reasons == ("tax_id",)
    assert party.find_duplicates("X", "", "123", ex) == ()


# ---- lead ----
def test_lead_converted_only_via_convert() -> None:
    with pytest.raises(lead.LeadTransitionError):
        lead.check_lead_transition("Open", "Converted")
    lead.check_lead_transition("Open", "Converted", via_convert=True)
    with pytest.raises(lead.LeadTransitionError):
        lead.check_lead_transition("Converted", "Open")
    lead.check_lead_transition("Replied", "Interested")


def test_lead_filters_and_validation() -> None:
    assert not lead.matches_filter("dang_mo", "Converted", "u", "u")
    assert lead.matches_filter("cua_toi", "Open", "u", "u")
    assert not lead.matches_filter("cua_toi", "Open", "x", "u")
    with pytest.raises(InvalidArgumentError):
        lead.validate_new_lead({"city": "HN"})
    assert lead.validate_new_lead({"lead_name": "A", "evil": "x"}) == {"lead_name": "A"}
    assert lead.escape_like("50%_a\\") == "50\\%\\_a\\\\"


def test_lead_score_bounds_and_bands() -> None:
    full = lead.LeadScoreInput(
        "Giới thiệu", "0912345678", "a@b.vn", "Cty A", "An", "HN", "0101234567", True
    )
    assert lead.score_lead(full) == 100 and lead.score_band(100) == "HOT"
    assert lead.score_lead(lead.LeadScoreInput()) == 0 and lead.score_band(0) == "COLD"


# ---- deal ----
def test_seven_pipelines_end_with_won_lost() -> None:
    assert len(deal.PIPELINES) == 7
    for stages in deal.PIPELINES.values():
        assert [s.name for s in stages[-2:]] == [deal.WON, deal.LOST]
        assert stages[-2].probability == 100 and stages[-1].probability == 0


def test_stage_change_guards() -> None:
    p = "Bệnh viện - Thiết bị"
    ch = deal.check_stage_change(p, "Xác định nhu cầu", "Báo giá & Hồ sơ")
    assert (ch.probability, ch.status) == (40, "Open")
    with pytest.raises(deal.DealTransitionError):
        deal.check_stage_change(p, "Xác định nhu cầu", "Thua")
    lost = deal.check_stage_change(p, "Xác định nhu cầu", "Thua", lost_reason="giá")
    assert lost.status == "Lost"
    with pytest.raises(deal.DealTransitionError):
        deal.check_stage_change(p, "Thắng", "Xác định nhu cầu")  # đã đóng
    assert deal.check_stage_change(p, "Thắng", "Xác định nhu cầu", reopen=True).status == "Open"
    with pytest.raises(InvalidArgumentError):
        deal.check_stage_change(p, "Xác định nhu cầu", "Listing")  # bước thuộc luồng khác


def test_deal_value_server_computed() -> None:
    lines = [deal.DealLine("A", D("2"), D("1000.5")), deal.DealLine("", D("0"), D("0"))]
    assert deal.deal_value(lines, D("999")) == D("2001.00")  # bỏ số nhập tay, bỏ dòng trống
    assert deal.deal_value([], D("500")) == D("500.00")
    with pytest.raises(InvalidArgumentError):
        deal.deal_value([deal.DealLine("A", D("0"), D("1"))], D("0"))
    with pytest.raises(InvalidArgumentError):
        deal.deal_value([deal.DealLine(f"I{i}", D("1"), D("1")) for i in range(101)], D("0"))


def test_sla_and_funnel() -> None:
    st = deal.get_stage("Khách lẻ - OxyLife Home", "Mới")  # 3 ngày
    today = date(2026, 12, 9)
    assert deal.stage_sla(st, today - timedelta(days=5), today).days_over == 2
    assert not deal.stage_sla(st, today - timedelta(days=3), today).overdue
    fd = [
        deal.FunnelDeal("P", "s1", D("1000"), 50, "Open"),
        deal.FunnelDeal("P", "s2", D("1000"), 100, "Won"),
    ]
    assert deal.weighted_pipeline(fd) == {"P": D("500.00")}


# ---- 360 ----
def test_drink_cycle_formula() -> None:
    today = date(2026, 12, 9)
    orders = [
        c360.CycleOrder(date(2026, 10, 1), D("24")),  # 2 thùng
        c360.CycleOrder(date(2026, 11, 1), D("12")),  # 1 thùng
    ]
    cy = c360.drink_cycle(orders, today)
    assert cy.days_per_thung == D(31) / D(2)  # 31 ngày / 2 thùng (trừ đơn cuối)
    assert cy.next_date == date(2026, 11, 1) + timedelta(days=16)  # round(1 x 15.5) = 16
    assert c360.drink_cycle(orders[:1], today).days_per_thung == D(10)
    assert c360.drink_cycle([], today).next_date is None


def test_ltv_aov_stage_filter() -> None:
    d0 = date(2026, 1, 1)
    rows = [
        c360.OrderRow("1", d0, "Hoàn tất", D("1000")),
        c360.OrderRow("2", d0, "Đang giao", D("501")),
        c360.OrderRow("3", d0, "Hủy", D("9999")),
    ]
    s = c360.spend_summary(rows)
    assert (s.ltv, s.aov, s.order_count) == (D("1501.00"), D("751"), 2)


def test_timeline_cap_and_aggregate_null_sources() -> None:
    d0 = date(2026, 1, 1)
    many = [c360.TimelineItem(d0 + timedelta(days=i), "order", f"O{i}", "x") for i in range(50)]
    assert len(c360.merge_timeline(many)) == 30
    out = c360.aggregate_360("C", c360.ProfileFields(name="A"), (), (), D(0), (), (), d0)
    assert out.order_count == 0 and out.profile_score == 20 and out.cycle.next_date is None


# ---- ports / null-object ----
def test_ports_null_when_module_off_or_unregistered() -> None:
    ports.reset_registry()
    req = {"mod_sales": True}
    assert ports.orders_port(req).orders("C") == ()
    ports.register("orders", lambda: ports.NullOrders())
    assert ports.available_sources(req) == ("orders",)
    assert ports.available_sources({}) == ()  # module tắt -> null-object, không crash
    assert ports.receivable_port({}).outstanding("C") == D(0)
    assert ports.downstream_port(req).create_quotation("k", "C", "D") == ""
    ports.reset_registry()
    with pytest.raises(ValueError):
        ports.register("nope", lambda: object())


def test_errors_are_vita_errors() -> None:
    assert issubclass(deal.DealTransitionError, VitaError)
