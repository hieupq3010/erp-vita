"""Đơn nghỉ phép: danh sách theo tab, chi tiết, nháp (tạo/sửa/xóa), tùy chọn. Quyết định ở `domain/request_view`."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import can, check, write_audit

from ..domain import request_view as rv
from ..domain.handover import parse_items
from ..domain.leave import LEAVE_TYPES, leave_days, resolve_chain
from .common import MODULE, current_employee, own_record, parse_date, to_flag
from .leave_service import (
    REQUEST_DT,
    balance_numbers,
    balance_row,
    load_chain_config,
    load_settings,
)
from .logic import draws_balance, leave_year

APPROVAL_DT = "Vita Approval Request"
_FIELDS = ["name", "employee", "leave_type", "from_date", "to_date", "from_half", "to_half", "days", "status", "owner",
           "department", "branch", "modified", "handover_to", "handover_note", "handover_json", "handover_returned"]  # fmt: skip


def _record(r: Any) -> rbac.Record:
    return rbac.Record(owner=r["owner"], department=r.get("department"), branch=r.get("branch"))


def _allowed(action: str, r: Any) -> bool:
    return can(MODULE, action, _record(r))


def _employee_name(code: str) -> str:
    return str(frappe.db.get_value("Employee", code, "employee_name") or code)


def _view(r: Any) -> dict[str, Any]:
    return {
        "name": r["name"], "employee": r["employee"], "employee_name": _employee_name(r["employee"]),
        "leave_type": r["leave_type"], "from_date": str(r["from_date"]), "to_date": str(r["to_date"]),
        "from_half": bool(r.get("from_half")), "to_half": bool(r.get("to_half")),
        "days": str(r.get("days") or 0), "status": r["status"], "owner": r["owner"],
    }  # fmt: skip


def leave_options() -> dict[str, Any]:
    """Loại nghỉ, quỹ phép còn lại và chuỗi duyệt của người đang đăng nhập."""
    emp = current_employee()
    check(MODULE, "read", own_record(emp))
    s = load_settings()
    year = frappe.utils.getdate().year
    nums = balance_numbers(
        balance_row(emp.name, year, lock=False, create=False), s, frappe.utils.getdate(), year
    )
    chain = resolve_chain(
        emp.name, emp.designation or "", emp.department or "", load_chain_config()
    )
    return {
        "leave_types": [{"value": t, "draws_balance": draws_balance(t, s)} for t in LEAVE_TYPES],
        "remaining": str(nums["remaining"]), "year": year,
        "chain": [{"code": c, "label": rv.step_label(c)} for c in chain],
        "can_create": _allowed("create", {"owner": frappe.session.user, "department": emp.department, "branch": emp.branch}),
    }  # fmt: skip


def list_requests(scope: str = "mine") -> dict[str, Any]:
    """mine: đơn của tôi | waiting: đơn chờ tôi duyệt | all: mọi đơn tôi được xem. Quyền kiểm theo từng dòng."""
    if scope not in rv.SCOPES:
        raise InvalidArgumentError("Tab không hợp lệ.")
    check(MODULE, "read")
    me = frappe.session.user
    filters: dict[str, Any] = (
        {"owner": me} if scope == "mine" else ({"status": rv.PENDING} if scope == "waiting" else {})
    )
    rows = frappe.get_all(
        REQUEST_DT, filters=filters, fields=_FIELDS, order_by="modified desc", limit_page_length=300
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        if scope == "waiting":
            if r["owner"] == me or not _allowed("approve", r):
                continue
        elif scope == "all" and r["owner"] != me and not _allowed("read", r):
            continue
        out.append(_view(r))
    return {"scope": scope, "rows": out, "counts": {"total": len(out)}}


def request_detail(name: str) -> dict[str, Any]:
    found = frappe.get_all(REQUEST_DT, filters={"name": name}, fields=_FIELDS, limit_page_length=1)
    if not found:
        raise NotFoundError(f"{REQUEST_DT} {name} not found")
    r = found[0]
    me = frappe.session.user
    if r["owner"] != me:
        check(MODULE, "read", _record(r))
    emp = frappe.get_doc("Employee", r["employee"])
    chain = resolve_chain(
        emp.name, emp.designation or "", emp.department or "", load_chain_config()
    )
    approved = 0
    appr = frappe.get_all(
        APPROVAL_DT,
        filters={"ref_doctype": REQUEST_DT, "ref_name": name},
        fields=["current_level"],
        limit_page_length=1,
    )
    if appr:
        approved = min(len(chain), int(appr[0].get("current_level") or 0))
    act = rv.request_actions(
        r["status"], is_owner=r["owner"] == me,
        can_approve=_allowed("approve", r), can_cancel=_allowed("cancel", r),
    )  # fmt: skip
    return {
        **_view(r),
        "handover": {"to": r.get("handover_to") or "", "note": r.get("handover_note") or "",
                     "items": len(parse_items(r.get("handover_json"))), "returned": bool(r.get("handover_returned"))},
        "chain": [{"code": s.code, "label": s.label, "state": s.state} for s in rv.chain_progress(chain, r["status"], approved)],
        "actions": {"edit": act.edit, "delete": act.delete, "submit": act.submit, "approve": act.approve, "cancel": act.cancel},
    }  # fmt: skip


def save_draft(
    leave_type: str,
    from_date: Any,
    to_date: Any,
    from_half: Any = 0,
    to_half: Any = 0,
    name: str = "",
) -> dict[str, Any]:
    """Tạo hoặc sửa đơn nháp của chính mình. Không giữ chỗ quỹ phép; chỉ kiểm khoảng ngày và loại nghỉ."""
    emp = current_employee()
    check(MODULE, "create", own_record(emp))
    if leave_type not in LEAVE_TYPES:
        raise InvalidArgumentError("Loại nghỉ không hợp lệ.")
    fd, td = parse_date(from_date), parse_date(to_date)
    days = leave_days(
        fd, td, to_flag(from_half), to_flag(to_half)
    )  # ValueError -> 400 qua map_errors
    if days <= 0:
        raise InvalidArgumentError("Khoảng ngày không có ngày làm việc.")
    values = {"leave_type": leave_type, "from_date": fd, "to_date": td, "from_half": int(to_flag(from_half)),
              "to_half": int(to_flag(to_half)), "days": float(days)}  # fmt: skip
    leave_year(fd, td)  # nghỉ vắt qua hai năm bị từ chối sớm
    if name:
        doc = frappe.get_doc(REQUEST_DT, name, for_update=True)
        if doc.owner != frappe.session.user or doc.status != rv.DRAFT:
            raise PermissionDeniedError("Chỉ sửa được đơn nháp của chính bạn.")
        for k, v in values.items():
            setattr(doc, k, v)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": REQUEST_DT, "employee": emp.name, "status": rv.DRAFT,
                              "department": emp.department, "branch": emp.branch, **values})  # fmt: skip
        doc.insert(ignore_permissions=True)
    write_audit(REQUEST_DT, doc.name, "save_draft")
    return {"name": doc.name, "status": rv.DRAFT, "days": str(days)}


def delete_draft(name: str) -> dict[str, Any]:
    doc = frappe.get_doc(REQUEST_DT, name, for_update=True)
    if not rv.can_delete_draft(doc.status, doc.owner == frappe.session.user):
        raise PermissionDeniedError("Chỉ xóa được đơn nháp của chính bạn.")
    check(
        MODULE, "create", rbac.Record(owner=doc.owner, department=doc.department, branch=doc.branch)
    )
    frappe.delete_doc(REQUEST_DT, name, ignore_permissions=True, force=True)
    write_audit(REQUEST_DT, name, "delete_draft")
    return {"name": name, "deleted": True}
