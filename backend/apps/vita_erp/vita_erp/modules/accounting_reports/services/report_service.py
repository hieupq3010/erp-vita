# ruff: noqa: E501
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


def build(name: str, company: str, start: str, end: str) -> rp.Report:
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
    raise InvalidArgumentError("unknown report")


def run(name: str, company: str, start: str, end: str) -> dict[str, Any]:
    check(M, "read")
    return _report_to_dict(build(name, company, start, end))


def export(name: str, company: str, start: str, end: str, fmt: str) -> dict[str, Any]:
    check(M, "export")
    r = build(name, company, start, end)
    if fmt == "csv":
        return {"filename": f"{name}.csv", "content": ex.to_csv(r), "encoding": "utf-8"}
    if fmt == "xlsx":
        return {
            "filename": f"{name}.xlsx",
            "content": base64.b64encode(ex.to_xlsx(r)).decode("ascii"),
            "encoding": "base64",
        }
    raise InvalidArgumentError("fmt must be csv|xlsx")
