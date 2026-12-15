"""Dịch vụ danh mục dự án: tổng quan, chi tiết (WBS/Gantt/mốc/rủi ro), rủi ro, tạo dự án theo mẫu."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, record_of, requested_modules, write_audit

from .. import ports
from ..domain import portfolio as pf
from . import project_service as base

MODULE = base.MODULE
PROJECT = base.PROJECT
ITEM = base.ITEM
RISK = "Vita Project Risk"


def _d(v: Any) -> date | None:
    return date.fromisoformat(str(v)[:10]) if v else None


def _members(raw: Any) -> list[str]:
    if not raw:
        return []
    data = json.loads(raw) if isinstance(raw, str) else raw
    return [str(x) for x in data]


def _risk_rows(project: str | None) -> list[dict[str, Any]]:
    filters = {"project": project} if project else {}
    return frappe.get_all(
        RISK,
        filters=filters,
        fields=["name", "project", "title", "description", "probability", "impact", "score",
                "status", "mitigation", "risk_owner", "modified"],
        order_by="score desc, modified desc",
        limit_page_length=500,
    )  # fmt: skip


def _risk_view(r: dict[str, Any]) -> dict[str, Any]:
    score = int(r.get("score") or pf.risk_score(r.get("probability") or 1, r.get("impact") or 1))
    nxt = [s for s in pf.RISK_STATUSES if pf.can_change_risk(r.get("status") or "Open", s)]
    return {
        "name": r["name"], "project": r.get("project"), "title": r.get("title"),
        "description": r.get("description") or "", "probability": int(r.get("probability") or 1),
        "impact": int(r.get("impact") or 1), "score": score, "level": pf.risk_level(score),
        "status": r.get("status") or "Open", "mitigation": r.get("mitigation") or "",
        "risk_owner": r.get("risk_owner") or "", "next_statuses": nxt,
    }  # fmt: skip


def overview() -> dict[str, Any]:
    """Danh mục dự án + 4 số đầu trang. Người không phải quản lý/thành viên/người tạo chỉ thấy khi có quyền COMPANY_ALL qua `check`."""
    check(MODULE, "read")
    today = date.today()
    user = frappe.session.user
    items = base.visible_items(base._fetch_items(None))
    cards: list[dict[str, Any]] = []
    for p in base.list_projects():  # đã lọc theo quyền đọc + quản lý/thành viên
        mine = [r for r in items.values() if r.get("project") == p["name"]]
        ms = [
            (r["title"], _d(r.get("due_date")), r["status"]) for r in mine if r.get("is_milestone")
        ]
        rk = [(r.get("status") or "Open", int(r.get("score") or 0)) for r in _risk_rows(p["name"])]
        doc_members = _members(frappe.db.get_value(PROJECT, p["name"], "members_json"))
        involved = user in (
            p.get("manager"),
            p.get("sponsor"),
            p.get("owner"),
            *doc_members,
        ) or any(user in (r.get("assignee"), r.get("assigned_by")) for r in mine)
        cards.append({
            "name": p["name"], "title": p["title"], "manager": p.get("manager"),
            "status": p["status"], "due_date": str(p["due_date"]) if p.get("due_date") else None,
            "progress": p["progress"], "items": len(mine),
            "done_items": sum(1 for r in mine if r["status"] == "Completed"),
            "involved": involved, **pf.project_card(milestones=ms, risks=rk, today=today),
        })  # fmt: skip
    live = [c for c in cards if c["status"] == "Open"]
    return {
        "kpi": {
            "total": len(cards), "active": len(live),
            "late_milestones": sum(int(c["late_milestones"]) for c in live),
            "high_risks": sum(int(c["high_risks"]) for c in live),
        },
        "projects": cards,
    }  # fmt: skip


def project_detail(name: str) -> dict[str, Any]:
    doc = base._get(PROJECT, name)
    if frappe.session.user in base.involved_users(doc.as_dict()):
        check(
            MODULE, "read"
        )  # quản lý/bảo trợ/thành viên đọc dự án của mình (không xét phạm vi chủ)
    else:
        check(
            MODULE,
            "read",
            rbac.Record(owner=doc.owner, department=getattr(doc, "department", None), branch=None),
        )
    today = date.today()
    rows = base._fetch_items(name)
    kids = base._children_map(rows)
    inputs = [
        pf.WbsInput(
            name=r["name"], title=r["title"], parent=r.get("parent_item"), status=r["status"],
            progress=base.pg.work_item_progress(base._item_progress(rows, r["name"], kids)),
            start=_d(r.get("start_date")), due=_d(r.get("due_date")),
            is_milestone=bool(r.get("is_milestone")), seq=str(r.get("start_date") or ""),
        )
        for r in rows.values()
    ]  # fmt: skip
    wbs = pf.build_wbs(inputs)
    user = frappe.session.user
    board = base.board(name)
    milestones = []
    for r in rows.values():
        if not r.get("is_milestone"):
            continue
        late, soon = pf.milestone_flags(_d(r.get("due_date")), r["status"], today)
        sug = (
            pf.suggest_milestone_shift(
                _d(r.get("due_date")),
                [
                    (_d(k.get("due_date")), k["status"])
                    for k in rows.values()
                    if k.get("parent_item") == r["name"]
                ],
                today,
            )
            if r["status"] not in ("Completed", "Cancelled")
            else None
        )
        milestones.append({
            "name": r["name"], "title": r["title"], "due_date": str(r["due_date"]) if r.get("due_date") else None,
            "status": r["status"], "late": late, "soon": soon, "assignee": r.get("assignee"),
            "deadline_request": json.loads(r["deadline_request_json"]) if r.get("deadline_request_json") else None,
            "can_decide": user in (r.get("assigned_by"), r.get("owner"), doc.manager, getattr(doc, "sponsor", None)),
            "suggestion": (
                {"new_due": sug.new_due.isoformat(), "late_children": sug.late_children,
                 "max_late_days": sug.max_late_days, "reason": sug.reason}
                if sug else None
            ),
        })  # fmt: skip
    milestones.sort(key=lambda m: m["due_date"] or "9999")
    return {
        "project": {
            "name": doc.name, "title": doc.title, "manager": doc.manager, "status": doc.status,
            "sponsor": getattr(doc, "sponsor", None) or "", "chat_channel": getattr(doc, "chat_channel", None) or "",
            "due_date": str(doc.due_date) if doc.due_date else None,
            "description": getattr(doc, "description", "") or "",
            "members": _members(getattr(doc, "members_json", None)),
            "progress": base.pg.project_progress([
                base._item_progress(rows, n, kids) for n, r in rows.items() if not r.get("parent_item")
            ]),
        },
        "wbs": wbs,
        "gantt": pf.gantt(wbs, today),
        "milestones": milestones,
        "risks": [_risk_view(r) for r in _risk_rows(name)],
        "board": board,
    }  # fmt: skip


# ------------------------------------------------------------ Rủi ro
def add_risk(project: str, title: str, probability: int = 3, impact: int = 3, description: str = "",
             mitigation: str = "", risk_owner: str = "") -> dict[str, Any]:  # fmt: skip
    base._get(PROJECT, project)
    check(MODULE, "write", record_of(PROJECT, project))  # phạm vi theo dự án trong DB
    if not title.strip():
        raise InvalidArgumentError("Tên rủi ro bắt buộc.")
    p, i = int(probability), int(impact)
    if not (1 <= p <= 5 and 1 <= i <= 5):
        raise InvalidArgumentError("Xác suất và tác động phải từ 1 đến 5.")
    doc = frappe.get_doc({
        "doctype": RISK, "project": project, "title": title.strip()[:140], "description": description.strip(),
        "probability": p, "impact": i, "score": pf.risk_score(p, i), "status": "Open",
        "mitigation": mitigation.strip(), "risk_owner": risk_owner or frappe.session.user,
    })  # fmt: skip
    doc.insert()
    write_audit(RISK, doc.name, "create")
    return {"name": doc.name, "score": doc.score}


def set_risk_status(name: str, status: str) -> dict[str, Any]:
    try:
        doc = frappe.get_doc(RISK, name, for_update=True)
    except frappe.DoesNotExistError as e:
        raise NotFoundError("Rủi ro không tồn tại.") from e
    check(
        MODULE,
        "write",
        record_of(PROJECT, doc.project) if doc.project else rbac.Record(owner=doc.owner or ""),
    )
    if not pf.can_change_risk(doc.status or "Open", status):
        raise InvalidArgumentError(f"Không đổi được rủi ro từ {doc.status} sang {status}.")
    doc.status = status
    doc.save()
    write_audit(RISK, name, "status", {"to": status})
    return {"name": name, "status": status}


# ------------------------------------------------------------ Tạo dự án (wizard)
def wizard_options() -> dict[str, Any]:
    check(MODULE, "read")
    return {"templates": pf.template_choices()}


def create_from_template(title: str, template: str = "blank", manager: str = "", due_date: str = "",
                         description: str = "", members: list[str] | None = None,
                         start_date: str = "", sponsor: str = "") -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    if template not in pf.WBS_TEMPLATES:
        raise InvalidArgumentError("Mẫu cấu trúc việc không hợp lệ.")
    created = base.create_project(title, manager, due_date, sponsor=sponsor)
    name = created["name"]
    frappe.db.set_value(PROJECT, name, {
        "description": description.strip(), "members_json": json.dumps(members or []),
    })  # fmt: skip
    groups = pf.WBS_TEMPLATES[template][1]
    start = _d(start_date) or date.today()
    end = _d(due_date) or start + timedelta(days=30 * max(1, len(groups)))
    span = max(1, (end - start).days)
    n = max(1, len(groups))
    count = 0
    for gi, (gname, leaves) in enumerate(groups):
        g_start = start + timedelta(days=span * gi // n)
        g_due = start + timedelta(days=span * (gi + 1) // n)
        g = base.create_item(name, gname, start_date=g_start.isoformat(), due_date=g_due.isoformat(),
                             is_milestone=True)  # fmt: skip
        count += 1
        for leaf in leaves:
            base.create_item(name, leaf, parent_item=g["name"], start_date=g_start.isoformat(),
                             due_date=g_due.isoformat())  # fmt: skip
            count += 1
    return {"name": name, "items": count}


# ------------------------------------------------------------ Kênh chat dự án
def open_project_channel(project: str) -> dict[str, Any]:
    """Kênh chat riêng của dự án: người quản lý/bảo trợ/thành viên (hoặc người đọc được dự án) mở; thành viên được đồng bộ."""
    doc = base._get(PROJECT, project)
    user = frappe.session.user
    d = doc.as_dict()
    if user in base.involved_users(d):
        check(MODULE, "read")
    else:
        check(MODULE, "read", record_of(PROJECT, project))
    members = sorted(base.involved_users(d))
    channel = ports.project_channel_port(requested_modules()).ensure_channel(
        project, str(doc.title), members, str(getattr(doc, "chat_channel", "") or "")
    )
    if not channel:
        raise InvalidArgumentError("Chat nội bộ đang tắt: không có kênh dự án.")
    if channel != (getattr(doc, "chat_channel", "") or ""):
        frappe.db.set_value(PROJECT, project, "chat_channel", channel)
        write_audit(PROJECT, project, "chat_channel", {"channel": channel})
    return {"channel": channel, "members": members}
