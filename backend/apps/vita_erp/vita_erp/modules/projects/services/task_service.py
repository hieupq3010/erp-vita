# ruff: noqa: E501
"""Chi tiết việc, tạo việc nhiều người thực hiện, việc lặp và nhắc 07:00 (ORM Frappe)."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, requested_modules, write_audit
from vita_erp.vita_core.registry import effective_state

from ..domain import deadline as dl
from ..domain import links
from ..domain import tasks as tk
from ..domain import workflow as wf
from . import project_service as ps

ITEM = ps.ITEM
PROJECT = ps.PROJECT
MODULE = ps.MODULE


def _d(v: Any) -> date | None:
    if not v:
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def task_detail(name: str) -> dict[str, Any]:
    """Một việc đầy đủ: người thực hiện, checklist, hạn/lùi hạn, nguồn, việc con và các nút được phép."""
    doc = ps._get(ITEM, name)
    check(MODULE, "read", ps._record(doc))
    me = frappe.session.user
    role = ps._role(doc, me)
    status = ps._status(doc)
    ext = json.loads(doc.deadline_request_json) if doc.deadline_request_json else None
    kids = frappe.get_all(
        ITEM,
        filters={"parent_item": name},
        fields=["name", "title", "status", "assignee", "due_date"],
        limit_page_length=200,
    )
    project = frappe.db.get_value(PROJECT, doc.project, "title") if doc.project else None
    today = date.today()
    due = _d(doc.due_date)
    acts = tk.available_actions(status, role, bool(doc.require_review), ext is not None)
    return {
        "name": doc.name, "title": doc.title, "description": doc.description or "",
        "status": status.value, "project": doc.project, "project_title": project,
        "assigned_by": doc.assigned_by or doc.owner, "assignee": doc.assignee or "",
        "co_workers": sorted(ps._set(doc.co_workers_json)), "watchers": sorted(ps._set(doc.watchers_json)),
        "start_date": str(doc.start_date) if doc.start_date else None, "due_date": str(due) if due else None,
        "overdue": dl.is_overdue(due, today, status), "require_review": bool(doc.require_review),
        "checklist": ps._checklist(doc.checklist_json), "return_reason": doc.return_reason or "",
        "deadline_request": ext, "recurrence": doc.recurrence or "NONE", "recur_until": str(doc.recur_until) if doc.recur_until else None,
        "link": {"doctype": doc.link_doctype, "name": doc.link_name} if doc.link_doctype else None,
        "parent_item": doc.parent_item or None, "children": [{**k, "due_date": str(k["due_date"]) if k.get("due_date") else None} for k in kids],
        "role": role.value,
        "actions": [{"id": a.id, "label": a.label, "target": a.target, "needs_reason": a.needs_reason} for a in acts],
    }  # fmt: skip


def create_task(title: str, project: str = "", assignees: list[str] | None = None, due_date: str = "", start_date: str = "",
                description: str = "", checklist: list[str] | None = None, watchers: list[str] | None = None,
                require_review: bool = True, recurrence: str = "NONE", recur_until: str = "",
                link_doctype: str = "", link_name: str = "", parent_item: str = "") -> dict[str, Any]:  # fmt: skip
    """Tạo việc với nhiều người thực hiện (người đầu là chính, còn lại phối hợp)."""
    check(MODULE, "create")
    start, due, until = _d(start_date), _d(due_date), _d(recur_until)
    tk.validate_task(title, start, due, recurrence, until)
    assignee, co = tk.split_assignees(assignees or [])
    ref = links.parse_link(link_doctype, link_name)
    if project:
        ps._get(PROJECT, project)
    if parent_item and not frappe.db.exists(ITEM, parent_item):
        raise InvalidArgumentError("Việc cha không tồn tại.")
    doc = frappe.get_doc({
        "doctype": ITEM, "title": title.strip()[:140], "project": project or None, "status": wf.Status.OPEN.value,
        "assigned_by": frappe.session.user, "assignee": assignee, "due_date": due, "start_date": start,
        "description": description.strip(), "parent_item": parent_item or None,
        "checklist_json": json.dumps([{"text": t.strip(), "done": False} for t in (checklist or []) if t.strip()]),
        "co_workers_json": json.dumps(list(co)), "watchers_json": json.dumps(sorted(set(watchers or []))),
        "require_review": int(require_review), "recurrence": recurrence, "recur_until": until,
        "link_doctype": ref.doctype if ref else "", "link_name": ref.name if ref else "",
    })  # fmt: skip
    doc.insert()
    write_audit(ITEM, doc.name, "create")
    return {"name": doc.name}


def cancel_task(name: str, reason: str) -> dict[str, Any]:
    doc = ps._get(ITEM, name, lock=True)
    check(MODULE, "write", ps._record(doc))
    if ps._role(doc, frappe.session.user) is not wf.Role.ASSIGNER:
        raise PermissionDeniedError(wf.ERR_DENIED)
    if ps._status(doc) in (wf.Status.CANCELLED, wf.Status.COMPLETED):
        raise InvalidArgumentError("Việc đã kết thúc, không hủy được.")
    if not reason.strip():
        raise InvalidArgumentError("Hủy việc bắt buộc nhập lý do.")
    doc.status = wf.Status.CANCELLED.value
    doc.return_reason = reason.strip()
    doc.recurrence = "NONE"  # việc đã hủy không sinh kỳ kế tiếp
    doc.save()
    write_audit(ITEM, name, "cancel", {"reason": reason.strip()})
    return {"name": name, "status": wf.Status.CANCELLED.value}


# ------------------------------------------------------------ Tác vụ nền
def _enabled() -> bool:
    """Hook nền tự kiểm cờ module (module tắt thì không làm gì, không xóa dữ liệu)."""
    return bool(effective_state(requested_modules()).get(MODULE, False))


def spawn_recurring(today: date | None = None) -> int:
    """Hằng ngày: việc lặp đã tới hạn thì sinh kỳ kế tiếp. Chuyền `recurrence` sang bản mới (bản cũ về NONE)
    nên chạy lại không sinh trùng. Việc hủy không sinh."""
    if not _enabled():
        return 0
    at = today or date.today()
    rows = frappe.get_all(
        ITEM,
        filters={"recurrence": ["in", ["DAILY", "WEEKLY", "MONTHLY"]]},
        fields=["name"],
        limit_page_length=1000,
    )
    made = 0
    for r in rows:
        doc = frappe.get_doc(ITEM, r["name"], for_update=True)
        due, until = _d(doc.due_date), _d(doc.recur_until)
        if due is None or doc.status == wf.Status.CANCELLED.value:
            continue
        if not tk.should_spawn(due, doc.recurrence, until, at):
            continue
        nxt = tk.next_occurrence(
            _d(doc.start_date), due, doc.recurrence, until, max(due, at) if doc.recurrence else due
        )
        if nxt is None:
            doc.recurrence = "NONE"
            doc.save()
            continue
        start, new_due = nxt
        child = frappe.get_doc({
            "doctype": ITEM, "title": doc.title, "project": doc.project, "status": wf.Status.OPEN.value,
            "assigned_by": doc.assigned_by, "assignee": doc.assignee, "due_date": new_due, "start_date": start,
            "description": doc.description, "parent_item": doc.parent_item, "checklist_json": json.dumps(
                [{"text": c.get("text", ""), "done": False} for c in ps._checklist(doc.checklist_json)]),
            "co_workers_json": doc.co_workers_json, "watchers_json": doc.watchers_json,
            "require_review": doc.require_review, "recurrence": doc.recurrence, "recur_until": doc.recur_until,
            "recur_source": doc.recur_source or doc.name,
            "link_doctype": doc.link_doctype, "link_name": doc.link_name,
        })  # fmt: skip
        child.insert(ignore_permissions=True)
        doc.recurrence = "NONE"
        doc.save()
        made += 1
    return made


def send_morning_reminders(today: date | None = None) -> int:
    """07:00 hằng ngày: nhắc người thực hiện các việc hạn hôm nay hoặc quá hạn. Chỉ nhắc, mỗi việc 1 lần/ngày."""
    if not _enabled():
        return 0
    at = today or date.today()
    rows = frappe.get_all(ITEM, filters={"status": ["in", ["Open", "Working", "Pending Review"]]},
                          fields=["name", "title", "status", "due_date", "assignee", "co_workers_json", "assigned_by", "reminded_on"],
                          limit_page_length=3000)  # fmt: skip
    meta = {r["name"]: r for r in rows}
    plan = tk.due_for_morning_reminder(
        [tk.ReminderRow(r["name"], wf.Status(r["status"]), _d(r.get("due_date")),
                        tuple(x for x in [r.get("assignee"), *sorted(ps._set(r.get("co_workers_json")))] if x), _d(r.get("reminded_on")))
         for r in rows],
        at,
    )  # fmt: skip
    sent = 0
    for name, kind in plan:
        r = meta[name]
        people = [x for x in [r.get("assignee"), *sorted(ps._set(r.get("co_workers_json")))] if x]
        label = "hạn hôm nay" if kind == "today" else "đã quá hạn"
        frappe.sendmail(recipients=people, subject=f"[VITA] Việc {label}: {r['title']}",
                        message=f"Việc {name} ({r['title']}) {label} (hạn {r.get('due_date')}).")  # fmt: skip
        frappe.db.set_value(ITEM, name, "reminded_on", at)
        sent += 1
    return sent
