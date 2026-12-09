"""API yêu cầu mua hàng: controller mỏng."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, module_guard

from ..services import request_service as svc

MOD = "mod_purchase"


@frappe.whitelist()
@module_guard(MOD)
def create_request(title: str, supplier: str, lines_json: str) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create(title, supplier, lines_json)


@frappe.whitelist()
@module_guard(MOD)
def submit_request(name: str) -> dict[str, Any]:
    check(MOD, "submit")
    return svc.submit(name, frappe.session.user)


@frappe.whitelist()
@module_guard(MOD)
def reopen_request(name: str) -> dict[str, Any]:
    check(MOD, "write")
    return svc.reopen(name)


@frappe.whitelist()
@module_guard(MOD)
def create_po(name: str, po_reference: str = "") -> dict[str, Any]:
    # Tạo PO từ yêu cầu đã duyệt là cập nhật chứng từ: quyền `write` (không có action riêng)
    check(MOD, "write")
    return svc.create_po(name, po_reference)


@frappe.whitelist()
@module_guard(MOD)
def mark_received(name: str, qty: str | None = None) -> dict[str, Any]:
    check(MOD, "write")
    return svc.mark_received(name, qty)


@frappe.whitelist()
@module_guard(MOD)
def cancel_request(name: str, reason: str = "") -> dict[str, Any]:
    check(MOD, "cancel")
    return svc.cancel(name, reason)
