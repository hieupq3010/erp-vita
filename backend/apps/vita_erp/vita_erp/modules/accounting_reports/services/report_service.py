"""Nạp dữ liệu GL/hóa đơn rồi giao cho domain/reports (hàm thuần). Chỉ đọc, không ghi DB."""

from __future__ import annotations

import base64
from datetime import date
from decimal import Decimal as D
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check

from ..domain import export as ex
from ..domain import reports as rp

M = "mod_accounting_reports"
CASH_ACCOUNT_TYPE = {"cash_book": "Cash", "bank_book": "Bank"}


def _d(text: str) -> date:
    return date.fromisoformat(text)


def _report_to_dict(r: rp.Report) -> dict[str, Any]:
    def c(x: rp.Cell) -> str:
        return format(x, "f") if isinstance(x, D) else x

    return {
        "title": r.title, "columns": list(r.columns), "rows": [[c(x) for x in row] for row in r.rows],
        "totals": [c(x) for x in r.totals], "note": r.note,
    }  # fmt: skip


def build(name: str, company: str, start: str, end: str, group: str = "item") -> rp.Report:
    s, e = _d(start), _d(end)
    if name in CASH_ACCOUNT_TYPE:
        accounts = frappe.get_all(
            "Account",
            filters={"company": company, "account_type": CASH_ACCOUNT_TYPE[name], "is_group": 0},
            pluck="name",
        )
        gl = frappe.get_all(
            "GL Entry", filters={"company": company, "account": ["in", accounts], "is_cancelled": 0, "posting_date": ["<=", e]},
            fields=["posting_date", "voucher_no", "remarks", "debit", "credit"],
        )  # fmt: skip
        lines = [
            rp.LedgerLine(
                g.posting_date, g.voucher_no, g.remarks or "", D(str(g.debit)), D(str(g.credit))
            )
            for g in gl
        ]
        return rp.cash_book(
            "Sổ quỹ tiền mặt" if name == "cash_book" else "Sổ tiền gửi ngân hàng", lines, s, e
        )
    if name == "receivable":
        sis = frappe.get_all(
            "Sales Invoice", filters={"company": company, "docstatus": 1, "outstanding_amount": [">", 0]},
            fields=["customer", "name", "posting_date", "due_date", "outstanding_amount"],
        )  # fmt: skip
        invs = [
            rp.OpenInvoice(
                x.customer, x.name, x.posting_date, x.due_date, D(str(x.outstanding_amount))
            )
            for x in sis
        ]
        pes = frappe.get_all(
            "Payment Entry", filters={"company": company, "docstatus": 1, "payment_type": "Receive", "party_type": "Customer"},
            fields=["party", "unallocated_amount"],
        )  # fmt: skip
        deposits: dict[str, D] = {}
        for p in pes:
            deposits[p.party] = deposits.get(p.party, D(0)) + D(str(p.unallocated_amount or 0))
        return rp.receivable(invs, deposits, e)
    if name == "revenue_expense":
        accts = frappe.get_all(
            "Account", filters={"company": company, "root_type": ["in", ["Income", "Expense"]], "is_group": 0},
            fields=["name", "root_type"],
        )  # fmt: skip
        root = {a.name: a.root_type for a in accts}
        gl = frappe.get_all(
            "GL Entry", filters={"company": company, "is_cancelled": 0, "account": ["in", list(root)], "posting_date": ["between", [s, e]]},
            fields=["posting_date", "account", "debit", "credit"],
        )  # fmt: skip
        pnl = [
            rp.PnLLine(g.posting_date, "REVENUE", g.account, D(str(g.credit)) - D(str(g.debit)))
            if root[g.account] == "Income"
            else rp.PnLLine(
                g.posting_date, "EXPENSE", g.account, D(str(g.debit)) - D(str(g.credit))
            )
            for g in gl
        ]
        return rp.revenue_expense([x for x in pnl if x.amount >= 0], s, e)
    if name == "cash_flow":
        accounts = frappe.get_all(
            "Account",
            filters={"company": company, "account_type": ["in", ["Cash", "Bank"]], "is_group": 0},
            pluck="name",
        )
        gl = frappe.get_all(
            "GL Entry", filters={"company": company, "is_cancelled": 0, "account": ["in", accounts], "posting_date": ["<=", e]},
            fields=["posting_date", "voucher_type", "debit", "credit"],
        )  # fmt: skip
        return rp.cash_flow(
            [
                rp.CashFlowLine(g.posting_date, g.voucher_type, D(str(g.debit)) - D(str(g.credit)))
                for g in gl
            ],
            s,
            e,
        )
    if name == "payable":
        return _payable(company, e)
    if name == "sales_invoices":
        return _sales_invoices(company, s, e)
    if name == "sales_summary":
        return _sales_summary(company, s, e, group)
    if name == "stock_movement":
        return _stock_movement(company, s, e)
    raise InvalidArgumentError("unknown report")


def _dec(v: Any) -> D:
    return D(str(v if v is not None else 0))


def _payable(company: str, as_of: date) -> rp.Report:
    pis = frappe.get_all(
        "Purchase Invoice", filters={"company": company, "docstatus": 1, "posting_date": ["<=", as_of]},
        fields=["name", "supplier", "supplier_name", "grand_total", "outstanding_amount"],
    )  # fmt: skip
    return rp.payable(
        [
            rp.PurchaseInvoiceLine(
                x.supplier_name or x.supplier,
                x.name,
                _dec(x.grand_total),
                _dec(x.outstanding_amount),
            )
            for x in pis
        ],
        as_of,
    )


def _sales_invoice_rows(company: str, s: date, e: date) -> list[Any]:
    meta = frappe.get_meta("Sales Invoice")
    fields = [
        "name",
        "posting_date",
        "customer",
        "customer_name",
        "net_total",
        "total_taxes_and_charges",
        "grand_total",
        "is_return",
    ]
    if meta.has_field("source"):
        fields.append("source")
    return frappe.get_all(
        "Sales Invoice", filters={"company": company, "docstatus": 1, "posting_date": ["between", [s, e]]},
        fields=fields, order_by="posting_date asc, name asc",
    )  # fmt: skip


def _einvoices(names: list[str]) -> dict[str, Any]:
    if not names:
        return {}
    rows = frappe.get_all(
        "Vita E-Invoice", filters={"source_doc": ["in", names]},
        fields=["source_doc", "series", "number", "status", "customer_tax_code"], order_by="creation asc",
    )  # fmt: skip
    return {r.source_doc: r for r in rows}  # bản phát hành mới nhất thắng


def _sales_invoices(company: str, s: date, e: date) -> rp.Report:
    sis = _sales_invoice_rows(company, s, e)
    ein = _einvoices([x.name for x in sis])
    lines: list[rp.SalesInvoiceLine] = []
    for x in sis:
        ev = ein.get(x.name)
        lines.append(
            rp.SalesInvoiceLine(
                x.posting_date, x.name,
                f"{ev.series or ''} {ev.number or ''}".strip() if ev else "",
                x.customer_name or x.customer, (ev.customer_tax_code or "") if ev else "",
                _dec(x.net_total), _dec(x.total_taxes_and_charges), _dec(x.grand_total),
                (ev.status or "") if ev else "", bool(x.is_return),
            )
        )  # fmt: skip
    return rp.sales_invoices(lines, s, e)


def _sales_summary(company: str, s: date, e: date, group: str) -> rp.Report:
    if group not in rp.SUMMARY_GROUPS:
        raise InvalidArgumentError("group must be item|day|channel")
    sis = {x.name: x for x in _sales_invoice_rows(company, s, e)}
    items = (
        frappe.get_all(
            "Sales Invoice Item", filters={"parent": ["in", list(sis)]},
            fields=["parent", "item_code", "item_name", "qty", "net_amount", "amount"],
            parent_doctype="Sales Invoice", limit_page_length=0,
        )
        if sis
        else []
    )  # fmt: skip
    lines = [
        rp.SalesItemLine(
            sis[i.parent].posting_date, i.parent, (i.item_name or i.item_code or "").split(" 2013 ")[0],
            str(sis[i.parent].get("source") or ""), _dec(i.qty), _dec(i.net_amount), _dec(i.amount),
        )
        for i in items
    ]  # fmt: skip
    return rp.sales_summary(lines, s, e, group)


def _stock_movement(company: str, s: date, e: date) -> rp.Report:
    sle = frappe.get_all(
        "Stock Ledger Entry",
        filters={"company": company, "is_cancelled": 0, "posting_date": ["<=", e]},
        fields=["posting_date", "item_code", "warehouse", "actual_qty", "stock_value_difference"],
        limit_page_length=0,
    )  # fmt: skip
    codes = sorted({x.item_code for x in sle})
    names = (
        {i.name: i.item_name for i in frappe.get_all("Item", filters={"name": ["in", codes]}, fields=["name", "item_name"], limit_page_length=0)}
        if codes
        else {}
    )  # fmt: skip
    return rp.stock_movement(
        [
            rp.StockLedgerLine(
                x.posting_date, (names.get(x.item_code) or x.item_code).split(" 2013 ")[0],
                (x.warehouse or "").rsplit(" - ", 1)[0], _dec(x.actual_qty), _dec(x.stock_value_difference),
            )
            for x in sle
        ],
        s, e,
    )  # fmt: skip


def run(name: str, company: str, start: str, end: str, group: str = "item") -> dict[str, Any]:
    check(M, "read")
    return _report_to_dict(build(name, company, start, end, group))


def export(
    name: str, company: str, start: str, end: str, fmt: str, group: str = "item"
) -> dict[str, Any]:
    check(M, "export")
    r = build(name, company, start, end, group)
    if fmt == "csv":
        return {"filename": f"{name}.csv", "content": ex.to_csv(r), "encoding": "utf-8"}
    if fmt == "xlsx":
        return {
            "filename": f"{name}.xlsx",
            "content": base64.b64encode(ex.to_xlsx(r)).decode("ascii"),
            "encoding": "base64",
        }
    raise InvalidArgumentError("fmt must be csv|xlsx")
