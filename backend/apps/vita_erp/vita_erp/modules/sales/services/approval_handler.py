"""Nhận kết quả phiếu duyệt cho Vita Sales Quotation (hook `vita_approval_handlers`)."""

from __future__ import annotations

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules, verify_approval_result

from . import quotation_service

MODULE = "mod_sales"


def on_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    if ref_doctype != quotation_service.DOCTYPE or status not in ("APPROVED", "REJECTED"):
        return
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    if not verify_approval_result(ref_doctype, ref_name, status, request_name):
        return  # phiếu không phải phiếu duy nhất đã đăng ký của chứng từ này: không tin
    quotation_service.finalize_approval(ref_name, status == "APPROVED")
