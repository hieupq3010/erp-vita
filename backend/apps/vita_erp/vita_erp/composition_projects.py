"""Adapter Frappe ORM cho `ProjectChannelPort` của mod_projects, thuộc composition root.

mod_projects không import mod_collab; file này (ngoài `modules/`) tạo/cập nhật `Vita Chat Channel` của dự án.
Chạy bằng quyền hệ thống: người mở kênh đã được kiểm quyền đọc dự án ở service gọi tới.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

CHANNEL = "Vita Chat Channel"


class FrappeProjectChannels:
    def ensure_channel(
        self, project: str, title: str, members: Sequence[str], existing: str
    ) -> str:
        import frappe

        want = sorted({m for m in members if m})
        if existing and frappe.db.exists(CHANNEL, existing):
            doc = frappe.get_doc(CHANNEL, existing)
            have = sorted(set(json.loads(doc.members_json or "[]")) | set(want))
            if have != sorted(json.loads(doc.members_json or "[]")):
                doc.members_json = json.dumps(have)
                doc.save(ignore_permissions=True)
            return str(doc.name)
        doc = frappe.get_doc({
            "doctype": CHANNEL, "title": f"Dự án · {title}"[:140], "kind": "CHANNEL",
            "members_json": json.dumps(want), "read_state_json": "{}", "last_seq": 0,
        })  # fmt: skip
        doc.insert(ignore_permissions=True)
        return str(doc.name)


def build_project_channels() -> FrappeProjectChannels:
    return FrappeProjectChannels()
