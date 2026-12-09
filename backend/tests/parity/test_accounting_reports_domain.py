from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.accounting_reports.domain import export as ex
from vita_erp.modules.accounting_reports.domain import reports as rp
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
BASE = date(2026, 1, 1)


def test_cash_book_opening_and_running() -> None:
    lines = [
        rp.LedgerLine(date(2025, 12, 30), "V0", "cũ", D(1000), D(0)),
        rp.LedgerLine(date(2026, 1, 2), "V1", "thu", D(500), D(0)),
        rp.LedgerLine(date(2026, 1, 3), "V2", "chi", D(0), D(200)),
        rp.LedgerLine(date(2026, 2, 3), "V3", "ngoài kỳ", D(9), D(0)),
    ]
    r = rp.cash_book("Sổ quỹ", lines, date(2026, 1, 1), date(2026, 1, 31))
    assert r.note == "opening=1000"
    assert [row[5] for row in r.rows] == [D(1500), D(1300)]
    assert r.totals[-1] == D(1300)
    with pytest.raises(InvalidArgumentError):
        rp.cash_book("x", lines, date(2026, 2, 1), date(2026, 1, 1))


@settings(max_examples=100, deadline=None)
@given(
    data=st.lists(
        st.tuples(st.integers(-30, 60), st.integers(0, 10**6), st.integers(0, 10**6)), max_size=40
    )
)
def test_cash_book_closing_property(data: list[tuple[int, int, int]]) -> None:
    lines = [
        rp.LedgerLine(BASE + timedelta(days=d), f"V{i}", "", D(a), D(b))
        for i, (d, a, b) in enumerate(data)
    ]
    start, end = BASE, BASE + timedelta(days=30)
    r = rp.cash_book("s", lines, start, end)
    opening = sum((x.debit - x.credit for x in lines if x.day < start), D(0))
    closing = sum((x.debit - x.credit for x in lines if x.day <= end), D(0))
    assert r.totals[-1] == closing and opening + r.totals[3] - r.totals[4] == closing  # type: ignore[operator]


def test_receivable_aging_and_deposit() -> None:
    asof = date(2026, 6, 30)
    invs = [
        rp.OpenInvoice("A", "I1", date(2026, 6, 1), date(2026, 6, 20), D(1000)),  # 10 ngày
        rp.OpenInvoice("A", "I2", date(2026, 3, 1), date(2026, 4, 1), D(500)),  # 90 ngày
        rp.OpenInvoice("B", "I3", date(2025, 1, 1), None, D(300)),  # > 90
        rp.OpenInvoice("C", "I4", date(2026, 6, 1), None, D("0.4")),  # <= 0,5: bỏ
    ]
    r = rp.receivable(invs, {"A": D(1200)}, asof)  # cọc 1200 trừ I2 (cũ nhất) 500 rồi I1 700
    rows = {row[0]: row for row in r.rows}
    assert "C" not in rows
    assert rows["A"][1] == D(300) and rows["A"][5] == D(300)
    assert rows["B"][4] == D(300)
    assert r.totals[5] == D(600)


def test_revenue_expense_and_cash_flow() -> None:
    pnl = [
        rp.PnLLine(date(2026, 1, 5), "REVENUE", "Bán hàng", D(1000)),
        rp.PnLLine(date(2026, 1, 6), "EXPENSE", "Lương", D(400)),
        rp.PnLLine(date(2026, 3, 1), "REVENUE", "ngoài kỳ", D(5)),
    ]
    r = rp.revenue_expense(pnl, date(2026, 1, 1), date(2026, 1, 31))
    assert r.totals[-1] == D(600)
    with pytest.raises(InvalidArgumentError):
        rp.revenue_expense([rp.PnLLine(BASE, "OTHER", "x", D(1))], BASE, BASE)
    cf = [
        rp.CashFlowLine(date(2025, 12, 1), "x", D(100)),
        rp.CashFlowLine(date(2026, 1, 5), "in", D(50)),
        rp.CashFlowLine(date(2026, 1, 9), "out", D(-20)),
        rp.CashFlowLine(date(2026, 2, 9), "out", D(-10)),
    ]
    out = rp.cash_flow(cf, date(2026, 1, 1), date(2026, 2, 28))
    assert [row[5] for row in out.rows] == [D(130), D(120)]
    assert out.totals[5] == D(120)


def test_export_csv_xlsx_and_formula_injection() -> None:
    r = rp.Report(
        "t",
        ("Tên", "Số"),
        (("=cmd|' /C calc'!A0", D("1500000.50")), ("Bình thường", D(-3))),
        ("Tổng", D("1500000.50")),
    )
    text = ex.to_csv(r)
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["Tên", "Số"] and rows[1][0] == "Tổng"  # dòng tổng trên cùng
    assert rows[2][0].startswith("'=") and rows[2][1] == "1500000.50" and rows[3][1] == "-3"
    blob = ex.to_xlsx(r)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert "xl/worksheets/sheet1.xml" in z.namelist()
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "<v>1500000.50</v>" in sheet and "&apos;" not in sheet and "'=cmd" in sheet
