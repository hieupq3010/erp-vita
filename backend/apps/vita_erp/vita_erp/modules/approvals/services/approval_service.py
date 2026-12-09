"""Dịch vụ duyệt (Frappe ORM). Mọi quyết định nằm trong domain/."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.contracts import ApprovalOutcome
from vita_erp.vita_core.errors import ApprovalError

from ..domain import serialization as ser
from ..domain.delegation import Delegation, decide_with_delegation
from ..domain.engine import Flow, Mode

REQUEST = "Vita Approval Request"
DELEGATION = "Vita Approval Delegation"
OPEN_STATUSES = [ser.PENDING, ser.PENDING_CEO_T5]


def _now() -> Any:
    return frappe.utils.now_datetime()


def _allow_ceo_post_approval() -> bool:
    return bool(frappe.conf.get("vita_allow_ceo_post_approval", False))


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


def submit(
    ref_doctype: str,
    ref_name: str,
    amount: Decimal,
    requester: str,
    levels: list[Any],
    sla_hours: int,
) -> str:
    now = _now()
    flow = Flow(requester, ser.levels_from_spec(levels), Mode.SEQUENTIAL)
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
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api (check)
    return str(doc.name)


def act(name: str, actor: str, approve: bool) -> dict[str, Any]:
    doc = frappe.get_doc(REQUEST, name)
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
    doc.save(ignore_permissions=True)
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
    Delegation(delegator, delegate, _dt(valid_from), _dt(valid_to))  # domain kiểm hợp lệ
    doc = frappe.get_doc(
        {
            "doctype": DELEGATION,
            "delegator": delegator,
            "delegate": delegate,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "reason": reason,
        }
    )
    doc.insert(ignore_permissions=True)
    return str(doc.name)


class FrappeApproval:
    """ApprovalPort thật: cấp duyệt mặc định lấy từ site config `vita_default_approval_levels`."""

    def request(self, doctype: str, name: str, amount: Decimal, requester: str) -> ApprovalOutcome:
        levels = frappe.conf.get("vita_default_approval_levels")
        if not levels:
            raise ApprovalError("vita_default_approval_levels not configured")
        sla = int(frappe.conf.get("vita_approval_sla_hours", 48))
        submit(doctype, name, amount, requester, levels, sla)
        return ApprovalOutcome(approved=False, pending=True, reason="approval requested")


def approval_port() -> FrappeApproval:
    return FrappeApproval()
