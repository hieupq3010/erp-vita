"""Endpoint Control Tower, Hợp đồng thầu và Đơn gọi hàng chi tiết (G072)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import calloff_service, contract_service, dashboard_service
from ..services.errors import map_errors

M = "mod_tender_moq"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def overview() -> dict[str, Any]:
    return dashboard_service.overview()


@frappe.whitelist()
@module_guard(M)
@map_errors
def ai_briefing() -> dict[str, Any]:
    return dashboard_service.ai_briefing()


@frappe.whitelist()
@module_guard(M)
@map_errors
def contract_list() -> dict[str, Any]:
    return contract_service.list_contracts()


@frappe.whitelist()
@module_guard(M)
@map_errors
def contract_detail(tender: str) -> dict[str, Any]:
    return contract_service.detail(tender)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_terms(tender: str, fields: Any) -> dict[str, Any]:
    return contract_service.update_terms(tender, _j(fields, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def ai_extract_contract(tender: str, text: str = "") -> dict[str, Any]:
    return contract_service.ai_extract(tender, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def apply_terms(tender: str, terms: Any) -> dict[str, Any]:
    return contract_service.apply_terms(tender, _j(terms, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_document(
    tender: str,
    doc_type: str,
    title: str,
    ref_no: str = "",
    issued_on: str = "",
    expires_on: str = "",
    status: str = "PENDING",
) -> dict[str, Any]:
    return contract_service.add_document(
        tender, doc_type, title, ref_no, issued_on, expires_on, status
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_document_status(name: str, status: str) -> dict[str, Any]:
    return contract_service.set_document_status(name, status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def record_delivery(
    tender: str,
    call_off: str,
    qty: Any,
    amount: Any,
    invoice_no: str = "",
    due_date: str = "",
    delivered_on: str = "",
) -> dict[str, Any]:
    return contract_service.record_delivery(
        tender, call_off, qty, amount, invoice_no, due_date, delivered_on
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def record_payment(delivery: str, amount: Any) -> dict[str, Any]:
    return contract_service.record_payment(delivery, amount)


@frappe.whitelist()
@module_guard(M)
@map_errors
def call_off_detail(call_off: str) -> dict[str, Any]:
    return calloff_service.detail(call_off)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_allocation(call_off: str) -> dict[str, Any]:
    return calloff_service.confirm_allocation(call_off, 1)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def confirm_allocation(call_off: str) -> dict[str, Any]:
    return calloff_service.confirm_allocation(call_off, 0)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def ai_parse_dispatch(call_off: str, text: str = "") -> dict[str, Any]:
    return calloff_service.ai_parse_dispatch(call_off, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def replace_lines(
    call_off: str,
    lines: Any,
    dispatch_text: str = "",
    hospital_doc_ref: str = "",
    delivery_date: str = "",
) -> dict[str, Any]:
    return calloff_service.replace_lines(
        call_off, _j(lines, []), dispatch_text, hospital_doc_ref, delivery_date
    )
