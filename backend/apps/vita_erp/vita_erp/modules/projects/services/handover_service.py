"""Bàn giao Việc khi người làm nghỉ phép (nhận lệnh từ mod_hrm qua `WorkHandoverPort`).

Không phải API công khai: chỉ composition root gọi, sau khi đơn nghỉ đã được DUYỆT. Mọi thay đổi người làm
đều có audit trên Việc và báo người nhận; trả lại chỉ khi Việc còn mở và vẫn đang ở người nhận.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify
from vita_erp.vita_core.frappe_api import write_audit

from . import project_service as ps

ITEM = ps.ITEM
_DONE = ("Completed", "Cancelled")


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


class ProjectsHandover:
    def hand_over(self, from_user: str, to_user: str, start: str, end: str) -> list[str]:
        lo, hi = _day(start), _day(end)
        if not from_user or not to_user or from_user == to_user or lo is None or hi is None:
            return []
        rows = frappe.get_all(
            ITEM,
            filters={"assignee": from_user},
            fields=["name", "title", "status", "due_date"],
            limit_page_length=2000,
        )
        moved: list[str] = []
        for r in rows:
            due = _day(r.get("due_date"))
            if r.get("status") in _DONE or due is None or not lo <= due <= hi:
                continue
            frappe.db.set_value(ITEM, r["name"], "assignee", to_user)
            write_audit(
                ITEM, r["name"], "handover", {"from": from_user, "to": to_user, "why": "leave"}
            )
            moved.append(str(r["name"]))
        if moved:
            notify.notify([to_user], "work.handover", f"Bạn nhận bàn giao {len(moved)} việc trong kỳ nghỉ của {from_user}",
                          f"Từ {lo.isoformat()} đến {hi.isoformat()}", "/vita/projects/my", dedupe_key=f"handover:{from_user}:{lo}:{hi}")  # fmt: skip
        return moved

    def give_back(self, items: Sequence[str], from_user: str, to_user: str) -> int:
        n = 0
        for name in items:
            row = frappe.db.get_value(ITEM, name, ["assignee", "status"], as_dict=True)
            if not row or row.get("assignee") != to_user or row.get("status") in _DONE:
                continue
            frappe.db.set_value(ITEM, name, "assignee", from_user)
            write_audit(ITEM, name, "handover_return", {"from": to_user, "to": from_user})
            n += 1
        if n:
            notify.notify([from_user], "work.handover_return", f"{n} việc đã được trả lại sau kỳ nghỉ", "", "/vita/projects/my",
                          dedupe_key=f"handover-ret:{from_user}:{date.today().isoformat()}")  # fmt: skip
        return n


def work_handover_port() -> ProjectsHandover:
    return ProjectsHandover()
