"""Hồ sơ gói thầu: tạo, xem đầy đủ/rút gọn, sửa, người phụ trách + quan sát, giao việc theo mẫu.

Mọi đọc/ghi dữ liệu gói thầu đi qua `FrappeTenderPort` (kanban) và DocType "Vita Tender Package*".
Việc con liên kết sang mod_projects qua `WorkItemPort` (vita_core.contracts), không import chéo.
"""

# ruff: noqa: E501
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.contracts import TenderRef
from vita_erp.vita_core.errors import NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.ports_registry import get_ports

from ..domain import kanban as kb
from ..domain import package as pk
from .frappe_tender_port import DOCTYPE, FrappeTenderPort

MODULE = "mod_tender_kanban"
TASK = "Vita Tender Package Task"
WATCHER = "Vita Tender Package Watcher"


def _port() -> FrappeTenderPort:
    return FrappeTenderPort()


def _rec() -> rbac.Record:
    return rbac.Record(owner=frappe.session.user)


def _level(card: kb.TenderCard, port: FrappeTenderPort) -> str:
    return kb.view_level(
        card, frappe.session.user, can_write=port.can_write(card.name, frappe.session.user)
    )


def _s(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def _card_json(c: kb.TenderCard) -> dict[str, Any]:
    d = asdict(c)
    d["watchers"] = sorted(c.watchers)
    d["task_assignees"] = sorted(c.task_assignees)
    d["bid_value"], d["guarantee_amount"] = _s(c.bid_value), _s(c.guarantee_amount)
    d["bid_close"] = c.bid_close.isoformat() if c.bid_close else None
    d["guarantee_expiry"] = c.guarantee_expiry.isoformat() if c.guarantee_expiry else None
    return d


def _tasks(name: str) -> list[dict[str, Any]]:
    rows = frappe.get_all(
        TASK,
        filters={"package": name},
        fields=["name", "title", "assignee", "due_date", "work_item"],
        order_by="creation asc",
    )
    return [
        {
            "name": r.name,
            "title": r.title,
            "assignee": r.assignee,
            "due_date": str(r.due_date) if r.due_date else None,
            "work_item": r.work_item or "",
        }
        for r in rows
    ]


def create_package(fields: dict[str, Any]) -> dict[str, Any]:
    check(MODULE, "create", _rec())
    f = pk.clean_fields(fields, creating=True)
    status = kb.S_INVITE
    doc = frappe.get_doc({
        "doctype": DOCTYPE, "status": status, "giai_doan": kb.giai_doan_of(status),
        "handler": frappe.session.user, "phu_trach": frappe.session.user,
        **{k: (str(v) if isinstance(v, Decimal) else v) for k, v in f.items()},
    })  # fmt: skip
    doc.insert()
    write_audit(DOCTYPE, doc.name, "create", {"customer": f["customer"]})
    return {"name": doc.name, "status": status}


def package_detail(name: str) -> dict[str, Any]:
    """Xem đầy đủ cho phụ trách/quản lý/quan sát; rút gọn (ẩn giá trị, bảo lãnh, giá đối thủ) cho người chỉ làm việc con."""
    check(MODULE, "read", _rec())
    port = _port()
    if not frappe.db.exists(DOCTYPE, name):
        raise NotFoundError(f"gói thầu {name} không tồn tại")
    card = port.get_card(name)
    level = _level(card, port)
    if level == "none":
        raise PermissionDeniedError("Bạn không có quyền xem gói thầu này.")
    shown = kb.redact(card) if level == "brief" else card
    today = date.today()
    lab = kb.deadline_label(shown, today)
    mine_tasks = [
        t for t in _tasks(name) if level == "full" or t["assignee"] == frappe.session.user
    ]
    log = frappe.get_all(
        "Comment",
        filters={"reference_doctype": DOCTYPE, "reference_name": name, "comment_type": "Info"},
        fields=["content", "creation"],
        order_by="creation desc",
        limit_page_length=30,
    )
    return {
        **_card_json(shown), "level": level, "can_write": port.can_write(name, frappe.session.user),
        "column": kb.column_of(card.status), "deadline": {"kind": lab.kind, "text": lab.text},
        "sla": kb.sla_bucket(shown.bid_close, today), "tasks": mine_tasks,
        "activity": [{"at": str(r.creation), "text": r.content} for r in log] if level == "full" else [],
        "limits": {"watchers": pk.MAX_WATCHERS, "tasks": pk.MAX_TASKS, "title": pk.MAX_TITLE},
        "links": [{"doctype": DOCTYPE, "name": name}],
    }  # fmt: skip


def update_package(name: str, fields: dict[str, Any]) -> dict[str, Any]:
    check(MODULE, "write", _rec())
    port = _port()
    if not port.can_write(name, frappe.session.user):
        raise PermissionDeniedError("Bạn không có quyền sửa gói thầu này.")
    f = pk.clean_fields(fields, creating=False)
    doc = frappe.get_doc(DOCTYPE, name, for_update=True)
    for k, v in f.items():
        setattr(doc, k, str(v) if isinstance(v, Decimal) else v)
    doc.save()
    write_audit(DOCTYPE, name, "update", {"fields": sorted(f)})
    return {"name": name, "updated": sorted(f)}


def set_people(name: str, phu_trach: str, handler: str, watchers: list[str]) -> dict[str, Any]:
    """Người phụ trách + quan sát (<= 30, bỏ trùng, bỏ người đã phụ trách)."""
    check(MODULE, "write", _rec())
    port = _port()
    if not port.can_write(name, frappe.session.user):
        raise PermissionDeniedError("Bạn không có quyền đổi người phụ trách.")
    clean = pk.clean_watchers(watchers, exclude=(phu_trach, handler))
    doc = frappe.get_doc(DOCTYPE, name, for_update=True)
    if phu_trach:
        doc.phu_trach = phu_trach
    if handler:
        doc.handler = handler
    doc.set("watchers", [])
    for u in clean:
        doc.append("watchers", {"user": u})
    doc.save()
    write_audit(DOCTYPE, name, "people", {"watchers": len(clean)})
    return {"name": name, "watchers": clean, "phu_trach": doc.phu_trach, "handler": doc.handler}


def task_templates(name: str) -> list[dict[str, str]]:
    check(MODULE, "read", _rec())
    card = _port().get_card(name)
    return pk.template_tasks(card.status, card.giai_doan, date.today())


def create_tasks(name: str, rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Giao việc cho gói thầu (<= 20 dòng); mỗi dòng cũng thành Việc ở mod_projects nếu module đang bật."""
    check(MODULE, "write", _rec())
    port = _port()
    if not port.can_write(name, frappe.session.user):
        raise PermissionDeniedError("Bạn không có quyền giao việc cho gói thầu này.")
    drafts = pk.clean_tasks(rows)
    work = get_ports().work_items
    created: list[dict[str, str]] = []
    for t in drafts:
        wi = work.create_work_item(
            t.title, t.assignee, t.due_date.isoformat() if t.due_date else "", DOCTYPE, name
        )
        doc = frappe.get_doc({"doctype": TASK, "package": name, "title": t.title, "assignee": t.assignee or None,
                              "due_date": t.due_date, "work_item": wi or None})  # fmt: skip
        doc.insert()
        created.append({"name": doc.name, "work_item": wi})
    write_audit(DOCTYPE, name, "tasks", {"count": len(created)})
    return {"name": name, "created": created}


def packages_for_customer(customer: str) -> list[dict[str, Any]]:
    check(MODULE, "read", _rec())
    return [
        {"name": r.name, "tender_name": r.tender_name, "customer": r.customer, "status": r.status,
         "giai_doan": r.giai_doan, "bid_close": r.bid_close.isoformat() if r.bid_close else None}
        for r in TenderLinkAdapter().packages_for_customer(customer)
    ]  # fmt: skip


class TenderLinkAdapter:
    """TenderLinkPort: chỉ trả gói thầu người gọi được phép thấy (full/brief), không lộ số tiền."""

    def packages_for_customer(self, customer: str) -> Sequence[TenderRef]:
        port = _port()
        out: list[TenderRef] = []
        for c in port.list_cards():
            if c.customer != customer or _level(c, port) == "none":
                continue
            out.append(
                TenderRef(c.name, c.tender_name, c.customer, c.status, c.giai_doan, c.bid_close)
            )
        return out


def tender_link_port() -> TenderLinkAdapter:
    return TenderLinkAdapter()
