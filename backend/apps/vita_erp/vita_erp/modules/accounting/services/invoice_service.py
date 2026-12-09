"""Hoá đơn nháp + đối chiếu công nợ trên ORM Frappe; số học nằm ở domain.invoicing."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.accounting.domain.invoicing import (
    Line,
    Totals,
    allocate_payment,
    document_totals,
)


def parse_lines(lines_json: str) -> list[Line]:
    rows: list[dict[str, Any]] = json.loads(lines_json or "[]")
    return [
        Line(
            qty=Decimal(str(r["qty"])),
            unit_price=Decimal(str(r["unit_price"])),
            discount_percent=Decimal(str(r.get("discount_percent", 0))),
            tax_percent=Decimal(str(r.get("tax_percent", 0))),
        )
        for r in rows
    ]


def simulate(lines_json: str, tax_inclusive: bool) -> Totals:
    """Không ghi DB."""
    return document_totals(parse_lines(lines_json), tax_inclusive)


def create_draft(customer: str, lines_json: str, tax_inclusive: bool) -> str:
    t = simulate(lines_json, tax_inclusive)
    doc = frappe.new_doc("Vita Invoice Draft")
    doc.update(
        {
            "customer": customer,
            "tax_inclusive": int(tax_inclusive),
            "net": float(t.net),
            "tax": float(t.tax),
            "total": float(t.total),
            "lines_json": lines_json,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api
    return str(doc.name)


def simulate_payment(outstanding: list[tuple[str, str]], payment: str) -> dict[str, Any]:
    out, left = allocate_payment([(i, Decimal(a)) for i, a in outstanding], Decimal(payment))
    return {
        "allocations": [{"invoice": i, "amount": str(a)} for i, a in out],
        "unapplied": str(left),
    }
