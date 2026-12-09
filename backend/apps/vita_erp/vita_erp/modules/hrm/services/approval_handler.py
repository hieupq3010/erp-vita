"""Nhận kết quả phiếu duyệt cho Vita Leave Request (hook `vita_approval_handlers`)."""

from __future__ import annotations

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules

from . import leave_service
from .common import MODULE


def on_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    if ref_doctype != leave_service.REQUEST_DT or status not in ("APPROVED", "REJECTED"):
        return
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    leave_service.finalize_from_approval(ref_name, status == "APPROVED")
