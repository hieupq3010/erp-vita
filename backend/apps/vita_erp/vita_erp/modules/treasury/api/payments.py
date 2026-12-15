"""Endpoint phiếu chi, đối chiếu phiếu thu và webhook SePay/Casso.

guard module -> map_errors -> service (service tự `check` quyền; webhook công khai tự xác thực khóa).
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import bank_hooks_service as bhs
from ..services import guest_guard
from ..services import payments_service as svc

M = "mod_treasury"


@frappe.whitelist()
@module_guard(M)
@map_errors
def voucher_options() -> dict[str, Any]:
    return svc.voucher_options()


@frappe.whitelist()
@module_guard(M)
@map_errors
def voucher_list(status: str = "") -> dict[str, Any]:
    return svc.voucher_list(status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def voucher_create(
    book: str, payee: str, amount: str, purpose: str = "", category: str = "",
    ship_reimbursed: Any = False, idempotency_key: str = "",
) -> dict[str, Any]:  # fmt: skip
    return svc.voucher_create(
        book, payee, amount, purpose, category, ship_reimbursed, idempotency_key
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def voucher_submit(name: str) -> dict[str, Any]:
    return svc.voucher_submit(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def voucher_decide(name: str, approve: Any, note: str = "") -> dict[str, Any]:
    return svc.voucher_decide(name, approve, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def voucher_cancel(name: str) -> dict[str, Any]:
    return svc.voucher_cancel(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def receipt_list(book: str = "", status: str = "") -> dict[str, Any]:
    return svc.receipt_list(book, status)


@frappe.whitelist()
@module_guard(M)
@map_errors
def receipt_candidates(entry: str) -> list[dict[str, Any]]:
    return svc.receipt_candidates(entry)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receipt_allocate(entry: str, ref_doctype: str, ref_name: str, amount: str) -> dict[str, Any]:
    return svc.receipt_allocate(entry, ref_doctype, ref_name, amount)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receipt_update_allocation(name: str, amount: str) -> dict[str, Any]:
    return svc.receipt_update_allocation(name, amount)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receipt_unallocate(name: str) -> dict[str, Any]:
    return svc.receipt_unallocate(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receipt_hold_remainder(entry: str, residual_status: str, note: str = "") -> dict[str, Any]:
    return svc.receipt_hold_remainder(entry, residual_status, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receipt_release_remainder(entry: str) -> dict[str, Any]:
    return svc.receipt_release_remainder(entry)


@frappe.whitelist()
@module_guard(M)
@map_errors
def bank_event_list(limit: int = 100) -> list[dict[str, Any]]:
    return svc.bank_event_list(int(limit))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def sepay_webhook() -> dict[str, Any]:
    """Công khai nhưng bắt buộc `Authorization: Apikey <khóa>` hợp lệ (sai -> 400, không ghi gì)."""
    return bhs.sepay_webhook(
        guest_guard.read_guest_body(frappe.request), frappe.get_request_header("Authorization")
    )


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def casso_webhook() -> dict[str, Any]:
    return bhs.casso_webhook(
        guest_guard.read_guest_body(frappe.request),
        frappe.get_request_header("X-Casso-Signature"),
        frappe.get_request_header("secure-token"),
    )
