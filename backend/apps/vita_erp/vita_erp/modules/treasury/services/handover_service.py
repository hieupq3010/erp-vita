# ruff: noqa: E501
"""Bàn giao tiền thủ kho cho chủ hàng (ORM Frappe). Quy tắc ở domain/handover.py; quyền kiểm ở server."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import action_predicate, active_employee, check, write_audit

from ..domain import handover as ho
from ..domain.shift import HandoverItem

M = "mod_treasury"
DOC = "Vita Cash Handover"
D = Decimal


def _money(v: Any, label: str) -> Decimal:
    try:
        d = D(str(v if v not in (None, "") else 0))
    except InvalidOperation as e:
        raise InvalidArgumentError(f"{label} không hợp lệ") from e
    if not d.is_finite():
        raise InvalidArgumentError(f"{label} không hợp lệ")
    return d


def _items(raw: Any) -> list[HandoverItem]:
    if not isinstance(raw, list):
        raise InvalidArgumentError("Cần danh sách khoản bàn giao")
    return [
        HandoverItem(str(r.get("job", "")).strip(), _money(r.get("amount"), "Số tiền")) for r in raw
    ]


def _row(d: Any) -> dict[str, Any]:
    return {
        "name": d["name"],
        "warehouse": d["warehouse"],
        "owner_party": d["owner_party"],
        "keeper": d["keeper"],
        "receiver": d["receiver"],
        "total": str(d["total"] or 0),
        "ship_advance": str(d["ship_advance"] or 0),
        "net_amount": str(d["net_amount"] or 0),
        "status": d["status"],
        "photo_ref": d.get("photo_ref") or "",
        "note": d.get("note") or "",
        "confirmed_at": str(d.get("confirmed_at") or ""),
        "creation": str(d.get("creation") or ""),
    }


def _scope_of(user: str) -> dict[str, Any]:
    emp = active_employee(user, ["department", "branch"])
    if not emp:
        return {}
    return {"department": getattr(emp, "department", None), "branch": getattr(emp, "branch", None)}


def create_handover(
    warehouse: str, owner_party: str, items: Any, ship_advance: str, receiver: str, note: str = ""
) -> dict[str, Any]:
    check(M, "create")
    keeper = str(frappe.session.user)
    if not frappe.db.exists("User", receiver):
        raise InvalidArgumentError("Người nhận không tồn tại")
    parsed = _items(items)
    total, advance, net = ho.build(
        "new", owner_party, parsed, _money(ship_advance, "Phí ship ứng"), keeper, receiver
    )
    doc = frappe.get_doc(
        {
            "doctype": DOC,
            "warehouse": warehouse.strip()[:140],
            "owner_party": owner_party.strip()[:140],
            "keeper": keeper,
            "receiver": receiver,
            "items_json": json.dumps([{"job": i.job, "amount": str(i.amount)} for i in parsed]),
            "total": str(total),
            "ship_advance": str(advance),
            "net_amount": str(net),
            "status": ho.PENDING,
            **_scope_of(keeper),
            "note": note.strip()[:500],
        }
    ).insert(ignore_permissions=True)
    write_audit(DOC, doc.name, "create", {"total": str(total), "owner": owner_party})
    return {"name": doc.name, "net_amount": str(net)}


def _load(name: str) -> Any:
    if not frappe.db.exists(DOC, name):
        raise NotFoundError("handover")
    return frappe.get_doc(DOC, name, for_update=True)


def confirm_handover(name: str, photo_ref: str) -> dict[str, Any]:
    check(M, "write")
    d = _load(name)
    ho.confirm(d.status, d.keeper, d.receiver, str(frappe.session.user), photo_ref)
    d.status, d.photo_ref = ho.CONFIRMED, photo_ref
    d.confirmed_by, d.confirmed_at = frappe.session.user, frappe.utils.now()
    d.save(ignore_permissions=True)
    write_audit(DOC, name, "confirm", {"net": str(d.net_amount)})
    return {"name": name, "status": d.status}


def cancel_handover(name: str) -> dict[str, Any]:
    check(M, "write")
    d = _load(name)
    ho.cancel(d.status, d.keeper, str(frappe.session.user))
    d.status = ho.CANCELLED
    d.save(ignore_permissions=True)
    write_audit(DOC, name, "cancel", {})
    return {"name": name, "status": d.status}


def list_handovers(status: str = "") -> dict[str, Any]:
    """Phiếu gần đây (lọc theo scope ma trận) và tổng theo chủ hàng: chờ xác nhận / đã xác nhận / phí ship ứng."""
    check(M, "read")
    allow = action_predicate(M, "read")
    filters: dict[str, Any] = {"status": status} if status else {}
    rows = frappe.get_all(
        DOC,
        filters=filters,
        fields=["*"],
        order_by="creation desc",
        limit_page_length=200,
    )
    rows = [
        r
        for r in rows
        if allow(
            rbac.Record(
                owner=r.get("keeper"), department=r.get("department"), branch=r.get("branch")
            )
        )
    ]
    by_owner: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        g = by_owner.setdefault(
            r["owner_party"], {"pending": D(0), "confirmed": D(0), "advance": D(0)}
        )
        if r["status"] == ho.PENDING:
            g["pending"] += D(str(r["net_amount"] or 0))
            g["advance"] += D(str(r["ship_advance"] or 0))
        elif r["status"] == ho.CONFIRMED:
            g["confirmed"] += D(str(r["net_amount"] or 0))
    return {
        "items": [_row(r) for r in rows],
        "by_owner": [
            {"owner_party": k, **{a: str(b) for a, b in v.items()}}
            for k, v in sorted(by_owner.items())
        ],
    }


def options() -> dict[str, Any]:
    """Chủ hàng (Customer) và người nhận (User đang bật, khác chính mình) để chọn trong form."""
    check(M, "create")
    owners = frappe.get_all("Customer", fields=["name"], order_by="name asc", limit_page_length=500)
    users = frappe.get_all(
        "User", filters={"enabled": 1}, fields=["name", "full_name"], limit_page_length=500
    )
    me = frappe.session.user
    return {
        "owners": [o["name"] for o in owners],
        "receivers": [
            {"value": u["name"], "label": u.get("full_name") or u["name"]}
            for u in users
            if u["name"] not in (me, "Guest", "Administrator")
        ],
    }
