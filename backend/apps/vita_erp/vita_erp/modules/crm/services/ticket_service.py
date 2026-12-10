"""Phiếu kỹ thuật dịch vụ (NVM Service Ticket): tạo, giao kỹ thuật viên, xử lý, đóng.

Quyết định 2026-12-10: phiếu thuộc mod_crm (chăm sóc sau bán, gắn với khách và deal) thay vì module
mới; kỹ thuật viên được giao có quyền đọc và cập nhật phiếu của mình dù Data Scope là OWN_ONLY.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify, rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import action_predicate, can, can_user, check, write_audit

from ..domain import ticket as tk
from . import customer_scope as cs

MODULE = "mod_crm"
TICKET = "Vita Service Ticket"
_FIELDS = ["name", "customer", "subject", "ticket_type", "priority", "status", "technician", "device", "scheduled_on",
           "description", "resolution", "resolved_on", "deal", "owner", "department", "branch", "modified"]  # fmt: skip


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _rec(r: Any) -> rbac.Record:
    g = r.get if isinstance(r, dict) else lambda k: getattr(r, k, None)
    return rbac.Record(owner=g("owner"), department=g("department"), branch=g("branch"))


def _row(r: Any) -> dict[str, Any]:
    g = r.get if isinstance(r, dict) else lambda k: getattr(r, k, None)
    out = {k: _s(g(k)) for k in _FIELDS if k not in ("department", "branch")}
    out["scheduled_on"] = out["scheduled_on"][:10]
    out["resolved_on"] = out["resolved_on"][:10]
    return out


def _load(name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(TICKET, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{TICKET} {name} not found") from e


def _allowed(doc: Any, action: str) -> bool:
    """Quyền ma trận trên bản ghi; hoặc là kỹ thuật viên được giao (chỉ đọc/ghi phiếu của mình)."""
    if can(MODULE, action, _rec(doc)):
        return True
    return (
        _s(doc.technician) == frappe.session.user
        and action in ("read", "write")
        and can(MODULE, "read")
    )


def _require(doc: Any, action: str) -> None:
    if not _allowed(doc, action):
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("OUT_OF_SCOPE")


def create(fields: dict[str, Any]) -> dict[str, Any]:
    check(MODULE, "create")
    new = tk.clean_new(fields, date.today())
    cs.require_customer_visible(new.customer)
    from .customer_ops_service import _stamp

    doc = frappe.get_doc({"doctype": TICKET, "customer": new.customer, "subject": new.subject, "ticket_type": new.ticket_type,
                          "priority": new.priority, "description": new.description, "device": new.device,
                          "scheduled_on": new.scheduled_on, "deal": _s(fields.get("deal"))[:140], "status": "NEW", **_stamp()})  # fmt: skip
    doc.insert()
    write_audit(TICKET, doc.name, "create", {"customer": new.customer, "type": new.ticket_type})
    return {**_row(doc), "next": tk.next_states(_s(doc.status))}


def list_tickets(scope: str = "all", status: str = "", customer: str = "") -> list[dict[str, Any]]:
    """scope: all (trong Data Scope) | mine (tôi được giao) | opened (tôi tạo)."""
    check(MODULE, "read")
    if scope not in ("all", "mine", "opened"):
        raise InvalidArgumentError("Phạm vi không hợp lệ")
    flt: dict[str, Any] = {}
    if status:
        flt["status"] = status
    if customer:
        flt["customer"] = customer
    rows = frappe.get_all(
        TICKET, filters=flt, fields=_FIELDS, order_by="modified desc", limit_page_length=500
    )
    allow = action_predicate(MODULE, "read")
    me = frappe.session.user
    out = []
    for r in rows:
        mine = _s(r.get("technician")) == me
        if not (allow(_rec(r)) or mine):
            continue
        if scope == "mine" and not mine:
            continue
        if scope == "opened" and r["owner"] != me:
            continue
        out.append(_row(r))
    return out


def get_ticket(name: str) -> dict[str, Any]:
    doc = _load(name)
    _require(doc, "read")
    return {**_row(doc), "next": tk.next_states(_s(doc.status))}


def set_status(
    name: str, new_status: str, technician: str = "", resolution: str = ""
) -> dict[str, Any]:
    doc = _load(name, lock=True)
    _require(doc, "write")
    cur, tech = _s(doc.status), _s(technician).strip() or _s(doc.technician)
    manager = can(MODULE, "approve", _rec(doc))
    if new_status in ("ASSIGNED", "CLOSED") and not manager:
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("Chỉ quản lý mới giao việc hoặc đóng phiếu")
    if (
        new_status in ("IN_PROGRESS", "RESOLVED")
        and not manager
        and _s(doc.technician) != frappe.session.user
    ):
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("Chỉ kỹ thuật viên được giao mới xử lý phiếu")
    res = _s(resolution).strip() or _s(doc.resolution)
    tk.check_transition(cur, new_status, tech, res)
    if new_status == "ASSIGNED":
        if not frappe.db.exists("User", tech) or not can_user(tech, MODULE, "read"):
            raise InvalidArgumentError("Kỹ thuật viên không hợp lệ hoặc không có quyền xem phiếu")
        doc.technician = tech
    doc.status = new_status
    if new_status == "RESOLVED":
        doc.resolution = res[:1000]
        doc.resolved_on = date.today()
    if new_status == "IN_PROGRESS" and cur == "RESOLVED":
        doc.resolved_on = None
    doc.save(ignore_permissions=True)
    write_audit(TICKET, name, "status", {"from": cur, "to": new_status, "technician": tech})
    route = f"/vita/crm/tickets?open={quote(name, safe='')}"
    if new_status == "ASSIGNED":
        notify.notify(
            [tech],
            "ticket.assigned",
            f"Phiếu kỹ thuật mới: {doc.subject}",
            doc.customer,
            route,
            dedupe_key=f"tk-assign:{name}:{tech}",
        )
    elif new_status == "RESOLVED":
        notify.notify(
            [_s(doc.owner)],
            "ticket.resolved",
            f"Phiếu kỹ thuật đã xử lý: {doc.subject}",
            res[:200],
            route,
            dedupe_key=f"tk-res:{name}",
        )
    return {**_row(doc), "next": tk.next_states(_s(doc.status))}
