"""doc_events của tender_moq trên Batch: tính cờ đủ hồ sơ CO/CQ (module tắt: bỏ qua im lặng)."""

from __future__ import annotations

from typing import Any

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules

from ..domain.shelf_life_fefo import compliance_ready

MODULE = "mod_tender_moq"


def set_compliance_ready(doc: Any, method: str | None = None) -> None:
    """Hook validate cho Batch: custom_compliance_ready = 1 khi CO, CQ VERIFIED và có số đăng ký."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    ready = compliance_ready(
        str(doc.get("custom_co_status") or ""),
        str(doc.get("custom_cq_status") or ""),
        str(doc.get("custom_registration_number") or ""),
    )
    doc.custom_compliance_ready = 1 if ready else 0
