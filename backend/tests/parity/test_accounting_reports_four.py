"""4 báo cáo kế toán bổ sung (gap B-185..B-188): golden theo công thức hynozen + Hypothesis cho phần tiền."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.accounting_reports.domain import export as ex
from vita_erp.modules.accounting_reports.domain import reports as rp
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
BASE = date(2026, 3, 1)


def test_payable_groups_by_supplier_and_paid_is_total_minus_outstanding() -> None:
    inv = [
        rp.PurchaseInvoiceLine("NCC A", "PINV-1", D(1000), D(400)),
        rp.PurchaseInvoiceLine("NCC A", "PINV-2", D(500), D(0)),
        rp.PurchaseInvoiceLine("NCC B", "PINV-3", D(900), D(900)),
        rp.PurchaseInvoiceLine("NCC A", "PINV-4", D(-100), D(-100)),  # trả hàng
    ]
    r = rp.payable(inv, date(2026, 3, 31))
    # sắp theo còn nợ giảm dần: B 900, A 300
    assert [row[0] for row in r.rows] == ["NCC B", "NCC A"]
    assert r.rows[1] == ("NCC A", D(3), D(1400), D(1100), D(300))
    assert r.totals == ("Tổng", D(4), D(2300), D(1100), D(1200))


@settings(max_examples=80, deadline=None)
@given(
    data=st.lists(
        st.tuples(st.integers(0, 4), st.integers(0, 10**9), st.integers(0, 100)), max_size=40
    )
)
def test_payable_property_paid_plus_outstanding_equals_total(
    data: list[tuple[int, int, int]],
) -> None:
    inv = [
        rp.PurchaseInvoiceLine(f"S{s}", f"P{i}", D(t), D(t) * D(pct) / D(100))
        for i, (s, t, pct) in enumerate(data)
    ]
    r = rp.payable(inv, BASE)
    for row in r.rows:
        assert row[3] + row[4] == row[2]  # type: ignore[operator]
    assert r.totals[2] == sum((x.total for x in inv), D(0))
    assert r.totals[4] == sum((x.outstanding for x in inv), D(0))


def test_sales_invoices_filters_period_flags_return_and_einvoice() -> None:
    lines = [
        rp.SalesInvoiceLine(
            date(2026, 3, 2),
            "SI-2",
            "C26 7",
            "Công ty B",
            "0312345678",
            D(1000),
            D(80),
            D(1080),
            "ISSUED",
        ),
        rp.SalesInvoiceLine(date(2026, 3, 1), "SI-1", "", "Khách lẻ", "", D(500), D(0), D(500), ""),
        rp.SalesInvoiceLine(
            date(2026, 3, 3), "SI-3", "", "Công ty B", "", D(-100), D(-8), D(-108), "", True
        ),
        rp.SalesInvoiceLine(date(2026, 4, 1), "SI-4", "", "ngoài kỳ", "", D(1), D(0), D(1), ""),
    ]
    r = rp.sales_invoices(lines, date(2026, 3, 1), date(2026, 3, 31))
    assert [x[1] for x in r.rows] == ["SI-1", "SI-2", "SI-3"]
    assert r.rows[0][8] == "Chưa xuất"
    assert r.rows[2][8] == "Trả hàng · Chưa xuất"
    assert r.totals[5:8] == (D(1400), D(72), D(1472))
    with pytest.raises(InvalidArgumentError):
        rp.sales_invoices(lines, date(2026, 4, 1), date(2026, 3, 1))


def _item_lines() -> list[rp.SalesItemLine]:
    return [
        rp.SalesItemLine(date(2026, 3, 1), "SI-1", "Gạc", "Zalo", D(10), D(1000), D(1080)),
        rp.SalesItemLine(date(2026, 3, 1), "SI-1", "Bông", "Zalo", D(5), D(500), D(540)),
        rp.SalesItemLine(date(2026, 3, 2), "SI-2", "Gạc", "", D(2), D(200), D(216)),
        rp.SalesItemLine(date(2026, 3, 2), "SI-3", "Gạc", "Web", D(-1), D(-100), D(-108)),
        rp.SalesItemLine(date(2025, 1, 1), "SI-0", "Gạc", "Web", D(99), D(99), D(99)),
    ]


def test_sales_summary_by_item_day_channel() -> None:
    s, e = date(2026, 3, 1), date(2026, 3, 31)
    by_item = rp.sales_summary(_item_lines(), s, e, "item")
    assert by_item.rows[0] == ("Gạc", D(3), D(11), D(1100), D(88), D(1188))
    assert by_item.totals == ("Tổng", D(3), D(16), D(1600), D(128), D(1728))
    by_day = rp.sales_summary(_item_lines(), s, e, "day")
    assert [r[0] for r in by_day.rows] == ["2026-03-01", "2026-03-02"]
    by_ch = rp.sales_summary(_item_lines(), s, e, "channel")
    assert "(không ghi)" in [r[0] for r in by_ch.rows]
    with pytest.raises(InvalidArgumentError):
        rp.sales_summary(_item_lines(), s, e, "bogus")


@settings(max_examples=80, deadline=None)
@given(
    data=st.lists(
        st.tuples(st.integers(0, 40), st.integers(0, 5), st.integers(0, 10**7), st.integers(0, 30)),
        max_size=40,
    ),
    group=st.sampled_from(rp.SUMMARY_GROUPS),
)
def test_sales_summary_property_totals_independent_of_grouping(
    data: list[tuple[int, int, int, int]], group: str
) -> None:
    lines = [
        rp.SalesItemLine(
            BASE + timedelta(days=d),
            f"SI{i}",
            f"I{it}",
            f"C{it % 2}",
            D(1),
            D(net),
            D(net) + D(vat),
        )
        for i, (d, it, net, vat) in enumerate(data)
    ]
    s, e = BASE, BASE + timedelta(days=30)
    r = rp.sales_summary(lines, s, e, group)
    inside = [x for x in lines if s <= x.day <= e]
    assert r.totals[3] == sum((x.net for x in inside), D(0))
    assert r.totals[5] == sum((x.amount for x in inside), D(0))
    assert r.totals[4] == r.totals[5] - r.totals[3]  # type: ignore[operator]


def test_stock_movement_opening_in_out_closing() -> None:
    L = rp.StockLedgerLine
    lines = [
        L(date(2026, 2, 1), "Gạc", "Kho A", D(100), D(1000)),
        L(date(2026, 2, 20), "Gạc", "Kho A", D(-30), D(-300)),
        L(date(2026, 3, 5), "Gạc", "Kho A", D(50), D(500)),
        L(date(2026, 3, 9), "Gạc", "Kho A", D(-20), D(-200)),
        L(date(2026, 4, 1), "Gạc", "Kho A", D(999), D(9)),  # sau kỳ: bỏ
        L(date(2026, 1, 1), "Cũ", "Kho B", D(5), D(50)),
        L(date(2026, 1, 2), "Cũ", "Kho B", D(-5), D(-50)),  # tồn 0, không phát sinh: ẩn
    ]
    r = rp.stock_movement(lines, date(2026, 3, 1), date(2026, 3, 31))
    assert r.rows == (("Gạc", "Kho A", D(70), D(50), D(20), D(100), D(1000)),)
    assert r.totals[5] == D(100)


@settings(max_examples=80, deadline=None)
@given(
    data=st.lists(
        st.tuples(st.integers(-40, 60), st.integers(0, 3), st.integers(-500, 500)), max_size=50
    )
)
def test_stock_movement_property_closing_is_cumulative_qty(
    data: list[tuple[int, int, int]],
) -> None:
    lines = [
        rp.StockLedgerLine(BASE + timedelta(days=d), f"I{it}", "K", D(q), D(q) * D(10))
        for d, it, q in data
    ]
    s, e = BASE, BASE + timedelta(days=30)
    r = rp.stock_movement(lines, s, e)
    for row in r.rows:
        item = row[0]
        cum = sum((x.qty for x in lines if x.item == item and x.day <= e), D(0))
        assert row[5] == cum
        assert row[2] + row[3] - row[4] == row[5]  # type: ignore[operator]


def test_new_reports_export_csv_safe() -> None:
    r = rp.sales_invoices(
        [rp.SalesInvoiceLine(date(2026, 3, 1), "SI-1", "", "=HYPERLINK(x)", "", D(1), D(0), D(1), "")],
        date(2026, 3, 1), date(2026, 3, 31),
    )  # fmt: skip
    csv_text = ex.to_csv(r)
    assert "'=HYPERLINK(x)" in csv_text
