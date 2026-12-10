"""Thêm action `comment` cho vị trí đang có `write` (cùng module, cùng phạm vi). Idempotent."""

from __future__ import annotations


def execute() -> None:
    import frappe  # type: ignore[import-not-found]

    from vita_erp.vita_core import frappe_api, matrix_admin

    rows = [
        matrix_admin.PositionRow(r.position, r.module_id, r.action, r.scopes or "")
        for r in frappe.get_all(
            frappe_api.MATRIX_DOCTYPE, fields=["position", "module_id", "action", "scopes"]
        )
    ]
    for g in matrix_admin.plan_comment_backfill(rows):
        frappe.get_doc(
            {
                "doctype": frappe_api.MATRIX_DOCTYPE,
                "position": g.position,
                "module_id": g.module,
                "action": "comment",
                "scopes": g.scopes_text,
            }
        ).insert(ignore_permissions=True)
    frappe_api.invalidate_matrix_cache()
