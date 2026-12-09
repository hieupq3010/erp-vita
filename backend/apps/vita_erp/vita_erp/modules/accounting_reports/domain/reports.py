# ruff: noqa: E501
"""Báo cáo kế toán: hàm thuần tính từ dòng dữ liệu truyền vào (Decimal), không I/O.

Mỗi báo cáo trả `Report(title, columns, rows, totals, note)`; dòng tổng hiển thị riêng (UI đặt trên cùng).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.invariants import assert_invariant

ZERO = Decimal(0)
OUTSTANDING_EPS = Decimal("0.5")
Cell = str | Decimal


@dataclass(frozen=True)
class Report:
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    totals: tuple[Cell, ...]
    note: str = ""


# --- Sổ quỹ / ngân hàng ------------------------------------------------------------------------


@dataclass(frozen=True)
class LedgerLine:
    day: date
    voucher: str
    description: str
    debit: Decimal  # thu (tăng quỹ)
    credit: Decimal  # chi (giảm quỹ)


def cash_book(title: str, lines: Sequence[LedgerLine], start: date, end: date) -> Report:
    """Tồn đầu kỳ = sum(debit - credit) trước `start`; tồn từng dòng = lũy kế."""
    if end < start:
        raise InvalidArgumentError("end before start")
    opening = sum((x.debit - x.credit for x in lines if x.day < start), ZERO)
    inside = sorted((x for x in lines if start <= x.day <= end), key=lambda x: (x.day, x.voucher))
    balance = opening
    rows: list[tuple[Cell, ...]] = []
    tin = tout = ZERO
    for x in inside:
        balance += x.debit - x.credit
        tin += x.debit
        tout += x.credit
        rows.append((x.day.isoformat(), x.voucher, x.description, x.debit, x.credit, balance))
    assert_invariant(balance == opening + tin - tout, "cash_book.running_balance")
    return Report(
        title, ("Ngày", "Chứng từ", "Diễn giải", "Thu", "Chi", "Tồn"), tuple(rows),
        ("Tồn đầu kỳ", "", "", tin, tout, balance), f"opening={opening}",
    )  # fmt: skip


# --- Công nợ phải thu --------------------------------------------------------------------------


@dataclass(frozen=True)
class OpenInvoice:
    customer: str
    doc: str
    invoice_date: date
    due_date: date | None
    outstanding: Decimal


BUCKETS = ("0-30", "31-60", "61-90", ">90")


def bucket_of(days_overdue: int) -> int:
    if days_overdue <= 30:
        return 0
    if days_overdue <= 60:
        return 1
    return 2 if days_overdue <= 90 else 3


def receivable(
    invoices: Sequence[OpenInvoice], deposits: dict[str, Decimal], as_of: date
) -> Report:
    """Tuổi nợ từ due_date (hoặc ngày HĐ). Trừ cọc chưa phân bổ của khách (FIFO theo ngày); chỉ lấy outstanding > 0,5."""
    per: dict[str, list[Decimal]] = {}
    remaining_dep = dict(deposits)
    for inv in sorted(invoices, key=lambda i: (i.customer, i.invoice_date, i.doc)):
        out = inv.outstanding
        dep = remaining_dep.get(inv.customer, ZERO)
        if dep > ZERO and out > ZERO:
            used = min(dep, out)
            out -= used
            remaining_dep[inv.customer] = dep - used
        if out <= OUTSTANDING_EPS:
            continue
        age = (as_of - (inv.due_date or inv.invoice_date)).days
        buckets = per.setdefault(inv.customer, [ZERO, ZERO, ZERO, ZERO])
        buckets[bucket_of(max(age, 0))] += out
    rows = tuple((c, *b, sum(b, ZERO)) for c, b in sorted(per.items()))
    cols = ("Khách hàng", *BUCKETS, "Tổng")
    totals = (
        "Tổng",
        *(sum((r[i + 1] for r in rows if isinstance(r[i + 1], Decimal)), ZERO) for i in range(5)),
    )  # type: ignore[arg-type]
    total_rows = sum((r[5] for r in rows if isinstance(r[5], Decimal)), ZERO)
    assert_invariant(totals[5] == total_rows, "receivable.totals")
    return Report("Công nợ phải thu", cols, rows, totals)


# --- Doanh thu - chi phí -----------------------------------------------------------------------


@dataclass(frozen=True)
class PnLLine:
    day: date
    kind: str  # REVENUE | EXPENSE
    category: str
    amount: Decimal


def revenue_expense(lines: Sequence[PnLLine], start: date, end: date) -> Report:
    inside = [x for x in lines if start <= x.day <= end]
    if any(x.kind not in ("REVENUE", "EXPENSE") or x.amount < ZERO for x in inside):
        raise InvalidArgumentError("bad P&L line")
    cats = sorted({(x.kind, x.category) for x in inside})
    rows: list[tuple[Cell, ...]] = []
    rev = exp = ZERO
    for kind, cat in cats:
        total = sum((x.amount for x in inside if x.kind == kind and x.category == cat), ZERO)
        rows.append((kind, cat, total))
        if kind == "REVENUE":
            rev += total
        else:
            exp += total
    profit = rev - exp
    assert_invariant(
        sum((r[2] for r in rows if r[0] == "REVENUE" and isinstance(r[2], Decimal)), ZERO) == rev,
        "pnl.revenue",
    )
    return Report(
        "Doanh thu - chi phí", ("Loại", "Nhóm", "Số tiền"), tuple(rows),
        ("Lợi nhuận", f"DT {rev} - CP {exp}", profit),
    )  # fmt: skip


# --- Dòng tiền ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class CashFlowLine:
    day: date
    category: str
    amount: Decimal  # dương = vào, âm = ra


def cash_flow(lines: Sequence[CashFlowLine], start: date, end: date) -> Report:
    """Theo tháng: đầu kỳ, vào, ra, ròng, cuối kỳ; cuối == đầu + vào - ra."""
    opening = sum((x.amount for x in lines if x.day < start), ZERO)
    inside = [x for x in lines if start <= x.day <= end]
    months = sorted({(x.day.year, x.day.month) for x in inside})
    rows: list[tuple[Cell, ...]] = []
    running = opening
    tin = tout = ZERO
    for y, m in months:
        part = [x.amount for x in inside if (x.day.year, x.day.month) == (y, m)]
        mi = sum((a for a in part if a > ZERO), ZERO)
        mo = -sum((a for a in part if a < ZERO), ZERO)
        start_bal = running
        running += mi - mo
        tin += mi
        tout += mo
        rows.append((f"{y}-{m:02d}", start_bal, mi, mo, mi - mo, running))
    assert_invariant(running == opening + tin - tout, "cash_flow.closing")
    return Report(
        "Dòng tiền", ("Tháng", "Đầu kỳ", "Vào", "Ra", "Ròng", "Cuối kỳ"), tuple(rows),
        ("Tổng", opening, tin, tout, tin - tout, running),
    )  # fmt: skip
