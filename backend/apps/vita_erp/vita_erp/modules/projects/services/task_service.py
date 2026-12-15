"""Phân hệ Việc cá nhân: Việc của tôi (theo vai), chi tiết + hành động, bình luận, đính kèm, lặp lại, bản tin."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import (
    check,
    is_system_manager,
    requested_modules,
    write_audit,
)

from ..domain import deadline as dl
from ..domain import tasks as tk
from ..domain import workflow as wf
from . import project_service as ps

MODULE = ps.MODULE
ITEM = ps.ITEM
ATTACH = "Vita Work Item Attachment"
RECURRING = "Vita Recurring Task"
DIGEST = "Vita Task Digest"
_LIST_FIELDS = [*ps._FIELDS, "creation", "need_support", "late_reason"]


def _record(doc: Any) -> Any:
    """Dùng chung với project_service: người giao/nhận/hỗ trợ/theo dõi được coi là "của mình" (OWN_ONLY)."""
    return ps._record(doc)


def _today() -> date:
    return frappe.utils.getdate()


def _role_row(r: Any, user: str) -> wf.Role:
    return wf.role_of(
        user, assigner=r.get("assigned_by") or r["owner"], assignee=r.get("assignee") or "",
        co_workers=ps._set(r.get("co_workers_json")), watchers=ps._set(r.get("watchers_json")),
    )  # fmt: skip


def _row(r: Any, role: wf.Role, today: date) -> dict[str, Any]:
    status = wf.Status(r["status"])
    due = r.get("due_date")
    cl = ps._checklist(r.get("checklist_json"))
    return {
        "name": r["name"], "title": r["title"], "project": r.get("project"), "status": status.value,
        "column": (wf.column_of(status).value if wf.column_of(status) else None),
        "assigned_by": r.get("assigned_by") or r["owner"], "assignee": r.get("assignee"),
        "due_date": str(due) if due else None, "creation": str(r.get("creation") or ""),
        "role": role.value, "group": tk.group_of(due, today, status),
        "overdue": dl.is_overdue(due, today, status), "days_late": dl.days_late(due, today, status),
        "checklist_done": sum(1 for c in cl if c.get("done")), "checklist_total": len(cl),
        "need_support": bool(r.get("need_support")), "has_extension_request": bool(r.get("deadline_request_json")),
        "co_workers": sorted(ps._set(r.get("co_workers_json"))),
    }  # fmt: skip


def my_tasks(
    tab: str = tk.TAB_MINE,
    q: str = "",
    sort: str = "due",
    status: str = "",
    hide_done: bool = False,
) -> dict[str, Any]:
    """Danh sách theo vai (Tôi làm / hỗ trợ / giao / theo dõi / tất cả) + bộ đếm cho cả 5 tab."""
    check(MODULE, "read")
    user, today = frappe.session.user, _today()
    rows = frappe.get_all(ITEM, fields=_LIST_FIELDS, limit_page_length=2000)
    mine: list[tuple[dict[str, Any], wf.Role]] = []
    for r in rows:
        role = _role_row(r, user)
        if role is not wf.Role.OTHER:
            mine.append((r, role))
    counts = tk.role_counts(role for _, role in mine)
    sel = []
    for r, role in mine:
        if not tk.in_tab(tab, role) or not tk.matches(q, r):
            continue
        if status and r["status"] != status:
            continue
        if hide_done and wf.Status(r["status"]) in tk.FINISHED:
            continue
        sel.append(_row(r, role, today))
    ordered = tk.sort_rows(sel, sort)
    groups = {g: [x for x in ordered if x["group"] == g] for g in tk.GROUPS}
    cols = {c.value: [x for x in ordered if x["column"] == c.value] for c in wf.COLUMNS}
    return {
        "tab": tab,
        "counts": counts,
        "items": list(ordered),
        "groups": groups,
        "columns": cols,
        "today": today.isoformat(),
    }


# ------------------------------------------------------------------ Chi tiết
def _comments(name: str) -> list[dict[str, Any]]:
    rows = frappe.get_all(
        "Comment",
        filters={"reference_doctype": ITEM, "reference_name": name, "comment_type": "Comment"},
        fields=["name", "content", "owner", "creation", "modified"],
        order_by="creation asc",
        limit_page_length=300,
    )
    return [
        {
            "name": c.name,
            "text": c.content,
            "by": c.owner,
            "at": str(c.creation),
            "edited": str(c.modified) != str(c.creation),
        }
        for c in rows
    ]


def _attachments(name: str) -> list[dict[str, Any]]:
    rows = frappe.get_all(
        ATTACH,
        filters={"work_item": name},
        fields=["name", "file_name", "content_type", "size", "owner", "creation"],
        order_by="creation asc",
    )
    return [
        {
            "name": a.name,
            "file_name": a.file_name,
            "content_type": a.content_type,
            "size": int(a.size or 0),
            "by": a.owner,
            "at": str(a.creation),
        }
        for a in rows
    ]


def _mark_seen(doc: Any, user: str) -> None:
    """Ghi lần mở việc gần nhất của người xem (để đếm "việc có bình luận mới")."""
    try:
        seen = json.loads(doc.seen_json) if getattr(doc, "seen_json", None) else {}
    except ValueError:
        seen = {}
    seen[user] = datetime.now().isoformat(sep=" ", timespec="microseconds")
    frappe.db.set_value(ITEM, doc.name, "seen_json", json.dumps(seen), update_modified=False)


def task_detail(name: str) -> dict[str, Any]:
    doc = ps._get(ITEM, name)
    check(MODULE, "read", _record(doc))
    user, today = frappe.session.user, _today()
    role = ps._role(doc, user)
    # System Manager/Administrator xem được mọi việc (giám sát); người khác phải thuộc việc.
    if role is wf.Role.OTHER and user not in (doc.owner,) and not is_system_manager():
        raise PermissionDeniedError("Bạn không thuộc việc này.")
    status = ps._status(doc)
    d = doc.as_dict()
    _mark_seen(doc, user)
    row = _row({**d, "owner": doc.owner}, role, today)
    log = frappe.get_all(
        "Comment",
        filters={"reference_doctype": ITEM, "reference_name": name, "comment_type": "Info"},
        fields=["content", "creation", "owner"],
        order_by="creation desc",
        limit_page_length=30,
    )
    return {
        **row, "description": doc.description or "", "start_date": str(doc.start_date) if doc.start_date else None,
        "result_note": doc.result_note or "", "support_note": doc.support_note or "", "late_reason": doc.late_reason or "",
        "return_reason": doc.return_reason or "", "require_review": bool(doc.require_review),
        "checklist": ps._checklist(doc.checklist_json), "watchers": sorted(ps._set(doc.watchers_json)),
        "deadline_request": json.loads(doc.deadline_request_json) if doc.deadline_request_json else None,
        "reachable": [c.value for c in wf.reachable_columns(status, role, bool(doc.require_review))],
        "can_set_due": dl.can_set_due_directly(role), "can_decide_extension": dl.can_decide_extension(role),
        "can_request_extension": role in (wf.Role.ASSIGNEE, wf.Role.CO_WORKER) and status not in tk.FINISHED,
        "can_edit": role in (wf.Role.ASSIGNER, wf.Role.ASSIGNEE, wf.Role.CO_WORKER),
        "comments": _comments(name), "attachments": _attachments(name),
        "activity": [{"at": str(r.creation), "by": r.owner, "text": r.content} for r in log],
        "link": ({"doctype": doc.link_doctype, "name": doc.link_name} if doc.link_doctype else None),
    }  # fmt: skip


def _editable(name: str, *, lock: bool = True) -> tuple[Any, wf.Role]:
    doc = ps._get(ITEM, name, lock=lock)
    check(MODULE, "write", ps._involved_record(doc))
    role = ps._role(doc, frappe.session.user)
    if role not in (wf.Role.ASSIGNER, wf.Role.ASSIGNEE, wf.Role.CO_WORKER):
        raise PermissionDeniedError(wf.ERR_DENIED)
    return doc, role


# ------------------------------------------------------------------ Tạo việc (nhiều người làm + tệp)
def create_task(title: str, assignee: str = "", co_workers: Any = None, watchers: Any = None, due_date: str = "", start_date: str = "", description: str = "", project: str = "", checklist: Any = None, attachments: Any = None, require_review: bool = True, link_doctype: str = "", link_name: str = "") -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    t = tk.clean_title(title)
    if bool(link_doctype.strip()) != bool(link_name.strip()):
        raise InvalidArgumentError("Liên kết cần cả loại chứng từ và mã chứng từ.")
    co = tk.clean_people(co_workers or [], exclude=[assignee])
    wt = tk.clean_people(watchers or [], exclude=[assignee, *co])
    if due_date and start_date and date.fromisoformat(due_date) < date.fromisoformat(start_date):
        raise InvalidArgumentError("Hạn phải sau ngày bắt đầu.")
    res = ps.create_item(project, t, assignee=assignee, due_date=due_date, start_date=start_date, checklist=[str(c) for c in (checklist or []) if str(c).strip()], co_workers=co, watchers=wt, require_review=require_review)  # fmt: skip
    if description.strip():
        frappe.db.set_value(ITEM, res["name"], "description", description.strip()[:5000])
    if link_doctype.strip():
        frappe.db.set_value(
            ITEM,
            res["name"],
            {"link_doctype": link_doctype.strip()[:140], "link_name": link_name.strip()[:140]},
        )
    for a in attachments or []:
        add_attachment(
            res["name"],
            str(a.get("file_name", "")),
            str(a.get("content_type", "")),
            str(a.get("content_b64", "")),
        )
    return res


def linked_tasks(link_doctype: str, link_name: str) -> list[dict[str, Any]]:
    """Việc gắn với một chứng từ (Deal, cuộc họp...): chỉ việc người gọi được phép thấy."""
    check(MODULE, "read")
    rows = frappe.get_all(
        ITEM,
        filters={"link_doctype": link_doctype, "link_name": link_name},
        fields=[
            "name",
            "title",
            "status",
            "assignee",
            "due_date",
            "assigned_by",
            "owner",
            "co_workers_json",
            "watchers_json",
        ],
        order_by="modified desc",
        limit_page_length=100,
    )
    me = frappe.session.user
    return [
        {"name": r["name"], "title": r["title"], "status": r["status"], "assignee": r.get("assignee"),
         "due_date": str(r["due_date"]) if r.get("due_date") else None}
        for r in rows
        if is_system_manager()
        or me in (r.get("assignee"), r.get("assigned_by"), r.get("owner"), *ps._set(r.get("co_workers_json")), *ps._set(r.get("watchers_json")))
    ]  # fmt: skip


# ------------------------------------------------------------------ Hành động chi tiết
def return_task(name: str, reason: str) -> dict[str, Any]:
    """Người giao trả việc đang chờ duyệt về Đang làm; bắt buộc có lý do."""
    return ps.move_item(name, wf.Column.WORKING.value, reason)


def record_result(name: str, result: str) -> dict[str, Any]:
    doc, _ = _editable(name)
    r = result.strip()
    if not r:
        raise InvalidArgumentError("Kết quả bắt buộc nhập.")
    doc.result_note = r[:2000]
    doc.save()
    write_audit(ITEM, name, "result")
    return {"name": name}


def need_support(name: str, needed: bool, note: str = "") -> dict[str, Any]:
    doc, role = _editable(name)
    if role is wf.Role.ASSIGNER:
        raise PermissionDeniedError("Người giao không tự xin hỗ trợ.")
    if needed and not note.strip():
        raise InvalidArgumentError("Nêu rõ cần hỗ trợ gì.")
    doc.need_support = int(needed)
    doc.support_note = note.strip()[:1000] if needed else ""
    doc.save()
    write_audit(ITEM, name, "support", {"needed": bool(needed)})
    return {"name": name, "need_support": bool(needed)}


def set_late_reason(name: str, reason: str) -> dict[str, Any]:
    doc, _ = _editable(name)
    if not dl.is_overdue(doc.due_date, _today(), ps._status(doc)):
        raise InvalidArgumentError("Việc chưa quá hạn.")
    if not reason.strip():
        raise InvalidArgumentError("Nhập lý do trễ.")
    doc.late_reason = reason.strip()[:1000]
    doc.save()
    return {"name": name}


def add_checklist_item(name: str, text: str) -> dict[str, Any]:
    doc, _ = _editable(name)
    doc.checklist_json = json.dumps(tk.add_checklist(ps._checklist(doc.checklist_json), text))
    doc.save()
    return {"name": name, "total": len(ps._checklist(doc.checklist_json))}


def set_people(
    name: str, assignee: str = "", co_workers: Any = None, watchers: Any = None
) -> dict[str, Any]:
    doc = ps._get(ITEM, name, lock=True)
    check(MODULE, "write", _record(doc))
    if ps._role(doc, frappe.session.user) is not wf.Role.ASSIGNER:
        raise PermissionDeniedError("Chỉ người giao đổi được người thực hiện.")
    who = assignee or doc.assignee or ""
    co = tk.clean_people(co_workers or [], exclude=[who])
    wt = tk.clean_people(watchers or [], exclude=[who, *co])
    doc.assignee = who or None
    doc.co_workers_json = json.dumps(co)
    doc.watchers_json = json.dumps(wt)
    doc.save()
    write_audit(ITEM, name, "people", {"co": len(co), "watch": len(wt)})
    return {"name": name, "assignee": who, "co_workers": co, "watchers": wt}


# ------------------------------------------------------------------ Bình luận
def add_comment(name: str, text: str) -> dict[str, Any]:
    doc = ps._get(ITEM, name)
    check(MODULE, "read", _record(doc))
    check(MODULE, "comment", _record(doc))  # ghi bình luận là ghi DB: không đủ với quyền `read`
    if ps._role(doc, frappe.session.user) is wf.Role.OTHER and frappe.session.user != doc.owner:
        raise PermissionDeniedError("Bạn không thuộc việc này.")
    c = frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Comment",
            "reference_doctype": ITEM,
            "reference_name": name,
            "content": tk.clean_comment(text),
        }
    )
    c.insert(ignore_permissions=True)
    return {"name": c.name}


def _own_comment(cid: str) -> Any:
    try:
        c = frappe.get_doc("Comment", cid)
    except frappe.DoesNotExistError as e:
        raise NotFoundError("Bình luận không tồn tại.") from e
    if c.reference_doctype != ITEM or c.comment_type != "Comment":
        raise NotFoundError("Bình luận không tồn tại.")
    if c.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ sửa/xóa được bình luận của mình.")
    return c


def edit_comment(comment: str, text: str) -> dict[str, Any]:
    check(MODULE, "comment")
    c = _own_comment(comment)
    c.content = tk.clean_comment(text)
    c.save(ignore_permissions=True)
    return {"name": comment}


def delete_comment(comment: str) -> dict[str, Any]:
    check(MODULE, "comment")
    _own_comment(comment)
    frappe.delete_doc("Comment", comment, ignore_permissions=True, force=True)
    return {"name": comment}


# ------------------------------------------------------------------ Đính kèm (lưu base64 trong DocType riêng)
def add_attachment(
    name: str, file_name: str, content_type: str, content_b64: str
) -> dict[str, Any]:
    doc = ps._get(ITEM, name)
    check(MODULE, "write", _record(doc))
    if ps._role(doc, frappe.session.user) is wf.Role.OTHER:
        raise PermissionDeniedError(wf.ERR_DENIED)
    try:
        raw = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise InvalidArgumentError("Nội dung tệp không hợp lệ.") from e
    tk.check_attachment(
        file_name, content_type, len(raw), frappe.db.count(ATTACH, {"work_item": name})
    )
    a = frappe.get_doc(
        {
            "doctype": ATTACH,
            "work_item": name,
            "file_name": file_name.strip(),
            "content_type": content_type,
            "size": len(raw),
            "content_b64": content_b64,
        }
    )
    a.insert(ignore_permissions=True)
    write_audit(ITEM, name, "attach", {"file": file_name})
    return {"name": a.name}


def get_attachment(attachment: str) -> dict[str, Any]:
    a = ps._get(ATTACH, attachment)
    doc = ps._get(ITEM, a.work_item)
    check(MODULE, "read", _record(doc))
    if ps._role(doc, frappe.session.user) is wf.Role.OTHER and frappe.session.user != doc.owner:
        raise PermissionDeniedError("Bạn không thuộc việc này.")
    return {"file_name": a.file_name, "content_type": a.content_type, "content_b64": a.content_b64}


def delete_attachment(attachment: str) -> dict[str, Any]:
    a = ps._get(ATTACH, attachment)
    doc = ps._get(ITEM, a.work_item)
    check(MODULE, "write", _record(doc))
    role = ps._role(doc, frappe.session.user)
    if role is not wf.Role.ASSIGNER and a.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ người giao hoặc người tải lên mới xóa được.")
    frappe.delete_doc(ATTACH, attachment, ignore_permissions=True, force=True)
    return {"name": attachment}


# ------------------------------------------------------------------ Việc lặp lại
def _rec_row(r: Any) -> dict[str, Any]:
    return {
        "name": r.name,
        "title": r.title,
        "assignee": r.assignee,
        "frequency": r.frequency,
        "weekdays": r.weekdays or "",
        "month_day": int(r.month_day or 0),
        "enabled": bool(r.enabled),
        "last_run": str(r.last_run) if r.last_run else None,
        "checklist": json.loads(r.checklist_json or "[]"),
        "project": r.project or "",
    }


def list_recurring() -> list[dict[str, Any]]:
    check(MODULE, "read")
    rows = frappe.get_all(
        RECURRING,
        fields=[
            "name",
            "title",
            "assignee",
            "frequency",
            "weekdays",
            "month_day",
            "enabled",
            "last_run",
            "checklist_json",
            "project",
            "owner",
        ],
        order_by="creation desc",
        limit_page_length=200,
    )
    me = frappe.session.user
    return [_rec_row(r) for r in rows if r.owner == me or r.assignee == me]


def save_recurring(title: str, frequency: str, assignee: str = "", weekdays: str = "", month_day: int = 0, checklist: Any = None, project: str = "", name: str = "", enabled: bool = True) -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    t = tk.clean_title(title)
    rec = tk.parse_recurrence(frequency, weekdays, int(month_day))
    vals = {"title": t, "assignee": assignee or frappe.session.user, "frequency": rec.frequency, "weekdays": ",".join(map(str, rec.weekdays)), "month_day": rec.month_day, "checklist_json": json.dumps([str(c) for c in (checklist or []) if str(c).strip()]), "project": project, "enabled": int(enabled)}  # fmt: skip
    if name:
        doc = ps._get(RECURRING, name, lock=True)
        if doc.owner != frappe.session.user:
            raise PermissionDeniedError("Chỉ người tạo sửa được lịch lặp.")
        doc.update(vals)
        doc.save()
    else:
        doc = frappe.get_doc({"doctype": RECURRING, **vals})
        doc.insert()
    return {"name": doc.name}


def delete_recurring(name: str) -> dict[str, Any]:
    check(MODULE, "write")
    doc = ps._get(RECURRING, name)
    if doc.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ người tạo xóa được lịch lặp.")
    frappe.delete_doc(RECURRING, name, ignore_permissions=True, force=True)
    return {"name": name}


def _module_enabled() -> bool:
    """Scheduler không có request: tự kiểm cờ module (quy tắc 3)."""
    return bool(registry.effective_state(requested_modules()).get(MODULE, False))


def run_recurring(today: date | None = None) -> dict[str, Any]:
    """Scheduler hằng ngày: sinh Việc từ lịch đến lượt (idempotent theo `last_run`), không cần session người dùng."""
    if not _module_enabled():
        return {"created": [], "skipped": "module_disabled"}
    day = today or _today()
    made: list[str] = []
    for r in frappe.get_all(
        RECURRING,
        filters={"enabled": 1},
        fields=[
            "name",
            "title",
            "assignee",
            "frequency",
            "weekdays",
            "month_day",
            "checklist_json",
            "project",
            "last_run",
            "owner",
        ],
        limit_page_length=1000,
    ):
        rec = tk.parse_recurrence(r.frequency, r.weekdays or "", int(r.month_day or 0))
        if not tk.is_due(rec, r.last_run, day):
            continue
        item = frappe.get_doc({"doctype": ITEM, "title": r.title, "project": r.project or None, "status": wf.Status.OPEN.value, "assigned_by": r.owner, "assignee": r.assignee, "due_date": day, "start_date": day, "checklist_json": json.dumps([{"text": t, "done": False} for t in json.loads(r.checklist_json or "[]")]), "co_workers_json": "[]", "watchers_json": "[]", "require_review": 1, "recurring_source": r.name})  # fmt: skip
        item.insert(ignore_permissions=True)
        frappe.db.set_value(RECURRING, r.name, "last_run", day)
        made.append(item.name)
    return {"date": day.isoformat(), "created": made}


# ------------------------------------------------------------------ Bản tin 07:00
def _digest_for(user: str, day: date) -> tk.Digest:
    rows = frappe.get_all(
        ITEM,
        fields=["name", "title", "status", "due_date", "assignee", "co_workers_json"],
        limit_page_length=2000,
    )
    mine = [
        tk.DigestRow(r.name, r.title, r.due_date, wf.Status(r.status))
        for r in rows
        if r.assignee == user or user in ps._set(r.co_workers_json)
    ]
    return tk.build_digest(mine, day)


def _conv(rows: Any) -> list[dict[str, Any]]:
    return [
        {"name": r.name, "title": r.title, "due_date": str(r.due) if r.due else None} for r in rows
    ]


def my_digest() -> dict[str, Any]:
    check(MODULE, "read")
    day = _today()
    d = _digest_for(frappe.session.user, day)
    return {
        "date": day.isoformat(),
        "overdue": _conv(d.overdue),
        "today": _conv(d.today),
        "tomorrow": _conv(d.tomorrow),
        "empty": d.empty,
        "text": tk.digest_text(d, day),
    }


def send_daily_digest(today: date | None = None) -> dict[str, Any]:
    """Scheduler 07:00: ghi bản tin cho từng người còn việc quá hạn/đến hạn hôm nay-mai (1 bản/người/ngày)."""
    if not _module_enabled():
        return {"skipped": "module_disabled"}
    day = today or _today()
    users = {
        r.assignee
        for r in frappe.get_all(
            ITEM,
            fields=["assignee"],
            filters={"status": ["not in", ["Completed", "Cancelled"]]},
            limit_page_length=5000,
        )
        if r.assignee
    }
    sent = 0
    for u in sorted(users):
        if frappe.db.exists(DIGEST, {"user": u, "digest_date": day}):
            continue
        d = _digest_for(u, day)
        if d.empty:
            continue
        frappe.get_doc(
            {
                "doctype": DIGEST,
                "user": u,
                "digest_date": day,
                "overdue": len(d.overdue),
                "due_today": len(d.today),
                "due_tomorrow": len(d.tomorrow),
                "body": tk.digest_text(d, day),
            }
        ).insert(ignore_permissions=True)
        sent += 1
    return {"date": day.isoformat(), "sent": sent}


def latest_digest() -> dict[str, Any] | None:
    check(MODULE, "read")
    rows = frappe.get_all(
        DIGEST,
        filters={"user": frappe.session.user},
        fields=["digest_date", "overdue", "due_today", "due_tomorrow", "body"],
        order_by="digest_date desc",
        limit_page_length=1,
    )
    if not rows:
        return None
    r = rows[0]
    return {
        "date": str(r.digest_date),
        "overdue": int(r.overdue or 0),
        "due_today": int(r.due_today or 0),
        "due_tomorrow": int(r.due_tomorrow or 0),
        "body": r.body or "",
    }


# ------------------------------------------------------------------ Hành động theo vai (quyền tính theo người tham gia)
def move_task(name: str, target: str, reason: str = "") -> dict[str, Any]:
    doc = ps._get(ITEM, name, lock=True)
    check(MODULE, "write", _record(doc))
    mv = ps._plan(doc, target, reason)
    doc.status = mv.new_status.value
    doc.return_reason = reason.strip() if mv.needs_reason else ""
    doc.save()
    write_audit(ITEM, name, "move", {"to": mv.new_status.value, "action": mv.action})
    return {"name": name, "status": mv.new_status.value, "action": mv.action}


def toggle_check(name: str, index: int, done: bool) -> dict[str, Any]:
    doc, _ = _editable(name)
    cl = ps._checklist(doc.checklist_json)
    if not 0 <= index < len(cl):
        raise InvalidArgumentError("Mục checklist không tồn tại.")
    cl[index]["done"] = bool(done)
    doc.checklist_json = json.dumps(cl)
    doc.save()
    return {"name": name, "done": sum(1 for c in cl if c.get("done")), "total": len(cl)}


def set_due(name: str, new_due: str) -> dict[str, Any]:
    doc, role = _editable(name)
    if not dl.can_set_due_directly(role):
        raise PermissionDeniedError("Người làm phải xin lùi hạn.")
    doc.due_date = new_due or None
    doc.save()
    return {"name": name, "due_date": new_due}


def request_extension(name: str, new_due: str, reason: str) -> dict[str, Any]:
    doc, role = _editable(name)
    req = dl.validate_extension(role, doc.due_date, date.fromisoformat(new_due), reason)
    doc.deadline_request_json = json.dumps({"new_due": req.new_due.isoformat(), "reason": req.reason, "by": frappe.session.user})  # fmt: skip
    doc.save()
    write_audit(ITEM, name, "extension_request", {"new_due": req.new_due.isoformat()})
    return {"name": name, "requested": req.new_due.isoformat()}


def decide_extension(name: str, approve: bool, reason: str = "") -> dict[str, Any]:
    doc, role = _editable(name)
    if not dl.can_decide_extension(role):
        raise PermissionDeniedError(wf.ERR_DENIED)
    if not doc.deadline_request_json:
        raise InvalidArgumentError("Không có yêu cầu lùi hạn.")
    req = json.loads(doc.deadline_request_json)
    if not approve and not reason.strip():
        raise InvalidArgumentError("Từ chối lùi hạn bắt buộc nhập lý do.")
    if approve:
        doc.due_date = req["new_due"]
    doc.deadline_request_json = ""
    doc.save()
    write_audit(ITEM, name, "extension", {"approve": bool(approve), "reason": reason.strip()})
    return {"name": name, "approved": bool(approve)}
