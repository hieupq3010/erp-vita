"""Hạn mức thầu: mô phỏng, tạo/huỷ đơn gọi hàng (khoá dòng Vita Tender trước khi đọc called_qty)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain.contract_quota import QuotaResult, check_call_off, release_quota
from . import stock_service
from .logic import can_cancel_call_off, parse_date, tender_ceiling_ok, to_dec

MODULE = "mod_tender_moq"
TENDER = "Vita Tender"
CALL_OFF = "Vita Tender Call Off"
CALL_OFF_LINE = "Vita Call Off Line"
TENDER_ITEM = "Vita Tender Item"
DEMAND = "Vita Demand Request"
POOL = "Vita Purchase Pool"
POOL_LINE = "Vita Pool Line"


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(owner=doc.owner, department=doc.department, branch=doc.branch)


def _lock_tender(name: str) -> Any:
    """Đọc doc bằng `get_doc(for_update=True)`: một câu SELECT ... FOR UPDATE (đọc hiện tại) vừa
    khoá
    vừa trả giá trị mới nhất. Khoá bằng câu riêng rồi `get_doc` thường là SAI: ảnh chụp REPEATABLE
    READ mở từ trước có thể trả called_qty cũ và hai đơn song song cùng lọt qua hạn mức."""
    try:
        return frappe.get_doc(TENDER, name, for_update=True)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"tender {name} not found") from e


def _quota(t: Any, qty: Decimal) -> QuotaResult:
    return check_call_off(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
        qty,
    )


def _inv(t: Any, name: str) -> None:
    assert_invariant(
        tender_ceiling_ok(
            to_dec(t.called_qty),
            to_dec(t.won_qty),
            to_dec(t.amended_delta),
            to_dec(t.tolerance_percent),
        ),
        name,
    )


def _result(r: QuotaResult) -> dict[str, Any]:
    return {
        "effective_won_qty": str(r.effective_won_qty),
        "max_allowed_qty": str(r.max_allowed_qty),
        "total_after": str(r.total_after),
        "uses_tolerance": r.uses_tolerance,
    }


def simulate_call_off(tender: str, qty: Any) -> dict[str, Any]:
    t = frappe.get_doc(TENDER, tender)
    check(MODULE, "read", _record(t))
    return _result(_quota(t, to_dec(qty)))  # TenderQuotaExceededError -> 409


def _clean_lines(tender: str, lines: list[dict[str, Any]] | None) -> list[tuple[str, Decimal]]:
    """Dòng hàng của đơn gọi: gộp trùng mặt hàng, SL > 0, mặt hàng phải thuộc danh mục trúng thầu (nếu có)."""
    if not lines:
        return []
    merged: dict[str, Decimal] = {}
    for i, ln in enumerate(lines, 1):
        item = str(ln.get("item", "")).strip()
        q = to_dec(ln.get("qty"))
        if not item or q <= 0:
            raise InvalidArgumentError(f"Dòng {i}: cần mặt hàng và số lượng lớn hơn 0.")
        merged[item] = merged.get(item, Decimal(0)) + q
    allowed = set(frappe.get_all(TENDER_ITEM, filters={"tender": tender}, pluck="item"))
    bad = sorted(k for k in merged if allowed and k not in allowed)
    if bad:
        raise InvalidArgumentError(f"Mặt hàng không thuộc danh mục trúng thầu: {', '.join(bad)}.")
    return list(merged.items())


def create_call_off(
    tender: str,
    qty: Any,
    delivery_date: Any,
    lines: list[dict[str, Any]] | None = None,
    hospital_doc_ref: str = "",
    dispatch_text: str = "",
) -> dict[str, Any]:
    dd = parse_date(delivery_date)
    t0 = frappe.get_doc(TENDER, tender)
    check(MODULE, "create", _record(t0))
    parts = _clean_lines(tender, lines)
    q = sum((x for _, x in parts), Decimal(0)) if parts else to_dec(qty)
    t = _lock_tender(tender)
    _inv(t, "tender.called_within_ceiling.before")
    res = _quota(t, q)
    doc = frappe.get_doc(
        {
            "doctype": CALL_OFF,
            "tender": tender,
            "qty": float(q),
            "delivery_date": dd,
            "status": "Open",
            "allocation_status": "RECEIVED",
            "received_on": frappe.utils.getdate(),
            "hospital_doc_ref": hospital_doc_ref.strip(),
            "dispatch_text": dispatch_text,
            "department": t.department,
            "branch": t.branch,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở check()
    for item, part in parts:
        frappe.get_doc(
            {
                "doctype": CALL_OFF_LINE,
                "call_off": doc.name,
                "item": item,
                "qty": float(part),
                "uses_tolerance_warning": 1 if res.uses_tolerance else 0,
                "department": t.department,
                "branch": t.branch,
            }
        ).insert(ignore_permissions=True)
    t.db_set("called_qty", float(res.total_after))
    _inv(t, "tender.called_within_ceiling.after")
    if parts:
        assert_invariant(
            sum((x for _, x in parts), Decimal(0)) == q, "call_off.lines_sum_equals_qty"
        )
    return {"name": doc.name, **_result(res)}


def cancel_call_off(name: str) -> dict[str, Any]:
    check(MODULE, "cancel", _record(frappe.get_doc(CALL_OFF, name)))
    # Khoá đơn gọi hàng rồi KIỂM LẠI trạng thái trên bản vừa khoá (huỷ đồng thời: lần hai thấy
    # Cancelled và dừng, không trả hạn mức hai lần). Thứ tự khoá cố định: đơn gọi hàng -> thầu.
    co = frappe.get_doc(CALL_OFF, name, for_update=True)
    if not can_cancel_call_off(co.status):
        raise ValueError(f"call-off is {co.status}")
    t = _lock_tender(co.tender)
    _inv(t, "tender.called_within_ceiling.before")
    new_called = release_quota(to_dec(t.called_qty), to_dec(co.qty))
    co.db_set("status", "Cancelled")
    t.db_set("called_qty", float(new_called))
    _inv(t, "tender.called_within_ceiling.after")
    # Nhả giữ chỗ FEFO và huỷ nhu cầu mua chưa vào rổ/PO (TC-C2); nhu cầu đã thành PO giữ nguyên.
    released = stock_service.release_for(co.name, "call-off cancelled")
    open_demands = frappe.get_all(
        DEMAND,
        filters={
            "call_off": co.name,
            "status": ["in", ["OPEN", "VERIFIED", "AIR_APPROVAL", "IN_POOL"]],
        },
        fields=["name", "pool", "status"],
    )
    for d in open_demands:
        frappe.db.set_value(DEMAND, d.name, "status", "CANCELLED")
        if d.status == "IN_POOL" and d.pool and not frappe.db.get_value(POOL, d.pool, "locked"):
            # rút dòng nhu cầu khỏi rổ chưa khoá (rổ đã khoá/phát PO giữ nguyên)
            for ln in frappe.get_all(
                POOL_LINE,
                filters={"pool": d.pool, "participant": f"Nhu cầu {d.name}"},
                pluck="name",
            ):
                frappe.db.set_value(POOL_LINE, ln, "commitment_status", "WITHDRAWN")
    co.db_set("allocation_status", "RECEIVED")
    write_audit(
        CALL_OFF, co.name, "cancel", {"released": released, "demands_cancelled": len(open_demands)}
    )
    return {
        "name": co.name,
        "status": "Cancelled",
        "called_qty": str(new_called),
        "released_reservations": released,
        "demands_cancelled": len(open_demands),
    }


def today() -> date:
    return frappe.utils.getdate()


# Tên công khai cho các dịch vụ khác của module (calloff_service, tower_service).
clean_lines = _clean_lines
lock_tender = _lock_tender
quota_check = _quota
check_ceiling = _inv
