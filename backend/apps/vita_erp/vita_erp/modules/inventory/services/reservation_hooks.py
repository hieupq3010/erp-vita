"""doc_events của inventory: huỷ chứng từ thì trả 100% hàng đã giữ (module tắt: bỏ qua im lặng)."""

from __future__ import annotations

from typing import Any

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules

from . import reservation_service

MODULE = "mod_inventory"
CANCEL_REASON = "CANCELLED"


def on_document_cancel(doc: Any, method: str | None = None) -> None:
    """Hook on_cancel cho Sales Order và Vita Sales Quotation (khoá chứng từ = reserved_for)."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    reservation_service.release_reservation(str(doc.name), CANCEL_REASON)
