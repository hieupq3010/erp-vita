"""doc_events của tender_kanban trên "Vita Tender Package": giữ `status` (10) và `giai_doan` (6 cột) khớp nhau ở MỌI đường sửa
(kéo thả, form, REST, nhập liệu). Module tắt: bỏ qua im lặng (hook tự kiểm cờ)."""

from __future__ import annotations

from typing import Any

from vita_erp.vita_core import registry
from vita_erp.vita_core.frappe_api import requested_modules

from ..domain import kanban as kb

MODULE = "mod_tender_kanban"


def reconcile_stage(doc: Any, method: str | None = None) -> None:
    """Hook validate: giai_doan rỗng -> suy từ status; cặp lệch -> status đi theo giai_doan; sang Thắng/Thua thiếu status kết quả -> lỗi 409."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    status = str(doc.get("status") or "")
    if not status:
        return
    plan = kb.reconcile(status, str(doc.get("giai_doan") or ""))
    doc.status = plan.status
    doc.giai_doan = plan.giai_doan
