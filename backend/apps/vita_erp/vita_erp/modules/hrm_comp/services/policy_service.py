"""Dịch vụ kho Chính sách nội bộ: phiên bản bất biến + xác nhận đã đọc theo vị trí."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import can, check, write_audit
from vita_erp.vita_core.rbac import Record

from ..domain import policy as pol
from ..domain.errors import PolicyImmutableError, PolicyStateError
from ..domain.html_sanitize import MAX_HTML_BYTES, plain_text, sanitize_html
from . import common as c

_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")
_STAFF_ACTIONS = ("create", "write", "submit", "export")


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
    found = frozenset(str(p).strip() for p in (data or []) if str(p).strip())
    known = {str(n) for n in frappe.get_all("Designation", pluck="name")}
    unknown = sorted(found - known)
    if unknown:
        raise InvalidArgumentError(f"unknown position: {', '.join(unknown)}")
    return found


def _clean(title: str, body: str) -> tuple[str, str]:
    """Server là nơi làm sạch HTML (không tin trình soạn ở FE): bản lưu luôn là HTML đã lọc."""
    if len(body.encode("utf-8")) > MAX_HTML_BYTES:
        raise InvalidArgumentError("body too large")
    if len(title.strip()) > 140:
        raise InvalidArgumentError("title longer than 140 characters")
    return title.strip(), sanitize_html(body)


def _staff() -> None:
    """Người soạn/duyệt/báo cáo chính sách (nhân viên thường chỉ có `read` cho chính sách của mình)."""
    if any(can(c.M, a) for a in _STAFF_ACTIONS):
        return
    check(c.M, "write")  # ném 403 chuẩn


def create_draft(
    policy_code: str, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    """Tạo bản nháp mới = phiên bản kế tiếp của chính sách (không bao giờ sửa đè bản đã publish)."""
    check(c.M, "create")
    code = policy_code.strip()
    if not _CODE.match(code):
        raise InvalidArgumentError("policy_code must be 1-60 chars of letters, digits, . _ -")
    latest = frappe.get_all(
        c.POLICY_VERSION, filters={"policy_code": code}, fields=["version"],
        order_by="version desc", limit=1,
    )  # fmt: skip
    prev = _load(code, int(latest[0].version)) if latest else None
    if prev is not None and prev.status is pol.PolicyStatus.DRAFT:
        raise InvalidArgumentError("a draft already exists; edit or publish it first")
    clean_title, clean_body = _clean(title, body)
    draft = pol.new_draft(code, prev, clean_title, clean_body, _positions(required_positions))
    if not frappe.db.exists(c.POLICY, code):
        frappe.get_doc({"doctype": c.POLICY, "policy_code": code, "title": draft.title}).insert()
    _store(draft)
    write_audit(c.POLICY_VERSION, _vkey(code, draft.version), "create_draft", {})
    return {"policy_code": code, "version": draft.version, "status": draft.status.value}


def edit_draft(
    policy_code: str, version: int, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    check(c.M, "write")
    clean_title, clean_body = _clean(title, body)
    v = pol.edit_draft(
        _load(policy_code, version, for_update=True),
        clean_title, clean_body, _positions(required_positions),
    )  # fmt: skip
    _store(v)
    return {"policy_code": policy_code, "version": version, "status": v.status.value}


def publish(policy_code: str, version: int, effective_from: str | None = None) -> dict[str, Any]:
    """Publish: khóa nội dung (hash); bản PUBLISHED trước đó chuyển RETIRED."""
    check(c.M, "submit")
    v = _load(policy_code, version, for_update=True)
    if v.status is pol.PolicyStatus.DRAFT and not plain_text(v.body):
        raise PolicyStateError("body is empty")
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
        "body_html": sanitize_html(v.body),  # bản cũ nhập chữ thuần cũng hiển thị an toàn
        "published_at": v.published_at.isoformat() if v.published_at else None,
        "effective_from": v.effective_from.isoformat() if v.effective_from else None,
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
        frappe.get_doc(
            {
                "doctype": c.POLICY_ACK,
                "ack_key": _ack_name(policy_code, version, emp),
                "policy_code": policy_code,
                "version": version,
                "employee": emp,
                "position": position,
                "content_hash": v.content_hash,
                "acked_at": datetime.now(),
            }
        ).insert(
            ignore_permissions=True
        )  # fmt: skip - NV chỉ đọc; service đã suy ra emp/vị trí từ phiên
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
    all_emps = frappe.get_all(
        "Employee", filters={"status": "Active"}, fields=["name", "designation", "employee_name"]
    )
    emps = [
        pol.EmployeeRef(str(e.name), frozenset([str(e.designation)] if e.designation else []))
        for e in all_emps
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
    names = {
        str(e.name): (str(e.employee_name or e.name), str(e.designation or "")) for e in all_emps
    }
    return {
        "policy_code": policy_code, "version": version, "required": r.required, "read": r.read,
        "percent_read": r.percent_read, "unread": list(r.unread), "by_position": dict(r.by_position),
        "people": [
            {"employee": e, "name": names.get(e, (e, ""))[0], "position": names.get(e, (e, ""))[1]}
            for e in r.unread
        ],
    }  # fmt: skip


# ---- Màn Soạn thảo & theo dõi (staff) và màn "Chính sách của tôi" ----


def position_options() -> list[str]:
    check(c.M, "read")
    return sorted(str(n) for n in frappe.get_all("Designation", pluck="name"))


def _read_stats(v: pol.PolicyVersion, emps: list[pol.EmployeeRef]) -> tuple[int, int, int]:
    """(bắt buộc, đã đọc, % đã đọc) của một bản PUBLISHED."""
    acks = {
        pol.ack_key(v, str(a.employee)): pol.Ack(
            v.policy_code, v.version, str(a.employee), "", v.content_hash, datetime.now()
        )
        for a in frappe.get_all(
            c.POLICY_ACK, filters={"policy_code": v.policy_code, "version": v.version},
            fields=["employee"],
        )
    }  # fmt: skip
    r = pol.unread_report(v, emps, acks)
    return r.required, r.read, r.percent_read


def _active_employees() -> list[pol.EmployeeRef]:
    return [
        pol.EmployeeRef(str(e.name), frozenset([str(e.designation)] if e.designation else []))
        for e in frappe.get_all(
            "Employee", filters={"status": "Active"}, fields=["name", "designation"]
        )
    ]


def _version_rows(code: str) -> list[Any]:
    return frappe.get_all(
        c.POLICY_VERSION, filters={"policy_code": code},
        fields=["version", "status", "title", "required_positions", "published_at", "effective_from", "content_hash"],
        order_by="version desc",
    )  # fmt: skip


def overview() -> list[dict[str, Any]]:
    """Mỗi chính sách: bản hiệu lực, bản mới nhất/nháp và tỷ lệ đã đọc của bản hiệu lực."""
    check(c.M, "read")
    _staff()
    show_read = can(c.M, "export")
    emps = _active_employees() if show_read else []
    out: list[dict[str, Any]] = []
    for p in frappe.get_all(c.POLICY, fields=["policy_code", "title", "current_version"]):
        rows = _version_rows(str(p.policy_code))
        if not rows:
            continue
        latest = rows[0]
        draft = next((r for r in rows if str(r.status) == "DRAFT"), None)
        cur = next(
            (r for r in rows if p.current_version and int(r.version) == int(p.current_version)),
            None,
        )
        item: dict[str, Any] = {
            "policy_code": p.policy_code, "title": (cur or latest).title or p.title,
            "current_version": int(p.current_version) if p.current_version else None,
            "latest_version": int(latest.version), "latest_status": str(latest.status),
            "draft_version": int(draft.version) if draft else None,
            "required_positions": json.loads((cur or latest).required_positions or "[]"),
            "published_at": str(cur.published_at) if cur and cur.published_at else None,
            "required": None, "read": None, "percent_read": None,
        }  # fmt: skip
        if show_read and cur is not None:
            v = _load(str(p.policy_code), int(cur.version))
            item["required"], item["read"], item["percent_read"] = _read_stats(v, emps)
        out.append(item)
    return out


def versions(policy_code: str) -> list[dict[str, Any]]:
    """Lịch sử phiên bản v1, v2... kèm tỷ lệ đã đọc của từng bản đã phát hành."""
    check(c.M, "read")
    _staff()
    show_read = can(c.M, "export")
    emps = _active_employees() if show_read else []
    out: list[dict[str, Any]] = []
    for r in _version_rows(policy_code):
        item: dict[str, Any] = {
            "version": int(r.version), "status": str(r.status), "title": r.title or "",
            "required_positions": json.loads(r.required_positions or "[]"),
            "published_at": str(r.published_at) if r.published_at else None,
            "effective_from": str(r.effective_from)[:10] if r.effective_from else None,
            "content_hash": str(r.content_hash or "")[:12],
            "required": None, "read": None, "percent_read": None,
        }  # fmt: skip
        if show_read and str(r.status) != "DRAFT":
            v = _load(policy_code, int(r.version))
            item["required"], item["read"], item["percent_read"] = _read_stats(v, emps)
        out.append(item)
    if not out:
        raise NotFoundError("policy")
    return out


def discard_draft(policy_code: str, version: int) -> dict[str, Any]:
    """Xóa bản NHÁP chưa phát hành (bản đã phát hành bất biến, không xóa)."""
    check(c.M, "write")
    v = _load(policy_code, version, for_update=True)
    if v.status is not pol.PolicyStatus.DRAFT:
        raise PolicyImmutableError(f"{policy_code} v{version} is {v.status.value}")
    frappe.delete_doc(
        c.POLICY_VERSION, _vkey(policy_code, version), ignore_permissions=True, force=True
    )
    if not frappe.get_all(c.POLICY_VERSION, filters={"policy_code": policy_code}, limit=1):
        frappe.delete_doc(c.POLICY, policy_code, ignore_permissions=True, force=True)
    write_audit(c.POLICY_VERSION, _vkey(policy_code, version), "discard_draft", {})
    return {"policy_code": policy_code, "version": version, "discarded": True}


def my_list() -> list[dict[str, Any]]:
    """Chính sách đang hiệu lực áp dụng cho vị trí của tôi, kèm trạng thái đã đọc."""
    emp, positions = _me()
    check(c.M, "read", Record(owner=frappe.session.user))
    out: list[dict[str, Any]] = []
    for p in frappe.get_all(c.POLICY, fields=["policy_code", "current_version"]):
        if not p.current_version:
            continue
        v = _load(str(p.policy_code), int(p.current_version))
        if v.status is not pol.PolicyStatus.PUBLISHED or not (positions & v.required_positions):
            continue
        ack = frappe.db.get_value(
            c.POLICY_ACK, _ack_name(v.policy_code, v.version, emp), "acked_at"
        )
        out.append({
            "policy_code": v.policy_code, "version": v.version, "title": v.title,
            "published_at": v.published_at.isoformat() if v.published_at else None,
            "effective_from": v.effective_from.isoformat() if v.effective_from else None,
            "acked": bool(ack), "acked_at": str(ack) if ack else None,
        })  # fmt: skip
    return out
