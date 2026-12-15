"""Thông báo nội bộ ad hoc + xác nhận đã đọc (thay NVM Announcement / Announcement Receipt).

Soạn và đăng: quyền `create` của mod_hrm_comp (nhân sự/quản lý). Mọi nhân viên có quyền `read` xem thông báo
dành cho mình và tự xác nhận đã đọc (mỗi người một lần, idempotent). Báo cáo ai chưa đọc cần `export`.
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import announcement as an
from . import common as c

ANN = "Vita Announcement"
RECEIPT = "Vita Announcement Receipt"
ROUTE = "/vita/hrm/announcements"
_FIELDS = [
    "name",
    "title",
    "content",
    "require_ack",
    "published",
    "audience",
    "published_at",
    "owner",
]


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _my_positions() -> tuple[str | None, set[str]]:
    emp = c.current_employee()
    if emp is None:
        return None, set()
    pos = {_s(frappe.db.get_value("Employee", emp, "designation"))} - {""}
    return emp, pos


def _load(name: str) -> Any:
    try:
        return frappe.get_doc(ANN, name)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{ANN} {name} not found") from e


def _row(d: Any, read: bool | None = None) -> dict[str, Any]:
    g = d.get if isinstance(d, dict) else lambda k: getattr(d, k, None)
    out = {
        "name": _s(g("name")), "title": _s(g("title")), "content": _s(g("content")),
        "require_ack": bool(g("require_ack")), "published": bool(g("published")),
        "audience": _s(g("audience")), "published_at": _s(g("published_at"))[:16],
        "author": _s(g("owner")),
    }  # fmt: skip
    if read is not None:
        out["read"] = read
    return out


def create(title: str, content: str, require_ack: Any = 1, audience: str = "") -> dict[str, Any]:
    check(c.M, "create")
    try:
        t, b = an.clean_title(title), an.clean_body(content)
    except ValueError as e:
        raise InvalidArgumentError(str(e)) from e
    aud = _s(audience).strip()
    if aud and not frappe.db.exists("Designation", aud):
        raise InvalidArgumentError("AUDIENCE_UNKNOWN")
    doc = frappe.get_doc({"doctype": ANN, "title": t, "content": b, "require_ack": 1 if require_ack in (1, "1", True, "true") else 0,
                          "published": 0, "audience": aud})  # fmt: skip
    doc.insert()
    write_audit(ANN, doc.name, "create", {"audience": aud})
    return _row(doc)


def _recipients(audience: str) -> list[str]:
    flt: dict[str, Any] = {"status": "Active"}
    if audience:
        flt["designation"] = audience
    return [_s(u) for u in frappe.get_all("Employee", filters=flt, pluck="user_id") if u]


def publish(name: str) -> dict[str, Any]:
    check(c.M, "create")
    doc = _load(name)
    if doc.published:
        return {**_row(doc), "recipients": 0}
    doc.published = 1
    doc.published_at = frappe.utils.now_datetime()
    doc.save(ignore_permissions=True)
    users = [u for u in _recipients(_s(doc.audience)) if u != frappe.session.user]
    sent = notify.notify(
        users,
        "announcement",
        f"Thông báo: {doc.title}",
        an.clean_title(doc.title),
        ROUTE,
        dedupe_key=f"ann:{name}",
    )
    write_audit(ANN, name, "publish", {"recipients": sent})
    return {**_row(doc), "recipients": sent}


def _read_names(user: str) -> set[str]:
    return {
        _s(x)
        for x in frappe.get_all(
            RECEIPT, filters={"read_user": user}, pluck="announcement", ignore_permissions=True
        )
    }


def list_mine() -> list[dict[str, Any]]:
    """Thông báo đã đăng dành cho tôi (kèm cờ đã đọc), mới nhất trước."""
    check(c.M, "read")
    _, positions = _my_positions()
    mine = _read_names(frappe.session.user)
    rows = frappe.get_all(
        ANN,
        filters={"published": 1},
        fields=_FIELDS,
        order_by="published_at desc",
        limit_page_length=200,
        ignore_permissions=True,
    )
    return [
        _row(r, _s(r["name"]) in mine)
        for r in rows
        if an.is_audience(_s(r.get("audience")), positions)
    ]


def list_manage() -> list[dict[str, Any]]:
    """Mọi thông báo (cả bản nháp) kèm số liệu đọc; cần quyền soạn."""
    check(c.M, "create")
    out = []
    for r in frappe.get_all(
        ANN,
        fields=_FIELDS,
        order_by="modified desc",
        limit_page_length=200,
        ignore_permissions=True,
    ):
        total = len(_recipients(_s(r.get("audience")))) if r.get("published") else 0
        read = frappe.db.count(RECEIPT, {"announcement": r["name"]}) if r.get("published") else 0
        out.append(
            {
                **_row(r),
                "recipients": total,
                "read_count": read,
                "percent_read": an.percent(read, total),
            }
        )
    return out


def acknowledge(name: str) -> dict[str, Any]:
    check(c.M, "read")
    doc = _load(name)
    _, positions = _my_positions()
    if not doc.published or not an.is_audience(_s(doc.audience), positions):
        raise NotFoundError("ANNOUNCEMENT_NOT_VISIBLE")
    user = frappe.session.user
    if frappe.db.exists(RECEIPT, {"announcement": name, "read_user": user}):
        return {"name": name, "created": False}
    frappe.get_doc(
        {
            "doctype": RECEIPT,
            "announcement": name,
            "read_user": user,
            "read_at": frappe.utils.now_datetime(),
        }
    ).insert(ignore_permissions=True)
    return {"name": name, "created": True}


def unread_report(name: str) -> dict[str, Any]:
    check(c.M, "export")
    doc = _load(name)
    aud = _s(doc.audience)
    flt: dict[str, Any] = {"status": "Active"}
    if aud:
        flt["designation"] = aud
    emps = frappe.get_all(
        "Employee", filters=flt, fields=["name", "employee_name", "user_id", "designation"]
    )
    readers = {
        _s(x)
        for x in frappe.get_all(
            RECEIPT, filters={"announcement": name}, pluck="read_user", ignore_permissions=True
        )
    }
    unread = [
        {"employee": _s(e.name), "name": _s(e.employee_name), "position": _s(e.designation)}
        for e in emps
        if _s(e.user_id) not in readers
    ]
    total = len(emps)
    return {
        "name": name,
        "required": total,
        "read": total - len(unread),
        "percent_read": an.percent(total - len(unread), total),
        "people": unread,
    }
