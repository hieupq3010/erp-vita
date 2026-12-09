"""Nhận kết quả phiếu duyệt cho Vita Sales Quotation (hook `vita_approval_handlers`)."""

from __future__ import annotations

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules

from . import quotation_service

MODULE = "mod_sales"


def on_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    if ref_doctype != quotation_service.DOCTYPE or status not in ("APPROVED", "REJECTED"):
        return
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    quotation_service.finalize_approval(ref_name, status == "APPROVED")
