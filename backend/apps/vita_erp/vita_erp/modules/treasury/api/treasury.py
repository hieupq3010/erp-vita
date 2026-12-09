"""Endpoint Sổ quỹ: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import treasury_service as svc

M = "mod_treasury"


def _json(v: Any) -> Any:
    return frappe.parse_json(v) if isinstance(v, str) else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def book_summary(code: str) -> dict[str, Any]:
    return svc.book_summary(code)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_entry(book: str, direction: str, amount: str) -> dict[str, Any]:
    return svc.simulate_entry(book, direction, amount)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def record_entry(
    book: str, direction: str, amount: str, kind: str, ref: str, idempotency_key: str
) -> dict[str, Any]:
    return svc.record_entry(book, direction, amount, kind, ref, idempotency_key)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def void_entry(book: str, entry: str, reason: str) -> dict[str, Any]:
    return svc.void_entry(book, entry, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def import_preview(kind: str, rows: Any) -> dict[str, Any]:
    return svc.import_preview(kind, _json(rows))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def import_commit(book: str, kind: str, rows: Any) -> dict[str, Any]:
    return svc.import_commit(book, kind, _json(rows))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def shift_open(warehouse: str, opening_cash: str) -> dict[str, Any]:
    return svc.shift_open(warehouse, opening_cash)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def shift_close(name: str, counted_cash: str) -> dict[str, Any]:
    return svc.shift_close(name, counted_cash)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def shift_approve_variance(name: str, reason: str) -> dict[str, Any]:
    return svc.shift_approve_variance(name, reason)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def payos_webhook() -> dict[str, Any]:
    """Công khai nhưng bắt buộc chữ ký HMAC hợp lệ (sai -> 400, không ghi gì)."""
    return svc.payos_webhook(_json(frappe.request.get_data(as_text=True)) or {})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def bank_webhook() -> dict[str, Any]:
    return svc.bank_webhook(
        frappe.request.get_data(), frappe.get_request_header("X-Hynozen-Signature")
    )
