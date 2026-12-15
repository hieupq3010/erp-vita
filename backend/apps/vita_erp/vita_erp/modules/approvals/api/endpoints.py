"""API duyệt: controller mỏng, quyết định ở domain/services.

Người gọi KHÔNG điều khiển nội dung phiếu: số tiền, cấp duyệt, SLA, chế độ đều lấy từ chứng từ và
cấu
hình (xem `approval_service.submit_for_ref`). Tham số thừa FE gửi lên (amount, levels, sla_hours,
mode) bị Frappe bỏ qua vì không có trong chữ ký.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import check, map_errors, module_guard, write_audit

from ..domain import ticket_types as tt
from ..services import approval_service as svc
from ..services import exception_service as exc_svc
from ..services import trip_service

MOD = "mod_approvals"


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def submit_for_approval(ref_doctype: str, ref_name: str) -> dict[str, Any]:
    """Gửi duyệt chứng từ có sẵn: `ref_doctype` thuộc danh sách cho phép (Vita Purchase Request,
    Vita
    Sales Quotation, Vita Leave Request, BUSINESS_TRIP), người gọi là chủ chứng từ (hoặc có quyền
    `submit` của module đó), chứng từ chưa có phiếu mở (409 ERR_DUPLICATE_APPROVAL)."""
    check(MOD, "create")
    if ref_doctype == tt.BUSINESS_TRIP:
        name = trip_service.submit_trip_from_ref(ref_name, frappe.session.user)
    else:
        name = svc.submit_for_ref(ref_doctype, ref_name, frappe.session.user)
    return {"name": name}


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def approve(name: str) -> dict[str, Any]:
    check(MOD, "approve")
    return svc.act(name, frappe.session.user, True)


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def reject(name: str, reason: str = "") -> dict[str, Any]:
    check(MOD, "approve")
    result = svc.act(name, frappe.session.user, False)
    text = " ".join((reason or "").split())[:200]
    if text:
        write_audit("Vita Approval Request", name, "reject_reason", {"reason": text})
    return result


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def my_queue() -> dict[str, Any]:
    check(MOD, "read")
    return {"items": svc.queue_for(frappe.session.user)}


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def create_delegation(
    delegate: str, valid_from: str, valid_to: str, reason: str = ""
) -> dict[str, Any]:
    check(MOD, "create")
    name = svc.create_delegation(frappe.session.user, delegate, valid_from, valid_to, reason)
    return {"name": name}


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def submit_business_trip(trip_from: str, trip_to: str) -> dict[str, Any]:
    """Tạo phiếu công tác BUSINESS_TRIP cho chính người gọi; cấp duyệt và SLA theo cấu hình."""
    check(MOD, "create")
    name = trip_service.submit_own_trip(
        frappe.session.user, date.fromisoformat(trip_from), date.fromisoformat(trip_to)
    )
    return {"name": name}


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def create_exception(
    exception_type: str, reference_doctype: str, reference_name: str, detail: str, reason: str
) -> dict[str, Any]:
    """Đề nghị duyệt ngoại lệ cho một chứng từ; gửi duyệt ngay, người đề nghị là người gọi."""
    return exc_svc.create(exception_type, reference_doctype, reference_name, detail, reason)


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def list_exceptions(scope: str = "mine") -> list[dict[str, Any]]:
    return exc_svc.list_requests(scope)


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def exception_status(reference_doctype: str, reference_name: str) -> dict[str, Any]:
    return exc_svc.status_of(reference_doctype, reference_name)
