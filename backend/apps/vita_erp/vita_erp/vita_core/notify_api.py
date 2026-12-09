# pyright: basic
"""API thông báo trong ứng dụng: chỉ đọc/đánh dấu thông báo của chính người dùng."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api
from .errors import PermissionDeniedError
from .notify import DOCTYPE


def _need_user() -> str:
    if frappe.session.user == "Guest":
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("Cần đăng nhập")
    return str(frappe.session.user)


@frappe.whitelist()
@frappe_api.map_errors
def my_notifications(limit: int = 30) -> dict[str, Any]:
    """Thông báo của chính người dùng (mới nhất trước) và số chưa đọc."""
    user = _need_user()
    rows = frappe.get_all(
        DOCTYPE,
        filters={"notify_user": user},
        fields=["name", "kind", "title", "body", "route", "is_read", "creation"],
        order_by="creation desc",
        limit_page_length=max(1, min(int(limit), 100)),
    )
    items = [
        {
            "name": r["name"],
            "kind": r["kind"],
            "title": r["title"],
            "body": r.get("body") or "",
            "route": r.get("route") or "",
            "is_read": bool(r.get("is_read")),
            "at": str(r.get("creation") or ""),
        }
        for r in rows
    ]
    return {"items": items, "unread": sum(1 for i in items if not i["is_read"])}


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def mark_read(names: Any = None) -> dict[str, Any]:
    """Đánh dấu đã đọc danh sách tên của chính mình, hoặc tất cả khi bỏ trống."""
    user = _need_user()
    wanted = frappe.parse_json(names) if isinstance(names, str) and names.strip() else names
    pick = set(wanted) if wanted else None
    rows = frappe.get_all(
        DOCTYPE, filters={"notify_user": user, "is_read": 0}, fields=["name"], limit_page_length=500
    )
    chosen = [r["name"] for r in rows if pick is None or r["name"] in pick]
    for n in chosen:
        frappe.db.set_value(DOCTYPE, n, "is_read", 1)
    return {"marked": len(chosen)}
