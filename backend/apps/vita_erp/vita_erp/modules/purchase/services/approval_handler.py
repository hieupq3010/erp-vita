"""Nhận kết quả phiếu duyệt cho Vita Purchase Request (hook `vita_approval_handlers`)."""

from __future__ import annotations

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules, verify_approval_result

from ..domain import request as dom
from . import request_service

MODULE = "mod_purchase"


def on_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    """APPROVED/REJECTED -> finalize yêu cầu đang Pending Approval. Bỏ qua im lặng khi module tắt,
    khi không phải DocType này, khi huỷ (CANCELLED: chứng từ đã tự xử lý), khi phiếu không khớp
    chứng từ (xem
    `verify_approval_result`) hoặc đã xử lý rồi."""
    if ref_doctype != request_service.DOCTYPE or status not in ("APPROVED", "REJECTED"):
        return
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    if not verify_approval_result(ref_doctype, ref_name, status, request_name):
        return  # phiếu không phải phiếu duy nhất đã đăng ký của chứng từ này: không tin
    if frappe.db.get_value(request_service.DOCTYPE, ref_name, "status") != dom.PENDING_APPROVAL:
        return
    request_service.finalize(ref_name, status == "APPROVED")
