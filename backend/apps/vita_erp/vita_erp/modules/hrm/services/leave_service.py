"""Nghỉ phép: giữ chỗ quỹ khi gửi, chuyển sang đã dùng khi duyệt, hoàn khi từ chối/huỷ."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import PermissionDeniedError
from vita_erp.vita_core.frappe_api import (
    can_user,
    check,
    get_setting,
    requested_modules,
    write_audit,
)
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.ports_registry import get_ports

from ..domain.handover import clean_handover, due_for_return, parse_items
from ..domain.leave import ChainConfig, leave_days, resolve_chain
from ..domain.leave_balance import (
    LeaveSettings,
    carry_over_effective,
    check_request,
    remaining,
)
from .common import MODULE, current_employee, own_record, parse_date, to_flag
from .logic import (
    cancel_action,
    carry_used_proxy,
    chain_config_from,
    draws_balance,
    leave_settings_from,
    leave_year,
    to_dec,
    transition_balance,
)

REQUEST_DT = "Vita Leave Request"
BALANCE_DT = "Vita Leave Balance"


def load_settings() -> LeaveSettings:
    return leave_settings_from(frappe.get_cached_doc("Vita HRM Settings").as_dict())


def load_chain_config() -> ChainConfig:
    """Chuỗi duyệt đọc từ `vita_leave_chain` qua get_setting (Settings -> conf -> mặc định)."""
    return chain_config_from(get_setting("vita_leave_chain"))


def balance_row(employee: str, year: int, *, lock: bool, create: bool) -> Any:
    """Lấy (và khoá) dòng quỹ phép; tạo mới rỗng nếu `create`."""
    name = frappe.db.get_value(BALANCE_DT, {"employee": employee, "year": year})
    if not name:
        if not create:
            return None
        # Chỉ tạo khi người gọi đã giữ khoá hàng Employee (xem request_leave): get-or-create tuần tự.
        # Bắt lỗi trùng để một đối thủ vẫn lọt (không có khoá) cũng chỉ dùng lại dòng đã có.
        try:
            doc = frappe.get_doc({"doctype": BALANCE_DT, "employee": employee, "year": year})
            doc.insert(ignore_permissions=True)
            name = doc.name
        except frappe.DuplicateEntryError:
            name = frappe.db.get_value(BALANCE_DT, {"employee": employee, "year": year})
            if not name:
                raise
    # get_doc(for_update=True) = SELECT ... FOR UPDATE (đọc hiện tại): khoá và đọc số dư mới nhất
    # trong một bước (khoá riêng rồi get_doc thường có thể trả ảnh chụp cũ).
    return frappe.get_doc(BALANCE_DT, name, for_update=lock)


def balance_numbers(row: Any, s: LeaveSettings, today: date, year: int) -> dict[str, Decimal]:
    if row is None:
        zero = Decimal(0)
        return {
            "carryover": zero,
            "accrued_ytd": zero,
            "approved_used": zero,
            "pending_reserved": zero,
            "remaining": zero,
        }
    raw_carry = to_dec(row.carryover)
    used = to_dec(row.approved_used)
    carry = carry_over_effective(s, raw_carry, carry_used_proxy(raw_carry, used), today, year)
    accrued = to_dec(row.accrued_ytd)
    pend = to_dec(row.pending_reserved)
    return {
        "carryover": carry,
        "accrued_ytd": accrued,
        "approved_used": used,
        "pending_reserved": pend,
        "remaining": remaining(carry, accrued, used, pend),
    }


def plan_leave(
    emp: Any,
    leave_type: str,
    from_date: Any,
    to_date: Any,
    from_half: Any,
    to_half: Any,
    *,
    lock: bool,
) -> dict[str, Any]:
    """Tính ngày, kiểm quỹ (LeaveBalanceError nếu vượt) và chuỗi duyệt. Không ghi gì."""
    fd, td = parse_date(from_date), parse_date(to_date)
    fh, th = to_flag(from_half), to_flag(to_half)
    days = leave_days(fd, td, fh, th)
    if days <= 0:
        raise ValueError("no working days in range")
    year = leave_year(fd, td)
    row = balance_row(emp.name, year, lock=lock, create=False)
    settings = load_settings()
    nums = balance_numbers(row, settings, frappe.utils.getdate(), year)
    left = nums["remaining"]
    if draws_balance(leave_type, settings):
        left = check_request(
            nums["carryover"],
            nums["accrued_ytd"],
            nums["approved_used"],
            nums["pending_reserved"],
            days,
        )
    chain = resolve_chain(
        emp.name, emp.designation or "", emp.department or "", load_chain_config()
    )
    return {
        "days": days,
        "year": year,
        "remaining_after": left,
        "chain": chain,
        "from_date": fd,
        "to_date": td,
        "from_half": fh,
        "to_half": th,
    }


def _plan_dict(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "days": str(plan["days"]),
        "year": plan["year"],
        "remaining_after": str(plan["remaining_after"]),
        "chain": list(plan["chain"]),
    }


def simulate_leave_request(
    leave_type: str, from_date: Any, to_date: Any, from_half: Any = 0, to_half: Any = 0
) -> dict[str, Any]:
    emp = current_employee()
    check(MODULE, "read", own_record(emp))
    plan = plan_leave(emp, leave_type, from_date, to_date, from_half, to_half, lock=False)
    return _plan_dict(plan)


def _apply(row: Any, days: Decimal, action: str) -> None:
    used, pend = transition_balance(
        to_dec(row.approved_used), to_dec(row.pending_reserved), days, action
    )
    row.approved_used, row.pending_reserved = float(used), float(pend)
    row.save(ignore_permissions=True)


def _assert_balance(row: Any, s: LeaveSettings, year: int) -> None:
    n = balance_numbers(row, s, frappe.utils.getdate(), year)
    assert_invariant(n["remaining"] >= 0, "leave_balance.remaining_non_negative")


def request_leave(
    leave_type: str,
    from_date: Any,
    to_date: Any,
    from_half: Any = 0,
    to_half: Any = 0,
    draft: str = "",
    handover_to: str = "",
    handover_note: str = "",
) -> dict[str, Any]:
    """Gửi đơn. Có `draft` thì gửi chính đơn nháp đó (cùng mã) thay vì tạo đơn mới.

    `handover_to`: người nhận bàn giao việc trong kỳ nghỉ (chỉ thực hiện khi đơn được DUYỆT)."""
    emp = current_employee()
    check(MODULE, "create", own_record(emp))
    ho_to, ho_note = clean_handover(handover_to, handover_note, frappe.session.user)
    if ho_to and not can_user(ho_to, "mod_projects", "write"):
        raise ValueError("handover target cannot take work items")
    fd, td = parse_date(from_date), parse_date(to_date)
    year = leave_year(fd, td)
    # Khoá hàng Employee TRƯỚC kiểm trùng lịch: hai đơn trùng ngày của cùng nhân viên chạy tuần tự,
    # kể cả loại phép không trừ quỹ (không có khoá dòng quỹ).
    frappe.db.get_value("Employee", emp.name, "name", for_update=True)
    overlap = frappe.get_all(
        REQUEST_DT,
        filters={
            "employee": emp.name,
            "status": ["in", ["Pending Approval", "Approved"]],
            "from_date": ["<=", td],
            "to_date": [">=", fd],
        },
        limit=1,
        pluck="name",
    )
    if overlap:
        raise ValueError(f"overlaps existing request {overlap[0]}")
    s = load_settings()
    paid = draws_balance(leave_type, s)
    if paid:  # tạo + khoá dòng quỹ trước khi đọc số dư
        balance_row(emp.name, year, lock=True, create=True)
    plan = plan_leave(emp, leave_type, from_date, to_date, from_half, to_half, lock=False)
    row = balance_row(emp.name, year, lock=False, create=False) if paid else None
    if row is not None:
        _assert_balance(row, s, year)  # bất biến TRƯỚC khi ghi
        _apply(row, plan["days"], "reserve")
    values = {
        "employee": emp.name,
        "leave_type": leave_type,
        "from_date": plan["from_date"],
        "to_date": plan["to_date"],
        "from_half": int(plan["from_half"]),
        "to_half": int(plan["to_half"]),
        "days": float(plan["days"]),
        "status": "Pending Approval",
        "handover_to": ho_to,
        "handover_note": ho_note,
        "department": emp.department,
        "branch": emp.branch,
    }
    if draft:
        req = frappe.get_doc(REQUEST_DT, draft, for_update=True)
        if req.status != "Draft" or req.owner != frappe.session.user:
            raise ValueError("only your own draft can be submitted")
        for k, v in values.items():
            setattr(req, k, v)
        req.save(ignore_permissions=True)
    else:
        req = frappe.get_doc({"doctype": REQUEST_DT, **values})
        req.insert(ignore_permissions=True)
    outcome = get_ports().approval.request(REQUEST_DT, req.name, plan["days"], frappe.session.user)
    status = req.status
    if outcome.approved and not outcome.pending:
        status = _finalize(req, row, "approve")
    elif not outcome.pending:
        status = _finalize(req, row, "reject")
    if paid:
        _assert_balance(balance_row(emp.name, year, lock=False, create=False), s, year)
    return {"name": req.name, "status": status, **_plan_dict(plan)}


def _finalize(req: Any, row: Any, action: str) -> str:
    """action: approve | reject. Chuyển quỹ (nếu nghỉ trừ quỹ) rồi đổi trạng thái."""
    if row is not None and draws_balance(req.leave_type, load_settings()):
        _apply(row, to_dec(req.days), action)
    status = "Approved" if action == "approve" else "Rejected"
    req.db_set("status", status)
    if action == "approve":
        _run_handover(req)
    return status


def _run_handover(req: Any) -> None:
    """Đơn được duyệt + có người nhận -> chuyển Việc mở có hạn trong kỳ nghỉ (qua port, module tắt thì bỏ qua)."""
    to = str(getattr(req, "handover_to", "") or "")
    if not to:
        return
    moved = get_ports().work_handover.hand_over(
        str(req.owner), to, str(req.from_date)[:10], str(req.to_date)[:10]
    )
    req.db_set("handover_json", json.dumps(moved))
    write_audit(REQUEST_DT, req.name, "handover", {"to": to, "items": len(moved)})


def return_handover_daily() -> int:
    """Scheduler hằng ngày: trả Việc đã bàn giao khi kỳ nghỉ kết thúc. Module tắt thì bỏ qua."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return 0
    today = frappe.utils.getdate()
    rows = frappe.get_all(
        REQUEST_DT, filters={"status": "Approved"}, fields=["name"], limit_page_length=2000
    )
    n = 0
    for r in rows:
        req = frappe.get_doc(REQUEST_DT, r["name"], for_update=True)
        items = parse_items(getattr(req, "handover_json", ""))
        if not due_for_return(
            str(req.status),
            frappe.utils.getdate(req.to_date),
            bool(getattr(req, "handover_returned", 0)),
            items,
            today,
        ):
            continue
        n += get_ports().work_handover.give_back(items, str(req.owner), str(req.handover_to))
        req.db_set("handover_returned", 1)
        write_audit(REQUEST_DT, req.name, "handover_return", {"items": len(items)})
    return n


def finalize_from_approval(name: str, approved: bool) -> str:
    """Kết quả từ phiếu duyệt chung (hook vita_approval_handlers): chỉ đơn đang Pending Approval;
    khoá dòng quỹ trước, chuyển quỹ giữ chỗ -> đã dùng (duyệt) hoặc hoàn (từ chối). Idempotent."""
    if not frappe.db.exists(REQUEST_DT, name):  # phiếu duyệt trỏ tới đơn không có
        return ""
    req = frappe.get_doc(REQUEST_DT, name, for_update=True)  # khoá rồi kiểm lại trạng thái
    if req.status != "Pending Approval":  # đã xử lý ở giao dịch khác
        return str(req.status or "")
    row = balance_row(req.employee, leave_year(req.from_date, req.to_date), lock=True, create=False)
    return _finalize(req, row, "approve" if approved else "reject")


def decide_leave(name: str, approve: Any) -> dict[str, Any]:
    peek = frappe.get_doc(REQUEST_DT, name)
    check(
        MODULE,
        "approve",
        rbac.Record(owner=peek.owner, department=peek.department, branch=peek.branch),
    )
    if peek.owner == frappe.session.user:
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("self-approval forbidden")
    req = frappe.get_doc(REQUEST_DT, name, for_update=True)  # khoá rồi kiểm lại trạng thái
    if req.status != "Pending Approval":
        raise ValueError(f"request is {req.status}")
    row = balance_row(req.employee, leave_year(req.from_date, req.to_date), lock=True, create=False)
    status = _finalize(req, row, "approve" if to_flag(approve) else "reject")
    return {"name": req.name, "status": status}


def cancel_leave(name: str) -> dict[str, Any]:
    peek = frappe.get_doc(REQUEST_DT, name)
    check(
        MODULE,
        "cancel",
        rbac.Record(owner=peek.owner, department=peek.department, branch=peek.branch),
    )
    req = frappe.get_doc(REQUEST_DT, name, for_update=True)  # khoá rồi kiểm lại trạng thái
    action = cancel_action(req.status)  # ValueError nếu trạng thái không huỷ được
    row = balance_row(req.employee, leave_year(req.from_date, req.to_date), lock=True, create=False)
    if row is not None and draws_balance(req.leave_type, load_settings()):
        _apply(row, to_dec(req.days), action)
    req.db_set("status", "Rejected")  # DocType chưa có trạng thái Cancelled
    req.add_comment("Info", "Cancelled")
    return {"name": req.name, "status": "Rejected"}


def my_balance(year: Any = None) -> dict[str, Any]:
    emp = current_employee()
    check(MODULE, "read", own_record(emp))
    y = int(year) if year else frappe.utils.getdate().year
    row = balance_row(emp.name, y, lock=False, create=False)
    nums = balance_numbers(row, load_settings(), frappe.utils.getdate(), y)
    return {"year": y, **{k: str(v) for k, v in nums.items()}}
