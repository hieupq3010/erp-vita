"""Dịch vụ duyệt (Frappe ORM). Mọi quyết định nằm trong domain/."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import approver_queue, registry
from vita_erp.vita_core.audit import clean_reason
from vita_erp.vita_core.contracts import ApprovalOutcome
from vita_erp.vita_core.errors import (
    ApprovalError,
    DuplicateApprovalError,
    InvalidArgumentError,
    NotFoundError,
)
from vita_erp.vita_core.frappe_api import (
    active_employee,
    check,
    get_setting,
    record_of,
    requested_modules,
    write_audit,
)
from vita_erp.vita_core.settings_defaults import DEFAULTS, as_levels

from ..domain import serialization as ser
from ..domain import ticket_types as tt
from ..domain.delegation import Delegation, decide_with_delegation
from ..domain.engine import Flow, Mode
from ..domain.pending import pending_approvers

REQUEST = "Vita Approval Request"
DELEGATION = "Vita Approval Delegation"
OPEN_STATUSES = list(ser.OPEN_STATUSES)

# Hook của app: danh sách đường dẫn handler(ref_doctype, ref_name, status, request_name), gọi khi
# phiếu duyệt đạt trạng thái cuối. Module sở hữu chứng từ tự đăng ký handler (không import chéo).
APPROVAL_HANDLERS_HOOK = "vita_approval_handlers"
CANCELLED = "CANCELLED"  # trạng thái báo cho handler khi phiếu bị đóng vì chứng từ gốc bị huỷ


def _now() -> Any:
    return frappe.utils.now_datetime()


def _allow_ceo_post_approval() -> bool:
    return bool(get_setting("vita_allow_ceo_post_approval"))


def _dt(value: Any) -> Any:
    return frappe.utils.get_datetime(value)


def _active_delegations(now: Any, delegate: str | None = None) -> list[Delegation]:
    filters: dict[str, Any] = {"valid_from": ["<=", now], "valid_to": [">", now]}
    if delegate:
        filters["delegate"] = delegate
    rows = frappe.get_all(
        DELEGATION, filters=filters, fields=["delegator", "delegate", "valid_from", "valid_to"]
    )
    return [Delegation(r.delegator, r.delegate, _dt(r.valid_from), _dt(r.valid_to)) for r in rows]


DIRECT_MANAGER = "Direct Manager"
_EXCLUDED_USERS = ("Administrator", "Guest")


def _employee_user(filters: dict[str, Any]) -> list[str]:
    rows = frappe.get_all("Employee", filters={**filters, "status": "Active"}, pluck="user_id")
    return [str(u) for u in rows if u]


def _enabled_only(users: list[str]) -> list[str]:
    if not users:
        return []
    rows = frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, pluck="name")
    return [str(u) for u in rows if u not in _EXCLUDED_USERS]


def resolve_approvers(name: str, requester: str) -> list[str]:
    """Tên cấp duyệt -> user: Direct Manager = reports_to của người yêu cầu; tên khác = người giữ
    Role đó (Has Role) hoặc có Designation đó (Employee.designation). Chỉ user đang bật."""
    if name == DIRECT_MANAGER:
        manager = frappe.db.get_value("Employee", {"user_id": requester}, "reports_to")
        found = _employee_user({"name": manager}) if manager else []
    else:
        by_role = frappe.get_all(
            "Has Role", filters={"role": name, "parenttype": "User"}, pluck="parent"
        )
        found = [str(u) for u in by_role] + _employee_user({"designation": name})
    return _enabled_only(found)


def _is_user(name: str) -> bool:
    return bool(frappe.db.exists("User", name))


def parse_mode(mode: str | None) -> Mode:
    """'SEQUENTIAL' (mặc định) | 'PARALLEL' (không phân biệt hoa thường); khác: ERR_BAD_ARGUMENT."""
    try:
        return Mode((mode or Mode.SEQUENTIAL.value).strip().upper())
    except ValueError as e:
        raise InvalidArgumentError("mode must be SEQUENTIAL or PARALLEL") from e


def _pending_text(flow: Flow) -> str:
    return approver_queue.format_pending(pending_approvers(flow))


def _notify_owner(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    """Báo kết quả duyệt cho chứng từ sở hữu qua hook `vita_approval_handlers` (không import chéo).

    Mỗi handler chạy trong savepoint riêng: handler lỗi chỉ bị ghi Error Log và hoàn tác phần của
    chính nó, quyết định duyệt đã lưu trước đó không bị ảnh hưởng. Handler tự kiểm cờ module.
    """
    for index, path in enumerate(frappe.get_hooks(APPROVAL_HANDLERS_HOOK) or []):
        savepoint = f"vita_approval_handler_{index}"
        frappe.db.savepoint(savepoint)
        try:
            frappe.get_attr(path)(ref_doctype, ref_name, status, request_name)
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(
                title=f"Vita approval handler failed: {path}",
                message=frappe.get_traceback(),
                reference_doctype=REQUEST,
                reference_name=request_name,
            )


def _assert_no_open_request(ref_doctype: str, ref_name: str) -> None:
    """Mỗi chứng từ chỉ có MỘT phiếu duyệt mở. Đọc hiện tại + khoá (FOR UPDATE) để hai lần gửi đồng
    thời cùng chứng từ không cùng lọt qua (khoá khoảng của InnoDB chặn chèn dòng thứ hai)."""
    marks = ", ".join(["%s"] * len(OPEN_STATUSES))
    rows = frappe.db.sql(
        f"select name from `tab{REQUEST}` where ref_doctype = %s and ref_name = %s "  # noqa: S608
        f"and status in ({marks}) order by name for update",
        (ref_doctype, ref_name, *OPEN_STATUSES),
    )
    if rows:
        raise DuplicateApprovalError("document already has an open approval request")


def default_levels() -> list[str]:
    return as_levels(get_setting("vita_default_approval_levels"), "vita_default_approval_levels")


def sla_hours_setting() -> int:
    """SLA (giờ) từ cấu hình; sai kiểu hoặc <= 0 rơi về mặc định."""
    try:
        sla = int(get_setting("vita_approval_sla_hours"))
    except (TypeError, ValueError):
        return int(DEFAULTS["vita_approval_sla_hours"])
    return sla if sla > 0 else int(DEFAULTS["vita_approval_sla_hours"])


def submit(
    ref_doctype: str,
    ref_name: str,
    amount: Decimal,
    requester: str,
    levels: list[Any],
    sla_hours: int,
    mode: str | None = None,
) -> str:
    """`levels`: mỗi cấp là tên/danh sách tên hoặc {"approvers": [...], "quorum": n}.
    `mode`: SEQUENTIAL (mặc định, từng cấp một) hoặc PARALLEL (mọi cấp cùng lúc).

    Hàm nội bộ (chỉ module tin cậy gọi qua ApprovalPort/submit_for_ref): KHÔNG được nối thẳng ra API
    vì tham số quyết định ai duyệt và duyệt cái gì."""
    now = _now()
    _assert_no_open_request(ref_doctype, ref_name)
    resolved = ser.resolve_level_specs(levels, requester, resolve_approvers, _is_user)
    flow = Flow(requester, ser.levels_from_spec(resolved), parse_mode(mode))
    deadline = ser.sla_deadline(now, sla_hours)
    doc = frappe.get_doc(
        {
            "doctype": REQUEST,
            "ref_doctype": ref_doctype,
            "ref_name": ref_name,
            "requester": requester,
            "amount": str(amount),
            "flow_json": ser.flow_to_json(flow),
            "current_level": flow.current,
            "status": ser.request_status(flow, now, deadline, _allow_ceo_post_approval()),
            "sla_deadline": deadline,
            "audit_json": "[]",
            "pending_approvers": _pending_text(flow),
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api (check)
    return str(doc.name)


def submit_for_ref(ref_doctype: str, ref_name: str, caller: str) -> str:
    """Gửi duyệt một chứng từ ĐÃ CÓ (đường duy nhất cho API). Người gọi không chọn số tiền, cấp
    duyệt,
    SLA hay chế độ: tất cả lấy từ chứng từ và cấu hình.

    - `ref_doctype` thuộc danh sách cho phép (`ticket_types.REF_RULES`), module của nó đang bật.
    - Chứng từ phải tồn tại, đang chờ duyệt; người gọi là chủ chứng từ hoặc có quyền `submit` của
      module đó đúng phạm vi. Người yêu cầu ghi trên phiếu luôn là CHỦ chứng từ (không phải người
      gọi) để chủ không tự duyệt được.
    - Số tiền = cột tiền của chứng từ; cấp duyệt = cấu hình (nghỉ phép: `vita_leave_chain`).
    - Đã có phiếu mở cho chứng từ: ERR_DUPLICATE_APPROVAL (409).
    """
    rule = tt.REF_RULES.get(ref_doctype)
    if rule is None:
        raise InvalidArgumentError("ref_doctype is not allowed")
    registry.require_enabled(requested_modules(), rule.module)
    row = frappe.db.get_value(
        ref_doctype, ref_name, ["owner", "status", rule.amount_field], as_dict=True
    )
    if not row:
        raise NotFoundError(f"{ref_doctype} {ref_name} not found")
    if row.owner != caller:
        check(rule.module, "submit", record_of(ref_doctype, ref_name))
    if row.status != rule.pending_status:
        raise ApprovalError(f"document is not awaiting approval (status {row.status})")
    amount = Decimal(str(getattr(row, rule.amount_field) or 0))
    levels = as_levels(get_setting(rule.levels_key), rule.levels_key)
    return submit(ref_doctype, ref_name, amount, str(row.owner), levels, sla_hours_setting())


def act(name: str, actor: str, approve: bool) -> dict[str, Any]:
    doc = frappe.get_doc(
        REQUEST, name, for_update=True
    )  # khoá rồi mới đọc trạng thái (current read)
    if doc.status not in OPEN_STATUSES:
        raise ApprovalError(f"request already {doc.status}")
    now = _now()
    flow = ser.flow_from_json(doc.flow_json)
    nxt, audit = decide_with_delegation(
        flow, actor, approve, _active_delegations(now, actor), now, ser.prior_actors(doc.audit_json)
    )
    doc.flow_json = ser.flow_to_json(nxt)
    doc.current_level = nxt.current
    doc.status = ser.request_status(nxt, now, _dt(doc.sla_deadline), _allow_ceo_post_approval())
    doc.audit_json = ser.audit_append(doc.audit_json, audit)
    doc.pending_approvers = _pending_text(nxt)
    doc.save(ignore_permissions=True)
    if doc.status in (ser.APPROVED, ser.REJECTED):
        _notify_owner(str(doc.ref_doctype), str(doc.ref_name), str(doc.status), str(doc.name))
    return {"name": doc.name, "status": doc.status, "current_level": doc.current_level}


def queue_for(user: str) -> list[dict[str, Any]]:
    now = _now()
    delegations = _active_delegations(now, user)
    rows = frappe.get_all(
        REQUEST,
        filters={"status": ["in", OPEN_STATUSES]},
        fields=[
            "name",
            "ref_doctype",
            "ref_name",
            "requester",
            "amount",
            "current_level",
            "status",
            "sla_deadline",
            "flow_json",
        ],
        order_by="sla_deadline asc",
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        if ser.in_queue(ser.flow_from_json(r.flow_json), user, delegations, now):
            d = dict(r)
            d.pop("flow_json", None)
            out.append(d)
    return out


def send_sla_reminders() -> int:
    """Scheduler: chỉ nhắc, không bao giờ đổi trạng thái hay tự duyệt."""
    now = _now()
    sent = 0
    rows = frappe.get_all(
        REQUEST,
        filters={"status": ser.PENDING_CEO_T5, "sla_deadline": ["<", now]},
        fields=["name", "ref_doctype", "ref_name", "flow_json"],
    )
    for r in rows:
        to = ser.reminder_recipients(ser.flow_from_json(r.flow_json))
        if not to:
            continue
        frappe.sendmail(
            recipients=to,
            subject=f"[VITA] Quá hạn SLA chờ CEO: {r.ref_doctype} {r.ref_name}",
            message=f"Yêu cầu duyệt {r.name} đã quá hạn SLA, đang chờ CEO (T5).",
        )
        sent += 1
    return sent


def create_delegation(
    delegator: str, delegate: str, valid_from: Any, valid_to: Any, reason: str = ""
) -> str:
    """Ủy quyền có thời hạn. Người nhận phải là User đang bật có hồ sơ Employee đang làm việc, khác
    người ủy quyền (domain) và khác tài khoản hệ thống; khoảng hiệu lực phải còn ở tương lai. Ghi
    audit cùng giao dịch (ai ủy quyền cho ai, khi nào)."""
    window = Delegation(delegator, delegate, _dt(valid_from), _dt(valid_to))  # domain kiểm hợp lệ
    if window.valid_to <= _now():
        raise InvalidArgumentError("delegation window is already over")
    enabled = frappe.db.get_value("User", delegate, "enabled")
    if delegate in _EXCLUDED_USERS or not enabled:
        raise InvalidArgumentError("delegate must be an enabled user")
    if active_employee(delegate, ["name"]) is None:
        raise InvalidArgumentError("delegate must be an active employee")
    note = clean_reason(reason, required=False)
    doc = frappe.get_doc(
        {
            "doctype": DELEGATION,
            "delegator": delegator,
            "delegate": delegate,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "reason": note,
        }
    )
    doc.insert(ignore_permissions=True)
    write_audit(
        DELEGATION,
        str(doc.name),
        "create_delegation",
        {
            "delegator": delegator,
            "delegate": delegate,
            "valid_from": str(valid_from),
            "valid_to": str(valid_to),
            "reason": note,
        },
    )
    return str(doc.name)


class FrappeApproval:
    """ApprovalPort thật: cấp duyệt lấy từ `vita_default_approval_levels` (có mặc định)."""

    def request(self, doctype: str, name: str, amount: Decimal, requester: str) -> ApprovalOutcome:
        submit(doctype, name, amount, requester, default_levels(), sla_hours_setting())
        return ApprovalOutcome(approved=False, pending=True, reason="approval requested")

    def cancel_open_requests(self, doctype: str, name: str, reason: str) -> int:
        return cancel_open(doctype, name, reason, frappe.session.user)


def cancel_open(doctype: str, name: str, reason: str, actor: str) -> int:
    """Đóng phiếu duyệt còn mở của chứng từ (cùng giao dịch với người gọi); trả số phiếu đã đóng."""
    rows = frappe.get_all(
        REQUEST,
        filters={"ref_doctype": doctype, "ref_name": name, "status": ["in", OPEN_STATUSES]},
        pluck="name",
        order_by="name asc",
    )
    closed = 0
    now = _now()
    for req_name in rows:
        doc = frappe.get_doc(REQUEST, req_name, for_update=True)  # khoá để không đua với act()
        plan = ser.cancel_open_request(doc.status, doc.audit_json, actor, reason, now)
        if plan is None:  # vừa được duyệt/từ chối ở giao dịch khác
            continue
        doc.status, doc.audit_json = plan
        doc.pending_approvers = ""
        doc.save(ignore_permissions=True)
        _notify_owner(doctype, name, CANCELLED, str(doc.name))
        closed += 1
    return closed


def backfill_pending_approvers() -> int:
    """Patch một lần: điền `pending_approvers` cho phiếu còn mở có từ trước. Trả số dòng."""
    done = 0
    for r in frappe.get_all(
        REQUEST, filters={"status": ["in", OPEN_STATUSES]}, fields=["name", "flow_json"]
    ):
        frappe.db.set_value(
            REQUEST,
            r.name,
            "pending_approvers",
            _pending_text(ser.flow_from_json(r.flow_json)),
            update_modified=False,
        )
        done += 1
    return done


def approval_port() -> FrappeApproval:
    return FrappeApproval()
