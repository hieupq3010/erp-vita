"""Endpoint Sổ quỹ: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import guest_guard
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


@frappe.whitelist()
@module_guard(M)
@map_errors
def book_list() -> list[dict[str, Any]]:
    return svc.book_list()


@frappe.whitelist()
@module_guard(M)
@map_errors
def book_entries(code: str, limit: int = 100) -> list[dict[str, Any]]:
    return svc.book_entries(code, int(limit))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def statement_parse(filename: str, content_base64: str) -> dict[str, Any]:
    return svc.statement_parse(filename, content_base64)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def statement_preview(
    book: str, rows: Any, mapping: Any, mode: str = "SPLIT", positive_is: str = "IN"
) -> dict[str, Any]:
    return svc.statement_preview(book, _json(rows), _json(mapping), mode, positive_is)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def statement_commit(
    book: str, rows: Any, mapping: Any, mode: str = "SPLIT", positive_is: str = "IN",
    file_name: str = "", file_hash: str = "",
) -> dict[str, Any]:  # fmt: skip
    return svc.statement_commit(
        book, _json(rows), _json(mapping), mode, positive_is, file_name, file_hash
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def statement_batches(book: str | None = None) -> list[dict[str, Any]]:
    return svc.statement_batches(book)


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
    return svc.payos_webhook(
        _json(guest_guard.read_guest_body(frappe.request).decode("utf-8", "replace")) or {}
    )


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def bank_webhook() -> dict[str, Any]:
    return svc.bank_webhook(
        guest_guard.read_guest_body(frappe.request),
        frappe.get_request_header("X-Hynozen-Signature"),
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def payos_create_link(
    grand_total: str, advance_paid: str, ref_doctype: str, ref_name: str, book: str = ""
) -> dict[str, Any]:
    return svc.payos_create_link(grand_total, advance_paid, ref_doctype, ref_name, book)


@frappe.whitelist()
@module_guard(M)
@map_errors
def payos_simulate_link(grand_total: str, advance_paid: str) -> dict[str, Any]:
    return svc.payos_simulate_link(grand_total, advance_paid)


@frappe.whitelist()
@module_guard(M)
@map_errors
def payos_link_status(name: str) -> dict[str, Any]:
    return svc.payos_link_status(name)
