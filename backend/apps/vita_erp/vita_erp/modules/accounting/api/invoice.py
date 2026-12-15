"""API mỏng cho mod_accounting."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.accounting.services import invoice_service as svc
from vita_erp.vita_core.frappe_api import check, map_errors, module_guard


@frappe.whitelist()
@module_guard("mod_accounting")
@map_errors
def simulate_invoice(lines_json: str, tax_inclusive: int = 0) -> dict[str, str]:
    check("mod_accounting", "read")
    t = svc.simulate(lines_json, bool(int(tax_inclusive)))
    return {"net": str(t.net), "tax": str(t.tax), "total": str(t.total)}


@frappe.whitelist(methods=["POST"])
@module_guard("mod_accounting")
@map_errors
def create_invoice_draft(customer: str, lines_json: str, tax_inclusive: int = 0) -> dict[str, str]:
    check("mod_accounting", "create")
    return {"name": svc.create_draft(customer, lines_json, bool(int(tax_inclusive)))}


@frappe.whitelist()
@module_guard("mod_accounting")
@map_errors
def simulate_payment(outstanding: list[list[str]], payment: str) -> dict[str, Any]:
    check("mod_accounting", "read")
    return svc.simulate_payment([(r[0], r[1]) for r in outstanding], payment)
