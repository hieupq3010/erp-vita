# ruff: noqa: E501
"""Dịch vụ kho Chính sách nội bộ: phiên bản bất biến + xác nhận đã đọc theo vị trí."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.rbac import Record

from ..domain import policy as pol
from . import common as c


def _vkey(code: str, version: int) -> str:
    return f"{code}-v{version}"


def _load(code: str, version: int, *, for_update: bool = False) -> pol.PolicyVersion:
    key = _vkey(code, version)
    if not frappe.db.exists(c.POLICY_VERSION, key):
        raise NotFoundError("policy version")
    d = (
        frappe.get_doc(c.POLICY_VERSION, key, for_update=True)
        if for_update
        else frappe.get_doc(c.POLICY_VERSION, key)
    )
    return pol.PolicyVersion(
        str(d.policy_code), int(d.version), str(d.title or ""), str(d.body or ""),
        frozenset(json.loads(d.required_positions or "[]")), pol.PolicyStatus(str(d.status)),
        str(d.content_hash or ""),
        datetime.fromisoformat(str(d.published_at)) if d.published_at else None,
        date.fromisoformat(str(d.effective_from)[:10]) if d.effective_from else None,
    )  # fmt: skip


def _store(v: pol.PolicyVersion) -> None:
    values: dict[str, Any] = {
        "policy_code": v.policy_code, "version": v.version, "title": v.title, "body": v.body,
        "required_positions": c.dumps(sorted(v.required_positions)), "status": v.status.value,
        "content_hash": v.content_hash, "published_at": v.published_at,
        "effective_from": v.effective_from,
    }  # fmt: skip
    key = _vkey(v.policy_code, v.version)
    if frappe.db.exists(c.POLICY_VERSION, key):
        doc = frappe.get_doc(c.POLICY_VERSION, key)
        doc.update(values)
        doc.save()
    else:
        frappe.get_doc({"doctype": c.POLICY_VERSION, "version_key": key, **values}).insert()


def _positions(raw: Any) -> frozenset[str]:
    data: Any = json.loads(raw) if isinstance(raw, str) else raw
    return frozenset(str(p) for p in (data or []))


def create_draft(
    policy_code: str, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    """Tạo bản nháp mới = phiên bản kế tiếp của chính sách (không bao giờ sửa đè bản đã publish)."""
    check(c.M, "create")
    code = policy_code.strip()
    if not code:
        raise InvalidArgumentError("policy_code required")
    latest = frappe.get_all(
        c.POLICY_VERSION, filters={"policy_code": code}, fields=["version"],
        order_by="version desc", limit=1,
    )  # fmt: skip
    prev = _load(code, int(latest[0].version)) if latest else None
    if prev is not None and prev.status is pol.PolicyStatus.DRAFT:
        raise InvalidArgumentError("a draft already exists; edit or publish it first")
    draft = pol.new_draft(code, prev, title, body, _positions(required_positions))
    if not frappe.db.exists(c.POLICY, code):
        frappe.get_doc({"doctype": c.POLICY, "policy_code": code, "title": draft.title}).insert()
    _store(draft)
    write_audit(c.POLICY_VERSION, _vkey(code, draft.version), "create_draft", {})
    return {"policy_code": code, "version": draft.version, "status": draft.status.value}


def edit_draft(
    policy_code: str, version: int, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    check(c.M, "write")
    v = pol.edit_draft(
        _load(policy_code, version, for_update=True), title, body, _positions(required_positions)
    )
    _store(v)
    return {"policy_code": policy_code, "version": version, "status": v.status.value}


def publish(policy_code: str, version: int, effective_from: str | None = None) -> dict[str, Any]:
    """Publish: khóa nội dung (hash); bản PUBLISHED trước đó chuyển RETIRED."""
    check(c.M, "submit")
    v = _load(policy_code, version, for_update=True)
    eff = datetime.fromisoformat(effective_from).date() if effective_from else None
    new = pol.publish(v, datetime.now(), eff)
    for r in frappe.get_all(
        c.POLICY_VERSION,
        filters={"policy_code": policy_code, "status": "PUBLISHED"},
        fields=["version"],
    ):
        if int(r.version) != version:
            _store(pol.retire(_load(policy_code, int(r.version), for_update=True)))
    _store(new)
    frappe.db.set_value(c.POLICY, policy_code, {"current_version": version, "title": new.title})
    write_audit(
        c.POLICY_VERSION, _vkey(policy_code, version), "publish", {"hash": new.content_hash}
    )
    return {"policy_code": policy_code, "version": version, "content_hash": new.content_hash}


def list_policies() -> list[dict[str, Any]]:
    check(c.M, "read")
    return [
        {"policy_code": r.policy_code, "title": r.title, "current_version": r.current_version}
        for r in frappe.get_all(c.POLICY, fields=["policy_code", "title", "current_version"])
    ]


def get_version(policy_code: str, version: int) -> dict[str, Any]:
    check(c.M, "read")
    v = _load(policy_code, version)
    return {
        "policy_code": v.policy_code, "version": v.version, "title": v.title, "body": v.body,
        "required_positions": sorted(v.required_positions), "status": v.status.value,
        "content_hash": v.content_hash, "intact": pol.verify_integrity(v),
    }  # fmt: skip


def _me() -> tuple[str, frozenset[str]]:
    emp = c.current_employee()
    if emp is None:
        raise NotFoundError("employee")
    row = c.employee_row(emp)
    return emp, frozenset([str(row.designation)] if row.designation else [])


def acknowledge(policy_code: str, version: int) -> dict[str, Any]:
    """Nhân viên tự xác nhận đã đọc; trùng thì giữ bản đầu (idempotent, khóa duy nhất ở DB)."""
    emp, positions = _me()
    check(c.M, "read", Record(owner=frappe.session.user))
    v = _load(policy_code, version)
    existing = (
        {
            pol.ack_key(v, emp): pol.Ack(
                policy_code, version, emp, "", v.content_hash, datetime.now()
            )
        }
        if frappe.db.exists(c.POLICY_ACK, _ack_name(policy_code, version, emp))
        else {}
    )
    _acks, created = pol.acknowledge(existing, v, emp, positions, datetime.now())
    if created:
        position = sorted(positions & v.required_positions)[0]
        frappe.get_doc({
            "doctype": c.POLICY_ACK, "ack_key": _ack_name(policy_code, version, emp),
            "policy_code": policy_code, "version": version, "employee": emp, "position": position,
            "content_hash": v.content_hash, "acked_at": datetime.now(),
        }).insert()  # fmt: skip
    return {"policy_code": policy_code, "version": version, "created": created}


def _ack_name(code: str, version: int, emp: str) -> str:
    return f"{code}-v{version}-{emp}"


def my_pending() -> list[dict[str, Any]]:
    """Chính sách đang hiệu lực thuộc vị trí của tôi mà chưa xác nhận."""
    emp, positions = _me()
    check(c.M, "read", Record(owner=frappe.session.user))
    out: list[dict[str, Any]] = []
    for p in frappe.get_all(c.POLICY, fields=["policy_code", "current_version"]):
        if not p.current_version:
            continue
        v = _load(str(p.policy_code), int(p.current_version))
        if v.status is not pol.PolicyStatus.PUBLISHED or not (positions & v.required_positions):
            continue
        if not frappe.db.exists(c.POLICY_ACK, _ack_name(v.policy_code, v.version, emp)):
            out.append({"policy_code": v.policy_code, "version": v.version, "title": v.title})
    return out


def unread_report(policy_code: str, version: int) -> dict[str, Any]:
    """Báo cáo ai chưa đọc (cần quyền `export`: nhân sự/quản lý xem toàn công ty)."""
    check(c.M, "export")
    v = _load(policy_code, version)
    emps = [
        pol.EmployeeRef(str(e.name), frozenset([str(e.designation)] if e.designation else []))
        for e in frappe.get_all(
            "Employee", filters={"status": "Active"}, fields=["name", "designation"]
        )
    ]
    acks: dict[pol.AckKey, pol.Ack] = {}
    for a in frappe.get_all(
        c.POLICY_ACK,
        filters={"policy_code": policy_code, "version": version},
        fields=["employee", "position", "content_hash", "acked_at"],
    ):
        acks[pol.ack_key(v, str(a.employee))] = pol.Ack(
            policy_code, version, str(a.employee), str(a.position or ""), str(a.content_hash or ""),
            a.acked_at,
        )  # fmt: skip
    r = pol.unread_report(v, emps, acks)
    return {
        "policy_code": policy_code, "version": version, "required": r.required, "read": r.read,
        "percent_read": r.percent_read, "unread": list(r.unread), "by_position": dict(r.by_position),
    }  # fmt: skip
