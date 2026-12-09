"""Endpoint HĐĐT: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import einvoice_service as svc

M = "mod_einvoice"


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


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def adjust(name: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    return svc.adjust(name, payload_json, idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def replace(name: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    return svc.replace(name, payload_json, idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel(name: str, reason: str, cancel_date: str) -> dict[str, Any]:
    return svc.cancel(name, reason, cancel_date)


@frappe.whitelist()
@module_guard(M)
@map_errors
def lookup(name: str) -> dict[str, Any]:
    return svc.lookup(name)
