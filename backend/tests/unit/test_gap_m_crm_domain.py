"""Gap M #4/#14/#15: domain thuần của phễu nâng cao, vận hành lead/khách, phiếu kỹ thuật."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.crm.domain import customerops as co
from vita_erp.modules.crm.domain import funnel as fn
from vita_erp.modules.crm.domain import leadops as lo
from vita_erp.modules.crm.domain import ticket as tk
from vita_erp.vita_core.errors import InvalidArgumentError

TODAY = date(2026, 12, 10)
PIPE = "Bệnh viện - Thiết bị"
S1, S2, S3 = "Xác định nhu cầu", "Trình bày & Demo", "Báo giá & Hồ sơ"


# ---------------------------------------------------------------- phễu
def test_quarter_helpers() -> None:
    assert fn.quarter_of(date(2026, 12, 10)) == (2026, 4)
    assert fn.quarter_range(2026, 4) == (date(2026, 10, 1), date(2026, 12, 31))
    assert fn.quarter_range(2026, 1)[1] == date(2026, 3, 31)
    with pytest.raises(InvalidArgumentError):
        fn.quarter_range(2026, 5)


def test_quarter_target_priority_quarter_then_months_then_year_div_4() -> None:
    year = fn.validate_target("YEAR", 2026, 0, Decimal("1200000000"))
    assert fn.quarter_target([year], 2026, 4) == (Decimal("300000000"), "YEAR")
    months = [fn.validate_target("MONTH", 2026, m, Decimal("100000000")) for m in (10, 11)]
    assert fn.quarter_target([year, *months], 2026, 4) == (Decimal("200000000"), "MONTH")
    qt = fn.validate_target("QUARTER", 2026, 4, Decimal("999"))
    assert fn.quarter_target([year, *months, qt], 2026, 4) == (Decimal("999"), "QUARTER")
    assert fn.quarter_target([year], 2025, 4) == (None, "")  # khác năm: không bịa mục tiêu


@pytest.mark.parametrize(
    "args",
    [
        ("DAY", 2026, 1, "1"),
        ("MONTH", 2026, 13, "1"),
        ("QUARTER", 2026, 0, "1"),
        ("YEAR", 1999, 0, "1"),
        ("YEAR", 2026, 0, "-1"),
    ],
)
def test_validate_target_rejects(args: tuple[str, int, int, str]) -> None:
    with pytest.raises(InvalidArgumentError):
        fn.validate_target(args[0], args[1], args[2], Decimal(args[3]))


def test_coverage_none_when_no_target_or_done() -> None:
    assert fn.coverage(Decimal(50), None, Decimal(0)) is None
    assert fn.coverage(Decimal(50), Decimal(100), Decimal(100)) is None
    assert fn.coverage(Decimal(50), Decimal(200), Decimal(100)) == Decimal("50.0")


def _ev(deal: str, a: str, b: str, d: str) -> fn.StageEvent:
    return fn.StageEvent(deal, PIPE, a, b, date.fromisoformat(d))


def test_stage_conversion_window_and_direction() -> None:
    events = [
        _ev("D1", S1, S2, "2026-06-01"),
        _ev("D2", S1, S2, "2026-07-01"),
        _ev("D3", S1, "Thua", "2026-08-01"),
        _ev("D4", S1, S2, "2025-01-01"),  # ngoài 365 ngày
        _ev("D5", S2, S1, "2026-09-01"),  # đi lùi: bỏ
        _ev("D1", S1, S2, "2026-06-02"),  # trùng deal: đếm một lần
    ]
    rows = {r.stage: r for r in fn.stage_conversion(PIPE, events, {S1: 4}, TODAY)}
    assert (rows[S1].advanced, rows[S1].lost, rows[S1].pending) == (2, 1, 4)
    assert rows[S1].rate == Decimal("66.7")
    assert rows[S3].rate is None  # không có dữ liệu -> None, không phải 0%


def test_win_rate_12_months() -> None:
    closed = [
        ("Won", date(2026, 11, 1)),
        ("Won", date(2026, 1, 5)),
        ("Lost", date(2026, 3, 1)),
        ("Lost", date(2025, 6, 1)),
        ("Open", date(2026, 12, 1)),
    ]
    w = fn.win_rate(closed, TODAY)
    assert (w.won, w.lost, w.rate) == (2, 1, Decimal("66.7"))
    assert fn.win_rate([], TODAY).rate is None


def test_stalled_deals_threshold_sorted_and_skips_deleted() -> None:
    rows = [
        {
            "name": "A",
            "title": "a",
            "stage": S1,
            "status": "Open",
            "stage_since": "2026-11-01",
            "amount": "10",
            "sales_person": "x",
        },
        {
            "name": "B",
            "title": "b",
            "stage": S1,
            "status": "Open",
            "stage_since": "2026-11-26",
            "amount": "10",
        },  # 14 ngày: chưa
        {
            "name": "C",
            "title": "c",
            "stage": S1,
            "status": "Open",
            "stage_since": "2026-10-01",
            "amount": "5",
        },
        {"name": "D", "status": "Open", "stage_since": "2026-01-01", "is_deleted": 1},
        {"name": "E", "status": "Won", "stage_since": "2026-01-01"},
    ]
    got = fn.stalled_deals(rows, TODAY)
    assert [s.name for s in got] == ["C", "A"] and got[0].days == 70


def test_sale_rows_signed_weighted_coverage_and_stalled() -> None:
    deals = [
        {
            "name": "1",
            "sales_person": "a@x",
            "status": "Won",
            "stage_since": "2026-11-05",
            "amount": "300",
        },
        {
            "name": "2",
            "sales_person": "a@x",
            "status": "Won",
            "stage_since": "2026-02-05",
            "amount": "999",
        },  # quý khác
        {
            "name": "3",
            "sales_person": "a@x",
            "status": "Open",
            "stage_since": "2026-10-01",
            "amount": "1000",
            "probability": 50,
        },
        {
            "name": "4",
            "sales_person": "b@x",
            "status": "Open",
            "stage_since": "2026-12-09",
            "amount": "200",
            "probability": 10,
        },
    ]
    rows = {r.sales_person: r for r in fn.sale_rows(deals, {"a@x": Decimal(1000)}, TODAY)}
    a = rows["a@x"]
    assert (a.signed, a.weighted, a.open_deals, a.stalled) == (Decimal(300), Decimal(500), 1, 1)
    assert a.coverage == Decimal("71.4")  # 500 / (1000 - 300)
    assert rows["b@x"].target is None and rows["b@x"].coverage is None and rows["b@x"].stalled == 0


@given(
    weighted=st.decimals(min_value=0, max_value=10**12, places=0),
    target=st.decimals(min_value=1, max_value=10**12, places=0),
    signed=st.decimals(min_value=0, max_value=10**12, places=0),
)
def test_property_coverage_non_negative_and_none_when_done(
    weighted: Decimal, target: Decimal, signed: Decimal
) -> None:
    c = fn.coverage(weighted, target, signed)
    assert (c is None) == (signed >= target)
    assert c is None or c >= 0


# ---------------------------------------------------------------- lead
def test_outcome_validation() -> None:
    with pytest.raises(InvalidArgumentError):
        lo.clean_outcome("FAX", "NO_ANSWER", "", None, TODAY)
    with pytest.raises(InvalidArgumentError):
        lo.clean_outcome("CALL", "CALL_BACK", "", None, TODAY)  # hẹn gọi lại cần ngày
    with pytest.raises(InvalidArgumentError):
        lo.clean_outcome("CALL", "CALL_BACK", "", date(2026, 1, 1), TODAY)
    ok = lo.clean_outcome("CALL", "INTERESTED", "  muốn   báo giá ", None, TODAY)
    assert ok.note == "muốn báo giá"


def test_status_after_outcome_only_moves_forward_and_never_closes() -> None:
    assert lo.status_after_outcome("Open", "INTERESTED") == "Interested"
    assert lo.status_after_outcome("Open", "NO_ANSWER") == "Open"
    assert lo.status_after_outcome("Interested", "CALL_BACK") == "Interested"  # không lùi
    assert lo.status_after_outcome("Converted", "INTERESTED") == "Converted"
    assert lo.status_after_outcome("Do Not Contact", "QUOTED") == "Do Not Contact"
    assert lo.status_after_outcome("Open", "NOT_INTERESTED") == "Replied"  # ghi nhận, không tự đóng


def test_tags_normalize_dedupe_and_limits() -> None:
    assert lo.normalize_tags("VIP, vip ,  bệnh viện,,") == ["VIP", "bệnh viện"]
    with pytest.raises(InvalidArgumentError):
        lo.normalize_tags([f"t{i}" for i in range(11)])
    with pytest.raises(InvalidArgumentError):
        lo.normalize_tags("x" * 31)


@given(st.lists(st.text(max_size=12), max_size=8))
def test_property_tags_roundtrip_idempotent(raw: list[str]) -> None:
    try:
        once = lo.normalize_tags([t.replace(",", " ") for t in raw])
    except InvalidArgumentError:
        return
    assert lo.normalize_tags(lo.join_tags(once)) == once


def test_pick_on_duty_least_loaded_then_name() -> None:
    assert lo.pick_on_duty({"b@x": 2, "a@x": 2, "c@x": 5}) == "a@x"
    assert lo.pick_on_duty({"a@x": 9, "b@x": 1}, exclude=["b@x"]) == "a@x"
    assert lo.pick_on_duty({}) is None and lo.pick_on_duty({"a@x": 0}, exclude=["a@x"]) is None


@pytest.mark.parametrize(
    ("hours", "level", "want"),
    [
        (1, 0, "NONE"),
        (4, 0, "REMIND"),
        (4, 1, "NONE"),
        (8, 0, "REASSIGN"),
        (9, 1, "REASSIGN"),
        (99, 2, "NONE"),
    ],
)
def test_escalation_step(hours: float, level: int, want: str) -> None:
    assert lo.escalation_step(hours, level, 4) == want


@given(hours=st.floats(0, 1000, allow_nan=False), level=st.integers(0, 3))
def test_property_escalation_never_regresses(hours: float, level: int) -> None:
    step = lo.escalation_step(hours, level, 4)
    assert not (level >= lo.ESCALATION_FINAL and step != "NONE")
    assert not (hours < 4 and step != "NONE")


# ---------------------------------------------------------------- khách
FACTS = {
    "customer_group": "Bệnh viện",
    "open_deals": 2,
    "won_amount": "5000000",
    "has_tax_id": True,
    "idle_days": 40,
}


def test_segment_rules_validate_and_match() -> None:
    rules = co.validate_rules(
        [
            {"field": "customer_group", "op": "contains", "value": "bệnh"},
            {"field": "open_deals", "op": "gte", "value": "1"},
            {"field": "has_tax_id", "op": "eq", "value": True},
        ]
    )
    assert co.segment_matches(rules, FACTS)
    assert not co.segment_matches(
        co.validate_rules([{"field": "won_amount", "op": "gt", "value": "5000000"}]), FACTS
    )
    # thiếu dữ kiện không khớp, kể cả neq
    assert not co.segment_matches(
        co.validate_rules([{"field": "territory", "op": "neq", "value": "x"}]), FACTS
    )


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "x",
        [{"field": "secret", "op": "eq", "value": "1"}],
        [{"field": "open_deals", "op": "contains", "value": "1"}],
        [{"field": "open_deals", "op": "gt", "value": "abc"}],
        [{"field": "has_tax_id", "op": "gt", "value": "1"}],
        [{"field": "open_deals", "op": "gt", "value": "1"}] * 9,
    ],
)
def test_segment_rules_reject(bad: object) -> None:
    with pytest.raises(InvalidArgumentError):
        co.validate_rules(bad)


@given(st.integers(0, 6), st.integers(0, 100))
def test_property_adding_rule_never_widens_segment(n_deals: int, idle: int) -> None:
    facts = {"open_deals": n_deals, "idle_days": idle}
    base = co.validate_rules([{"field": "open_deals", "op": "gte", "value": "1"}])
    more = co.validate_rules(
        [
            {"field": "open_deals", "op": "gte", "value": "1"},
            {"field": "idle_days", "op": "gte", "value": "30"},
        ]
    )
    assert (not co.segment_matches(more, facts)) or co.segment_matches(base, facts)


def test_ownership_state_boundaries() -> None:
    assert co.ownership_state(date(2026, 12, 17), TODAY) == "EXPIRING"
    assert co.ownership_state(date(2026, 12, 18), TODAY) == "ACTIVE"
    assert co.ownership_state(date(2026, 12, 9), TODAY) == "EXPIRED"
    assert co.ownership_state(date(2027, 1, 1), TODAY, released=True) == "RELEASED"
    assert co.default_valid_until(TODAY, 90) == date(2027, 3, 10)
    co.check_claim(None, "a", False)
    co.check_claim("a", "a", False)
    with pytest.raises(InvalidArgumentError):
        co.check_claim("b", "a", False)
    co.check_claim("b", "a", True)


def test_care_reasons() -> None:
    assert co.care_reasons("EXPIRING", 45, 0) == [
        "Sắp hết hạn sở hữu",
        "45 ngày chưa có hoạt động",
        "Chưa có deal đang mở",
    ]
    assert co.care_reasons("ACTIVE", 3, 1) == []


def test_change_request_validation() -> None:
    assert co.validate_change("mobile_no", "0911000111", "+84 905 111 222") == "0905111222"
    assert co.validate_change("tax_id", "", "0312-345-678-9") == "03123456789"
    for field, new in (
        ("mobile_no", "123"),
        ("tax_id", "12"),
        ("email_id", "x@"),
        ("customer_type", "Other"),
        ("territory", "x"),
    ):
        with pytest.raises(InvalidArgumentError):
            co.validate_change(field, "", new)
    with pytest.raises(InvalidArgumentError):
        co.validate_change("email_id", "a@b.vn", "a@b.vn")  # không đổi
    with pytest.raises(InvalidArgumentError):
        co.check_decider("a", "a")
    co.check_decider("a", "b")


# ---------------------------------------------------------------- phiếu kỹ thuật
def test_ticket_clean_new() -> None:
    t = tk.clean_new(
        {
            "customer": "KH1",
            "subject": " Máy  tạo oxy lỗi ",
            "ticket_type": "REPAIR",
            "scheduled_on": "2026-12-12",
        },
        TODAY,
    )
    assert (
        t.subject == "Máy tạo oxy lỗi"
        and t.priority == "NORMAL"
        and t.scheduled_on == date(2026, 12, 12)
    )
    for bad in (
        {"subject": "x"},
        {"customer": "K", "subject": ""},
        {"customer": "K", "subject": "x", "priority": "MAX"},
        {"customer": "K", "subject": "x", "scheduled_on": "2020-01-01"},
    ):
        with pytest.raises(InvalidArgumentError):
            tk.clean_new(bad, TODAY)


def test_ticket_state_machine() -> None:
    tk.check_transition("NEW", "ASSIGNED", "kt@x", "")
    with pytest.raises(InvalidArgumentError):
        tk.check_transition("NEW", "ASSIGNED", "", "")  # chưa có kỹ thuật viên
    with pytest.raises(tk.TicketTransitionError):
        tk.check_transition("NEW", "RESOLVED", "kt@x", "xong")
    with pytest.raises(InvalidArgumentError):
        tk.check_transition("IN_PROGRESS", "RESOLVED", "kt@x", "  ")
    tk.check_transition("RESOLVED", "IN_PROGRESS", "kt@x", "")  # mở lại
    for end in ("CLOSED", "CANCELLED"):
        for nxt in ("NEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "CLOSED"):
            with pytest.raises(tk.TicketTransitionError):
                tk.check_transition(end, nxt, "kt@x", "x")
