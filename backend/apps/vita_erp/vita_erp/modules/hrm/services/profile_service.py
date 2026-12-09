# ruff: noqa: E501
"""Hồ sơ nhân viên: xem, admin sửa (quyền `edit_profile`), chuyển và bổ nhiệm vị trí."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import (
    caller_grants,
    can,
    check,
    grants_of,
    is_system_manager,
    write_audit,
)

from ..domain import profile as pf
from ..domain import request_view as rv
from ..domain.leave import resolve_chain
from .common import MODULE, current_employee
from .leave_service import load_chain_config

EMP = "Employee"
POS = "Vita Employee Position"
_FIELDS = ["name", "employee_name", "designation", "department", "branch", "reports_to", "user_id", "status",
           "date_of_joining", "company_email", "personal_email", "cell_number"]  # fmt: skip


def _employee(name: str) -> Any:
    rows = frappe.get_all(EMP, filters={"name": name}, fields=_FIELDS, limit_page_length=1)
    if not rows:
        raise NotFoundError(f"{EMP} {name} not found")
    return rows[0]


def _record(e: Any) -> rbac.Record:
    return rbac.Record(
        owner=e.get("user_id") or "", department=e.get("department"), branch=e.get("branch")
    )


def _allowed(action: str, e: Any) -> bool:
    return can(MODULE, action, _record(e))


def _require_position_within_caller(designation: str) -> None:
    """Chống leo thang: chỉ gán vị trí có tập quyền ma trận nằm trọn trong quyền người gọi.
    Vị trí cấp cao hơn (có quyền/scope người gọi không có) cần System Manager."""
    if is_system_manager():
        return
    excess = pf.exceeds_caller(grants_of([designation]), caller_grants())
    if excess:
        raise PermissionDeniedError(
            "Vị trí này có quyền cao hơn quyền của bạn, cần System Manager: "
            + ", ".join(excess[:5])
        )


def _pos_rows(user: str) -> list[dict[str, Any]]:
    if not user:
        return []
    return frappe.get_all(
        POS,
        filters={"user": user},
        fields=["name", "designation", "selected"],
        limit_page_length=50,
    )


def _view(e: Any) -> dict[str, Any]:
    boss = None
    if e.get("reports_to"):
        b = frappe.get_all(
            EMP,
            filters={"name": e["reports_to"]},
            fields=["name", "employee_name", "designation", "user_id"],
            limit_page_length=1,
        )
        if b:
            boss = {
                "id": b[0]["name"],
                "name": b[0]["employee_name"],
                "designation": b[0]["designation"],
                "user": b[0]["user_id"],
            }
    rows = _pos_rows(e.get("user_id") or "")
    selected = next((r["designation"] for r in rows if r.get("selected")), None)
    chain = resolve_chain(
        e["name"], e.get("designation") or "", e.get("department") or "", load_chain_config()
    )
    return {
        "id": e["name"], "name": e["employee_name"], "user": e.get("user_id") or "", "status": e.get("status") or "",
        "designation": e.get("designation") or "", "department": e.get("department") or "", "branch": e.get("branch") or "",
        "email": e.get("company_email") or e.get("personal_email") or e.get("user_id") or "", "phone": e.get("cell_number") or "",
        "joined": str(e["date_of_joining"]) if e.get("date_of_joining") else "",
        "manager": boss,
        # Chuỗi duyệt đơn nghỉ của người này: trưởng phòng/nhóm là quản lý trực tiếp
        "approval_chain": [{"code": c, "label": rv.step_label(c)} for c in chain],
        "positions": pf.position_options(e.get("designation") or "", [r["designation"] for r in rows], selected),
    }  # fmt: skip


def my_profile() -> dict[str, Any]:
    emp = current_employee()
    e = _employee(emp.name)
    check(MODULE, "read", _record(e))
    return {**_view(e), "can_edit": False, "is_self": True}


def employee_profile(employee: str) -> dict[str, Any]:
    e = _employee(employee)
    check(MODULE, "read", _record(e))
    return {
        **_view(e),
        "can_edit": _allowed("edit_profile", e),
        "is_self": e.get("user_id") == frappe.session.user,
    }


def update_employee_profile(
    employee: str, employee_name: str, designation: str, cell_number: str = ""
) -> dict[str, Any]:
    e = _employee(employee)
    check(MODULE, "edit_profile", _record(e))
    new = pf.clean_edit(employee_name, designation, cell_number)
    if not frappe.db.exists("Designation", new.designation):
        raise InvalidArgumentError("Chức danh không tồn tại.")
    diff = pf.changed_fields(
        {k: e.get(k) or "" for k in ("employee_name", "designation", "cell_number")}, new
    )
    if "designation" in diff and e.get("user_id") == frappe.session.user:
        raise PermissionDeniedError("Không tự đổi chức danh của chính mình.")  # chặn tự nâng quyền
    if "designation" in diff:
        _require_position_within_caller(new.designation)
    if diff:
        for k, (_old, val) in diff.items():
            frappe.db.set_value(EMP, employee, k, val)
        write_audit(
            EMP, employee, "edit_profile", {k: {"from": a, "to": b} for k, (a, b) in diff.items()}
        )
    return {"id": employee, "changed": sorted(diff)}


def switch_position(designation: str = "") -> dict[str, Any]:
    """Thu hẹp quyền về một vị trí đang giữ; để trống = dùng hợp tất cả vị trí. Không bao giờ mở rộng quyền."""
    emp = current_employee()
    e = _employee(emp.name)
    check(MODULE, "read", _record(e))
    user = frappe.session.user
    rows = _pos_rows(user)
    held = {e.get("designation") or "", *(r["designation"] for r in rows)} - {""}
    if designation and designation not in held:
        raise PermissionDeniedError("Bạn không giữ vị trí này.")
    target = next((r for r in rows if r["designation"] == designation), None)
    if designation and target is None:  # chọn chức danh chính: tạo dòng để ghi nhớ lựa chọn
        frappe.get_doc(
            {
                "doctype": POS,
                "employee": emp.name,
                "user": user,
                "designation": designation,
                "selected": 0,
            }
        ).insert(ignore_permissions=True)
        rows = _pos_rows(user)
    for r in rows:
        want = 1 if designation and r["designation"] == designation else 0
        if int(r.get("selected") or 0) != want:
            frappe.db.set_value(POS, r["name"], "selected", want)
    write_audit(EMP, emp.name, "switch_position", {"to": designation or "ALL"})
    return {
        "active": designation or "",
        "positions": pf.position_options(
            e.get("designation") or "", [r["designation"] for r in rows], designation or None
        ),
    }


def assign_position(employee: str, designation: str, remove: bool = False) -> dict[str, Any]:
    """Bổ nhiệm thêm hoặc gỡ một vị trí (quyền `edit_profile`). Không đụng chức danh chính."""
    e = _employee(employee)
    check(MODULE, "edit_profile", _record(e))
    if not e.get("user_id"):
        raise InvalidArgumentError("Nhân viên chưa có tài khoản.")
    if e.get("user_id") == frappe.session.user:
        raise PermissionDeniedError("Không tự bổ nhiệm vị trí cho chính mình.")
    if not frappe.db.exists("Designation", designation):
        raise InvalidArgumentError("Chức danh không tồn tại.")
    if designation == e.get("designation"):
        raise InvalidArgumentError("Đó đã là chức danh chính.")
    if not remove:  # gỡ vị trí chỉ thu hẹp quyền nên không cần kiểm
        _require_position_within_caller(designation)
    rows = [r for r in _pos_rows(e["user_id"]) if r["designation"] == designation]
    if remove:
        for r in rows:
            frappe.delete_doc(POS, r["name"], ignore_permissions=True, force=True)
    elif not rows:
        frappe.get_doc(
            {
                "doctype": POS,
                "employee": employee,
                "user": e["user_id"],
                "designation": designation,
                "selected": 0,
            }
        ).insert(ignore_permissions=True)
    write_audit(
        EMP,
        employee,
        "remove_position" if remove else "assign_position",
        {"designation": designation},
    )
    return {"id": employee, "designation": designation, "removed": remove}
