"""Dịch vụ Dự án/Việc (ORM Frappe). Quyết định nghiệp vụ nằm ở `domain/`."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import action_predicate, check, write_audit

from ..domain import deadline as dl
from ..domain import links
from ..domain import progress as pg
from ..domain import workflow as wf

MODULE = "mod_projects"
PROJECT = "Vita Project"
ITEM = "Vita Work Item"


def _record(doc: Any) -> rbac.Record:
    """Người giao/nhận/hỗ trợ/theo dõi việc được coi là "của mình" để phạm vi OWN_ONLY áp dụng cho việc liên quan
    (người nhận không phải `owner` bản ghi vẫn phải chuyển cột được). Quyền thao tác cụ thể do `_role` + workflow quyết."""
    owner, user = doc.owner, frappe.session.user
    if user != owner and (
        user == getattr(doc, "assigned_by", None)
        or user == getattr(doc, "assignee", None)
        or user in _set(getattr(doc, "co_workers_json", None))
        or user in _set(getattr(doc, "watchers_json", None))
    ):
        owner = user
    return rbac.Record(owner=owner, department=getattr(doc, "department", None), branch=None)


def _involved_record(doc: Any) -> rbac.Record:
    """Người được giao/cùng làm/quản lý của việc thì thuộc phạm vi bản ghi dù không phải chủ tạo.

    Chỉ nới phạm vi bản ghi; quyền hành động (`write`) vẫn do `check` kiểm như thường.
    """
    me = frappe.session.user
    if _role(doc, me) in (wf.Role.ASSIGNER, wf.Role.ASSIGNEE, wf.Role.CO_WORKER):
        return rbac.Record(owner=me, department=getattr(doc, "department", None), branch=None)
    return _record(doc)


def _get(doctype: str, name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(doctype, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{doctype} {name} not found") from e


def _set(raw: Any) -> frozenset[str]:
    if not raw:
        return frozenset()
    data = json.loads(raw) if isinstance(raw, str) else raw
    return frozenset(str(x) for x in data)


def _checklist(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    out = json.loads(raw) if isinstance(raw, str) else raw
    return [dict(x) for x in out]


def _role(doc: Any, user: str) -> wf.Role:
    managers: frozenset[str] = frozenset()
    if doc.project:
        row = frappe.db.get_value(PROJECT, doc.project, ["manager", "sponsor"], as_dict=True) or {}
        managers = frozenset(u for u in (row.get("manager"), row.get("sponsor")) if u)
    return wf.role_of(
        user, assigner=doc.assigned_by or doc.owner, assignee=doc.assignee or "",
        co_workers=_set(doc.co_workers_json), watchers=_set(doc.watchers_json), managers=managers,
    )  # fmt: skip


def _status(doc: Any) -> wf.Status:
    return wf.Status(doc.status or wf.Status.OPEN.value)


def _item_progress(
    rows: dict[str, Any], name: str, children: dict[str, list[str]]
) -> pg.ItemProgress:
    r = rows[name]
    cl = _checklist(r.get("checklist_json"))
    return pg.ItemProgress(
        status=wf.Status(r["status"]), manual_progress=int(r.get("progress") or 0),
        checklist_done=sum(1 for c in cl if c.get("done")), checklist_total=len(cl),
        children=tuple(_item_progress(rows, c, children) for c in children.get(name, [])),
    )  # fmt: skip


_FIELDS = ["name", "title", "project", "status", "assigned_by", "assignee", "co_workers_json",
           "watchers_json", "start_date", "due_date", "is_milestone", "parent_item",
           "checklist_json", "progress", "require_review", "link_doctype", "link_name",
           "deadline_request_json", "return_reason", "owner", "department"]  # fmt: skip


def _fetch_items(project: str | None) -> dict[str, Any]:
    filters = {"project": project} if project else {}
    rows = frappe.get_all(ITEM, filters=filters, fields=_FIELDS, limit_page_length=2000)
    return {r["name"]: r for r in rows}


_PROJECT_FIELDS = [
    "name",
    "title",
    "manager",
    "status",
    "due_date",
    "owner",
    "department",
    "branch",
    "members_json",
    "sponsor",
]


def involved_users(p: dict[str, Any]) -> frozenset[str]:
    """Người thuộc phạm vi dự án: quản lý, người bảo trợ, thành viên (nguồn: quyền dự án theo người tham gia/bảo trợ)."""
    return frozenset(
        u for u in (p.get("manager"), p.get("sponsor"), *_set(p.get("members_json"))) if u
    )


def visible_projects() -> list[dict[str, Any]]:
    """Dự án người gọi được xem: quyền `read` theo owner/phòng/chi nhánh của TỪNG dự án, hoặc là quản lý/thành viên."""
    allowed = action_predicate(MODULE, "read")
    user = frappe.session.user
    rows = frappe.get_all(
        PROJECT, fields=_PROJECT_FIELDS, order_by="modified desc", limit_page_length=200
    )
    return [
        r
        for r in rows
        if user in involved_users(r)
        or allowed(
            rbac.Record(
                owner=r.get("owner") or "", department=r.get("department"), branch=r.get("branch")
            )
        )
    ]


def visible_items(
    rows: dict[str, Any], projects: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Việc người gọi được xem: `read` theo từng việc, hoặc có vai trò trong việc, hoặc việc thuộc dự án họ quản lý/là thành viên."""
    allowed = action_predicate(MODULE, "read")
    user = frappe.session.user
    mine = {
        p["name"]
        for p in (projects if projects is not None else visible_projects())
        if user in involved_users(p)
    }
    out: dict[str, Any] = {}
    for n, r in rows.items():
        role = wf.role_of(
            user, assigner=r.get("assigned_by") or r["owner"], assignee=r.get("assignee") or "",
            co_workers=_set(r.get("co_workers_json")), watchers=_set(r.get("watchers_json")),
        )  # fmt: skip
        if (
            role is not wf.Role.OTHER
            or r.get("project") in mine
            or allowed(rbac.Record(owner=r["owner"], department=r.get("department"), branch=None))
        ):
            out[n] = r
    return out


def _children_map(rows: dict[str, Any]) -> dict[str, list[str]]:
    m: dict[str, list[str]] = {}
    for n, r in rows.items():
        p = r.get("parent_item")
        if p and p in rows:
            m.setdefault(p, []).append(n)
    return m


def _view(
    r: dict[str, Any], rows: dict[str, Any], kids: dict[str, list[str]], user: str, today: date
) -> dict[str, Any]:
    status = wf.Status(r["status"])
    role = wf.role_of(
        user, assigner=r.get("assigned_by") or r["owner"], assignee=r.get("assignee") or "",
        co_workers=_set(r.get("co_workers_json")), watchers=_set(r.get("watchers_json")),
    )  # fmt: skip
    due = r.get("due_date")
    col = wf.column_of(status)
    return {
        "name": r["name"], "title": r["title"], "project": r.get("project"),
        "status": status.value, "column": col.value if col else None,
        "assigned_by": r.get("assigned_by"), "assignee": r.get("assignee"),
        "start_date": str(r["start_date"]) if r.get("start_date") else None,
        "due_date": str(due) if due else None,
        "is_milestone": bool(r.get("is_milestone")),
        "parent_item": r.get("parent_item"),
        "progress": pg.work_item_progress(_item_progress(rows, r["name"], kids)),
        "overdue": dl.is_overdue(due, today, status),
        "phase": dl.phase_of(status=status, is_milestone=bool(r.get("is_milestone")),
                             start=r.get("start_date"), due=due, today=today).value,
        "link": ({"doctype": r["link_doctype"], "name": r["link_name"]} if r.get("link_doctype") else None),
        "reachable": [c.value for c in wf.reachable_columns(status, role, bool(r.get("require_review")))],
        "deadline_request": json.loads(r["deadline_request_json"]) if r.get("deadline_request_json") else None,
    }  # fmt: skip


# ------------------------------------------------------------ Dự án
def create_project(
    title: str,
    manager: str = "",
    due_date: str = "",
    link_doctype: str = "",
    link_name: str = "",
    sponsor: str = "",
) -> dict[str, Any]:
    check(MODULE, "create")
    if not title.strip():
        raise InvalidArgumentError("Tên dự án bắt buộc.")
    ref = links.parse_link(link_doctype, link_name)
    doc = frappe.get_doc({
        "doctype": PROJECT, "title": title.strip()[:140], "manager": manager or frappe.session.user,
        "due_date": due_date or None, "status": "Open", "sponsor": sponsor.strip(),
        "link_doctype": ref.doctype if ref else "", "link_name": ref.name if ref else "",
    })  # fmt: skip
    doc.insert()
    write_audit(PROJECT, doc.name, "create")
    return {"name": doc.name}


def list_projects() -> list[dict[str, Any]]:
    check(MODULE, "read")
    projects = visible_projects()
    rows = [
        {k: r.get(k) for k in ("name", "title", "manager", "status", "due_date", "owner")}
        for r in projects
    ]
    items = visible_items(_fetch_items(None), projects)
    kids = _children_map(items)
    by_proj: dict[str, list[pg.ItemProgress]] = {}
    for n, r in items.items():
        if r.get("project") and not r.get("parent_item"):
            by_proj.setdefault(r["project"], []).append(_item_progress(items, n, kids))
    return [{**r, "progress": pg.project_progress(by_proj.get(r["name"], []))} for r in rows]


# ------------------------------------------------------------ Việc
def create_item(project: str, title: str, assignee: str = "", due_date: str = "", start_date: str = "",
                parent_item: str = "", is_milestone: bool = False, checklist: list[str] | None = None,
                co_workers: list[str] | None = None, watchers: list[str] | None = None,
                link_doctype: str = "", link_name: str = "", require_review: bool = True) -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    if not title.strip():
        raise InvalidArgumentError("Tên việc bắt buộc.")
    ref = links.parse_link(link_doctype, link_name)
    if project:
        _get(PROJECT, project)
    if parent_item and not frappe.db.exists(ITEM, parent_item):
        raise NotFoundError("Việc cha không tồn tại.")
    doc = frappe.get_doc({
        "doctype": ITEM, "title": title.strip()[:140], "project": project or None,
        "status": wf.Status.OPEN.value, "assigned_by": frappe.session.user, "assignee": assignee,
        "due_date": due_date or None, "start_date": start_date or None,
        "parent_item": parent_item or None, "is_milestone": int(is_milestone),
        "checklist_json": json.dumps([{"text": t, "done": False} for t in (checklist or [])]),
        "co_workers_json": json.dumps(co_workers or []), "watchers_json": json.dumps(watchers or []),
        "require_review": int(require_review),
        "link_doctype": ref.doctype if ref else "", "link_name": ref.name if ref else "",
    })  # fmt: skip
    doc.insert()
    write_audit(ITEM, doc.name, "create")
    return {"name": doc.name}


def board(project: str = "") -> dict[str, Any]:
    """Kanban 4 cột + list/calendar dùng cùng dữ liệu `items`."""
    check(MODULE, "read")
    projects = visible_projects()
    if project and project not in {p["name"] for p in projects}:
        raise PermissionDeniedError("Bạn không có quyền xem dự án này.")
    rows = visible_items(_fetch_items(project or None), projects)
    kids = _children_map(rows)
    today = date.today()
    user = frappe.session.user
    items = [_view(r, rows, kids, user, today) for r in rows.values()]
    cols = {c.value: [i for i in items if i["column"] == c.value] for c in wf.COLUMNS}
    return {"columns": cols, "items": items,
            "cancelled": [i for i in items if i["status"] == wf.Status.CANCELLED.value]}  # fmt: skip


def _plan(doc: Any, target: str, reason: str) -> wf.Move:
    try:
        col = wf.Column(target)
    except ValueError as e:
        raise InvalidArgumentError("Cột không hợp lệ.") from e
    return wf.plan_move(
        _status(doc), col, _role(doc, frappe.session.user), bool(doc.require_review), reason
    )


def simulate_move(name: str, target: str, reason: str = "") -> dict[str, Any]:
    doc = _get(ITEM, name)
    check(MODULE, "read", _record(doc))
    mv = _plan(doc, target, reason)
    return {"status": mv.new_status.value, "action": mv.action}


def move_item(name: str, target: str, reason: str = "") -> dict[str, Any]:
    doc = _get(ITEM, name, lock=True)
    check(MODULE, "write", _record(doc))
    mv = _plan(doc, target, reason)
    doc.status = mv.new_status.value
    doc.return_reason = reason.strip() if mv.needs_reason else ""
    doc.save()
    write_audit(ITEM, name, "move", {"to": mv.new_status.value, "action": mv.action})
    return {"name": name, "status": mv.new_status.value, "action": mv.action}


def toggle_check(name: str, index: int, done: bool) -> dict[str, Any]:
    doc = _get(ITEM, name, lock=True)
    check(MODULE, "write", _record(doc))
    if _role(doc, frappe.session.user) not in (
        wf.Role.ASSIGNER,
        wf.Role.ASSIGNEE,
        wf.Role.CO_WORKER,
    ):
        raise PermissionDeniedError(wf.ERR_DENIED)
    cl = _checklist(doc.checklist_json)
    if not 0 <= index < len(cl):
        raise InvalidArgumentError("Mục checklist không tồn tại.")
    cl[index]["done"] = bool(done)
    doc.checklist_json = json.dumps(cl)
    doc.save()
    return {"name": name, "done": sum(1 for c in cl if c.get("done")), "total": len(cl)}


def set_due(name: str, new_due: str) -> dict[str, Any]:
    doc = _get(ITEM, name, lock=True)
    check(MODULE, "write", _record(doc))
    if not dl.can_set_due_directly(_role(doc, frappe.session.user)):
        raise PermissionDeniedError("Người làm phải xin lùi hạn.")
    doc.due_date = new_due or None
    doc.save()
    return {"name": name, "due_date": new_due}


def request_extension(name: str, new_due: str, reason: str) -> dict[str, Any]:
    doc = _get(ITEM, name, lock=True)
    check(MODULE, "write", _involved_record(doc))
    req = dl.validate_extension(
        _role(doc, frappe.session.user), doc.due_date, date.fromisoformat(new_due), reason
    )
    doc.deadline_request_json = json.dumps({"new_due": req.new_due.isoformat(), "reason": req.reason,
                                            "by": frappe.session.user})  # fmt: skip
    doc.save()
    return {"name": name, "requested": req.new_due.isoformat()}


def decide_extension(name: str, approve: bool) -> dict[str, Any]:
    doc = _get(ITEM, name, lock=True)
    check(MODULE, "write", _involved_record(doc))
    if not dl.can_decide_extension(_role(doc, frappe.session.user)):
        raise PermissionDeniedError(wf.ERR_DENIED)
    if not doc.deadline_request_json:
        raise InvalidArgumentError("Không có yêu cầu lùi hạn.")
    req = json.loads(doc.deadline_request_json)
    if approve:
        doc.due_date = req["new_due"]
    doc.deadline_request_json = ""
    doc.save()
    write_audit(ITEM, name, "extension", {"approve": bool(approve)})
    return {"name": name, "approved": bool(approve)}


def counters() -> dict[str, int]:
    check(MODULE, "read")
    rows = visible_items(_fetch_items(None))
    user = frappe.session.user
    data = []
    req_rows: list[tuple[bool, wf.Role]] = []
    mine_names: list[str] = []
    for r in rows.values():
        role = wf.role_of(user, assigner=r.get("assigned_by") or r["owner"], assignee=r.get("assignee") or "",
                          co_workers=_set(r.get("co_workers_json")), watchers=_set(r.get("watchers_json")))  # fmt: skip
        if role is wf.Role.OTHER:
            continue
        mine_names.append(r["name"])
        if wf.Status(r["status"]) not in (wf.Status.COMPLETED, wf.Status.CANCELLED):
            req_rows.append((bool(r.get("deadline_request_json")), role))
        if role is wf.Role.WATCHER:
            continue
        data.append((wf.Status(r["status"]), r.get("due_date"), role))
    c = dl.counters(data, date.today())
    return {
        "open": c.open,
        "overdue": c.overdue,
        "due_today": c.due_today,
        "waiting_my_review": c.waiting_my_review,
        "deadline_requests": dl.count_deadline_requests(req_rows),
        "tasks_with_new_comments": _new_comment_tasks(mine_names, user),
    }


def _new_comment_tasks(names: list[str], user: str) -> int:
    if not names:
        return 0
    cm = frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": ITEM,
            "comment_type": "Comment",
            "reference_name": ["in", names],
        },
        fields=["reference_name", "owner", "creation"],
        limit_page_length=5000,
    )
    seen_rows = frappe.get_all(
        ITEM,
        filters={"name": ["in", names]},
        fields=["name", "seen_json"],
        limit_page_length=len(names),
    )
    seen = {
        r["name"]: (json.loads(r["seen_json"]) if r.get("seen_json") else {}) for r in seen_rows
    }
    return dl.count_tasks_with_new_comments(
        [(c["reference_name"], c["owner"], str(c["creation"])) for c in cm], seen, user
    )
