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


# --- Công nợ phải trả --------------------------------------------------------------------------


@dataclass(frozen=True)
class PurchaseInvoiceLine:
    supplier: str
    doc: str
    total: Decimal
    outstanding: Decimal


def payable(invoices: Sequence[PurchaseInvoiceLine], as_of: date) -> Report:
    """Theo nhà cung cấp: số HĐ, tổng mua, đã trả = tổng - còn nợ, còn phải trả; sắp theo còn nợ giảm dần. Hóa đơn trả hàng (số âm) được cộng bù."""
    per: dict[str, list[Decimal]] = {}
    for x in invoices:
        g = per.setdefault(x.supplier, [ZERO, ZERO, ZERO])
        g[0] += 1
        g[1] += x.total
        g[2] += x.outstanding
    rows = tuple(
        (s, g[0], g[1], g[1] - g[2], g[2])
        for s, g in sorted(per.items(), key=lambda kv: (-kv[1][2], kv[0]))
    )
    totals: tuple[Cell, ...] = (
        "Tổng",
        *(sum((r[i] for r in rows if isinstance(r[i], Decimal)), ZERO) for i in range(1, 5)),
    )
    assert_invariant(totals[2] - totals[3] == totals[4], "payable.total_paid_outstanding")  # type: ignore[operator]
    return Report(
        "Công nợ phải trả", ("Nhà cung cấp", "Số HĐ", "Tổng mua", "Đã trả", "Còn phải trả"), rows,
        totals, f"Đến ngày {as_of.isoformat()}",
    )  # fmt: skip


# --- Bảng kê hóa đơn bán ra --------------------------------------------------------------------


@dataclass(frozen=True)
class SalesInvoiceLine:
    day: date
    doc: str
    einvoice: str  # "ký hiệu số HĐĐT" hoặc rỗng
    buyer: str
    tax_id: str
    net: Decimal
    vat: Decimal
    total: Decimal
    einvoice_status: str  # rỗng = chưa xuất
    is_return: bool = False


def sales_invoices(lines: Sequence[SalesInvoiceLine], start: date, end: date) -> Report:
    """Bảng kê theo ngày/số HĐ; hóa đơn trả hàng mang số âm (do dữ liệu nguồn); dòng tổng = tổng các dòng."""
    if end < start:
        raise InvalidArgumentError("end before start")
    inside = sorted((x for x in lines if start <= x.day <= end), key=lambda x: (x.day, x.doc))
    rows: list[tuple[Cell, ...]] = []
    for x in inside:
        status = ("Trả hàng · " if x.is_return else "") + (x.einvoice_status or "Chưa xuất")
        rows.append(
            (x.day.isoformat(), x.doc, x.einvoice, x.buyer, x.tax_id, x.net, x.vat, x.total, status)
        )
    tn = sum((x.net for x in inside), ZERO)
    tv = sum((x.vat for x in inside), ZERO)
    tt = sum((x.total for x in inside), ZERO)
    assert_invariant(
        tt == sum((r[7] for r in rows if isinstance(r[7], Decimal)), ZERO),
        "sales_invoices.totals_match_rows",
    )
    return Report(
        "Bảng kê hóa đơn bán ra",
        ("Ngày", "Hóa đơn", "Ký hiệu · số HĐĐT", "Người mua", "MST", "Tiền hàng", "Thuế GTGT", "Tổng", "HĐĐT"),
        tuple(rows), ("Tổng", "", "", "", "", tn, tv, tt, ""), f"{len(inside)} hóa đơn",
    )  # fmt: skip


# --- Doanh thu bán hàng ------------------------------------------------------------------------

SUMMARY_GROUPS = ("item", "day", "channel")
_GROUP_LABEL = {"item": "Sản phẩm", "day": "Ngày", "channel": "Nguồn / kênh"}


@dataclass(frozen=True)
class SalesItemLine:
    day: date
    doc: str
    item: str
    channel: str
    qty: Decimal
    net: Decimal  # chưa thuế
    amount: Decimal  # gồm thuế


def sales_summary(
    lines: Sequence[SalesItemLine], start: date, end: date, group: str = "item"
) -> Report:
    """Gộp theo sản phẩm | ngày | kênh: số HĐ (distinct), SL, doanh thu chưa thuế, thuế = gồm thuế - chưa thuế, gồm thuế."""
    if group not in SUMMARY_GROUPS:
        raise InvalidArgumentError("group must be item|day|channel")
    if end < start:
        raise InvalidArgumentError("end before start")
    inside = [x for x in lines if start <= x.day <= end]

    def key(x: SalesItemLine) -> str:
        if group == "day":
            return x.day.isoformat()
        return (x.channel or "(không ghi)") if group == "channel" else x.item

    docs: dict[str, set[str]] = {}
    acc: dict[str, list[Decimal]] = {}
    for x in inside:
        k = key(x)
        docs.setdefault(k, set()).add(x.doc)
        g = acc.setdefault(k, [ZERO, ZERO, ZERO])
        g[0] += x.qty
        g[1] += x.net
        g[2] += x.amount
    ordered = sorted(acc.items(), key=lambda kv: kv[0] if group == "day" else (-kv[1][2], kv[0]))
    rows = tuple((k, Decimal(len(docs[k])), g[0], g[1], g[2] - g[1], g[2]) for k, g in ordered)
    totals: tuple[Cell, ...] = (
        "Tổng",
        Decimal(len({x.doc for x in inside})),
        *(sum((r[i] for r in rows if isinstance(r[i], Decimal)), ZERO) for i in range(2, 6)),
    )
    assert_invariant(totals[3] + totals[4] == totals[5], "sales_summary.net_vat_total")  # type: ignore[operator]
    return Report(
        "Doanh thu bán hàng",
        (_GROUP_LABEL[group], "Số hóa đơn", "Số lượng", "Doanh thu chưa thuế", "Thuế", "Doanh thu gồm thuế"),
        rows, totals, "Theo hóa đơn bán hàng đã ghi sổ (gồm hóa đơn trả hàng, số âm)",
    )  # fmt: skip


# --- Nhập - xuất - tồn -------------------------------------------------------------------------


@dataclass(frozen=True)
class StockLedgerLine:
    day: date
    item: str
    warehouse: str
    qty: Decimal  # dương nhập, âm xuất
    value_diff: Decimal


def stock_movement(lines: Sequence[StockLedgerLine], start: date, end: date) -> Report:
    """Theo (mặt hàng, kho): tồn đầu = tổng trước `start`; nhập/xuất trong kỳ; tồn cuối = đầu + nhập - xuất; giá trị tồn đến hết `end`."""
    if end < start:
        raise InvalidArgumentError("end before start")
    acc: dict[tuple[str, str], list[Decimal]] = {}
    for x in lines:
        if x.day > end:
            continue
        g = acc.setdefault((x.item, x.warehouse), [ZERO, ZERO, ZERO, ZERO])
        if x.day < start:
            g[0] += x.qty
        elif x.qty > ZERO:
            g[1] += x.qty
        else:
            g[2] += -x.qty
        g[3] += x.value_diff
    rows: list[tuple[Cell, ...]] = []
    for (item, wh), g in sorted(acc.items()):
        if g[0] == ZERO and g[1] == ZERO and g[2] == ZERO:
            continue
        rows.append((item, wh, g[0], g[1], g[2], g[0] + g[1] - g[2], g[3]))
    totals: tuple[Cell, ...] = (
        "Tổng", "",
        *(sum((r[i] for r in rows if isinstance(r[i], Decimal)), ZERO) for i in range(2, 7)),
    )  # fmt: skip
    assert_invariant(totals[2] + totals[3] - totals[4] == totals[5], "stock_movement.closing")  # type: ignore[operator]
    return Report(
        "Nhập - xuất - tồn",
        ("Mặt hàng", "Kho", "Tồn đầu", "Nhập", "Xuất", "Tồn cuối", "Giá trị tồn"),
        tuple(rows), totals, "Số lượng theo đơn vị tồn kho",
    )  # fmt: skip
