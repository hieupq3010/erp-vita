# ruff: noqa: E501
"""Adapter Frappe ORM cho `WorkItemPort` của mod_collab, thuộc composition root.

mod_collab không import mod_projects; file này (ngoài `modules/`) tạo/đọc `Vita Work Item`.
Idempotent theo `source_key`; không đi qua quyền người dùng vì chủ cuộc họp giao việc cho người khác.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

ITEM = "Vita Work Item"


class FrappeWorkItems:
    def create_work_item(
        self, key: str, title: str, assignee: str, assigned_by: str, due: date | None,
        link_doctype: str, link_name: str,
    ) -> str:  # fmt: skip
        import frappe

        found = frappe.get_all(
            ITEM,
            filters={"source_key": key},
            fields=["name"],
            limit_page_length=1,
            ignore_permissions=True,
        )
        if found:
            return str(found[0]["name"])
        doc = frappe.get_doc({
            "doctype": ITEM, "title": title.strip()[:140], "status": "Open", "assigned_by": assigned_by,
            "assignee": assignee, "due_date": due, "require_review": 1, "source_key": key,
            "link_doctype": link_doctype, "link_name": link_name,
            "checklist_json": "[]", "co_workers_json": json.dumps([]), "watchers_json": json.dumps([]),
        })  # fmt: skip
        doc.insert(ignore_permissions=True)
        return str(doc.name)

    def work_item_statuses(self, refs: Sequence[str]) -> Mapping[str, str]:
        import frappe

        names = [r for r in refs if r]
        if not names:
            return {}
        rows: list[dict[str, Any]] = frappe.get_all(
            ITEM,
            filters={"name": ["in", names]},
            fields=["name", "status"],
            limit_page_length=len(names),
            ignore_permissions=True,
        )
        return {str(r["name"]): str(r["status"]) for r in rows}


def build_work_items() -> FrappeWorkItems:
    return FrappeWorkItems()
