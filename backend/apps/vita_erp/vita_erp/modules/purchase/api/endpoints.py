"""API yêu cầu mua hàng: controller mỏng. Mọi endpoint nhận tên chứng từ đều nạp chứng từ từ DB và
kiểm quyền theo phạm vi của CHÍNH chứng từ đó (chặn IDOR: đoán tên chứng từ của người khác)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, map_errors, module_guard, record_of

from ..services import request_service as svc

MOD = "mod_purchase"


def _check(action: str, name: str) -> None:
    check(MOD, action, record_of(svc.DOCTYPE, name))


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def create_request(title: str, supplier: str, lines_json: str) -> dict[str, Any]:
    check(MOD, "create")
    return svc.create(title, supplier, lines_json)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def submit_request(name: str) -> dict[str, Any]:
    _check("submit", name)
    return svc.submit(name, frappe.session.user)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def reopen_request(name: str) -> dict[str, Any]:
    _check("write", name)
    return svc.reopen(name)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def create_po(name: str, po_reference: str = "") -> dict[str, Any]:
    # Tạo PO từ yêu cầu đã duyệt là cập nhật chứng từ: quyền `write` (không có action riêng)
    _check("write", name)
    return svc.create_po(name, po_reference)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def mark_received(name: str, qty: str | None = None) -> dict[str, Any]:
    _check("write", name)
    return svc.mark_received(name, qty)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def cancel_request(name: str, reason: str = "") -> dict[str, Any]:
    _check("cancel", name)
    return svc.cancel(name, reason)
