"""Endpoint HĐĐT: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import einvoice_service as svc

M = "mod_einvoice"


def _json(v: Any) -> Any:
    return frappe.parse_json(v) if isinstance(v, str) else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_payload(lines: Any, grand_total: str) -> dict[str, Any]:
    parsed = frappe.parse_json(lines) if isinstance(lines, str) else lines
    return svc.simulate_payload(parsed, grand_total)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_draft(source_doc: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    return svc.create_draft(source_doc, payload_json, idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def issue(name: str) -> dict[str, Any]:
    return svc.issue(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def preview_document(customer: Any, lines: Any) -> dict[str, Any]:
    return svc.preview_document(_json(customer), _json(lines))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_invoice(
    source_doc: str, customer: Any, lines: Any, idempotency_key: str, issue_now: Any = 0
) -> dict[str, Any]:
    return svc.create_invoice(
        source_doc, _json(customer), _json(lines), idempotency_key, bool(int(issue_now or 0))
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def adjust(
    name: str, kind: str, reason: str, customer: Any, lines: Any, idempotency_key: str
) -> dict[str, Any]:
    return svc.adjust(name, kind, reason, _json(customer), _json(lines), idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def replace(
    name: str, reason: str, customer: Any, lines: Any, idempotency_key: str
) -> dict[str, Any]:
    return svc.replace(name, reason, _json(customer), _json(lines), idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel(name: str, reason: str, cancel_date: str, agreement_no: str) -> dict[str, Any]:
    return svc.cancel(name, reason, cancel_date, agreement_no)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def resend_tax(name: str) -> dict[str, Any]:
    return svc.resend_tax(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def lookup(name: str) -> dict[str, Any]:
    return svc.lookup(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_invoices(status: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    return svc.list_invoices(status, q)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_invoice(name: str) -> dict[str, Any]:
    return svc.get_invoice(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def render(name: str, fmt: str = "pdf") -> dict[str, Any]:
    """Bản thể hiện PDF/XML (base64) sinh offline qua provider dry-run."""
    return svc.render(name, fmt)
