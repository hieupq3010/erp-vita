# pyright: basic
"""Trung tâm thông báo: cổng duy nhất để module báo sự kiện cho người dùng.

Không đẩy ra ngoài (Web Push cần khoá VAPID): chỉ lưu thông báo trong ứng dụng, chuông đọc từ đây.
Idempotent theo `dedupe_key`: cùng một sự kiện không tạo hai thông báo cho cùng người dùng.
"""

from __future__ import annotations

from collections.abc import Iterable

import frappe  # type: ignore[import-not-found]

from .notify_logic import clean
from .push import notify_push

DOCTYPE = "Vita Notification"


def notify(
    users: Iterable[str],
    kind: str,
    title: str,
    body: str = "",
    route: str = "",
    dedupe_key: str = "",
) -> int:
    """Tạo thông báo cho từng người dùng (bỏ Guest, bỏ trùng). Trả số thông báo mới."""
    k, t, b, r = clean(kind, title, body, route)
    created = 0
    for user in dict.fromkeys(u for u in users if u and u != "Guest"):
        if dedupe_key and frappe.db.exists(
            DOCTYPE, {"notify_user": user, "dedupe_key": dedupe_key}
        ):
            continue
        frappe.get_doc(
            {
                "doctype": DOCTYPE,
                "notify_user": user,
                "kind": k,
                "title": t,
                "body": b,
                "route": r,
                "dedupe_key": dedupe_key,
                "is_read": 0,
            }
        ).insert(ignore_permissions=True)
        created += 1
        notify_push(user, t, b, r)  # tuỳ chọn, không ném lỗi
    return created
