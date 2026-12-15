"""Đề nghị duyệt ngoại lệ (thay NVM Exception): người đề nghị nêu chứng từ, chi tiết, lý do; đi qua cùng
engine duyệt nhiều cấp T5 của phiếu duyệt. Kết quả ghi lại ở handler `on_approval_result`.
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.errors import ApprovalError, InvalidArgumentError
from vita_erp.vita_core.frappe_api import (
    can,
    check,
    requested_modules,
    verify_approval_result,
    write_audit,
)

from ..domain import ticket_types as tt
from . import approval_service as svc

MODULE = "mod_approvals"
DT = "Vita Exception Request"
_FIELDS = ["name", "exception_type", "reference_doctype", "reference_name", "detail", "reason", "status", "owner",
           "approval_request", "creation"]  # fmt: skip


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _row(r: Any) -> dict[str, Any]:
    g = r.get if isinstance(r, dict) else lambda k: getattr(r, k, None)
    out = {k: _s(g(k)) for k in _FIELDS}
    out["requester"] = out.pop("owner")
    out["creation"] = out["creation"][:16]
    return out


def create(
    exception_type: str, reference_doctype: str, reference_name: str, detail: str, reason: str
) -> dict[str, Any]:
    """Tạo đề nghị và gửi duyệt ngay (người đề nghị = người gọi; không tự duyệt được)."""
    check(MODULE, "create")
    try:
        et, dt, nm, de, re_ = tt.clean_exception(
            exception_type, reference_doctype, reference_name, detail, reason
        )
    except ApprovalError as e:
        raise InvalidArgumentError(str(e)) from e
    doc = frappe.get_doc({"doctype": DT, "exception_type": et, "reference_doctype": dt, "reference_name": nm,
                          "detail": de, "reason": re_, "status": "Pending Approval", "amount": 0})  # fmt: skip
    doc.insert()
    req = svc.submit_for_ref(DT, doc.name, frappe.session.user)
    doc.approval_request = req
    doc.save(ignore_permissions=True)
    write_audit(DT, doc.name, "create", {"type": et, "ref": f"{dt}:{nm}", "request": req})
    return _row(doc)


def list_requests(scope: str = "mine") -> list[dict[str, Any]]:
    """mine = tôi đề nghị; all = mọi đề nghị (chỉ người có quyền duyệt)."""
    check(MODULE, "read")
    if scope not in ("mine", "all"):
        raise InvalidArgumentError("scope must be mine or all")
    flt: dict[str, Any] = {}
    if scope == "all":
        check(MODULE, "approve")
    else:
        flt["owner"] = frappe.session.user
    rows = frappe.get_all(
        DT, filters=flt, fields=_FIELDS, order_by="creation desc", limit_page_length=200
    )
    return [_row(r) for r in rows]


def status_of(reference_doctype: str, reference_name: str) -> dict[str, Any]:
    """Tra ngoại lệ gần nhất của một chứng từ (để chứng từ khác biết đã được duyệt ngoại lệ chưa)."""
    check(MODULE, "read")
    rows = frappe.get_all(DT, filters={"reference_doctype": reference_doctype, "reference_name": reference_name},
                          fields=_FIELDS, order_by="creation desc", limit_page_length=1)  # fmt: skip
    if not rows:
        return {"status": "", "approved": False}
    r = rows[0]
    visible = _s(r.get("owner")) == frappe.session.user or can(MODULE, "approve")
    if not visible:
        return {"status": "", "approved": False}
    return {
        "status": _s(r.get("status")),
        "approved": _s(r.get("status")) == "Approved",
        "name": _s(r.get("name")),
    }


def on_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> None:
    """Hook `vita_approval_handlers`: ghi kết quả duyệt vào đề nghị ngoại lệ."""
    if ref_doctype != DT or status not in ("APPROVED", "REJECTED"):
        return
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    if not verify_approval_result(ref_doctype, ref_name, status, request_name):
        return
    doc = frappe.get_doc(DT, ref_name, for_update=True)
    doc.status = "Approved" if status == "APPROVED" else "Rejected"
    doc.save(ignore_permissions=True)
