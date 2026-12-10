"""Dịch vụ báo giá (ORM Frappe). Quyết định nằm ở sales.domain.quotation."""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.sales.domain import quotation as q
from vita_erp.vita_core.db_retry import retry_on_lock_conflict
from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.frappe_api import get_setting
from vita_erp.vita_core.ports_registry import get_ports

DOCTYPE = "Vita Sales Quotation"


class QuotationError(VitaError):
    code = "ERR_QUOTATION"
    http_status = 400


def _parse(lines: str | Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    try:
        data = json.loads(lines) if isinstance(lines, str) else list(lines)
    except ValueError as e:
        raise QuotationError("lines is not valid JSON") from e
    if not isinstance(data, list) or not data:
        raise QuotationError("quotation needs at least one line")
    return data


def _finite(value: Any, field: str) -> Decimal:
    """Số hữu hạn từ đầu vào: NaN/Infinity/chuỗi rác là lỗi đầu vào sạch (400), không phải lỗi
    500."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as e:
        raise QuotationError(f"line field {field} is not a number") from e
    if not number.is_finite():
        raise QuotationError(f"line field {field} must be a finite number")
    return number


def _quote_lines(data: Sequence[dict[str, Any]]) -> list[q.QuoteLine]:
    out: list[q.QuoteLine] = []
    for d in data:
        if not isinstance(d, dict):
            raise QuotationError("each line must be an object")
        for key in ("qty", "unit_price"):
            if key not in d:
                raise QuotationError(f"line is missing {key}")
        out.append(
            q.QuoteLine(
                _finite(d["qty"], "qty"),
                _finite(d["unit_price"], "unit_price"),
                _finite(d.get("tax_rate", 0), "tax_rate"),
            )
        )
    return out


def _check_below_cost(
    data: Sequence[dict[str, Any]], lines: Sequence[q.QuoteLine], can_override_price: bool
) -> None:
    """Fail closed: người không có `override_price` chỉ báo được dòng có mặt hàng, có giá vốn
    dương và
    đơn giá không thấp hơn giá vốn. Thiếu mặt hàng hoặc thiếu giá vốn = từ chối (không bỏ qua im
    lặng)."""
    if can_override_price:
        return
    for d, line in zip(data, lines, strict=True):
        item = d.get("item")
        if not item:
            raise QuotationError("every line needs an item so its cost can be checked")
        raw_cost = frappe.db.get_value("Item", item, "valuation_rate")
        cost = _finite(raw_cost, "valuation_rate") if raw_cost not in (None, "") else Decimal(0)
        if cost <= 0:
            raise QuotationError(f"no cost known for {item}: override_price is required")
        if line.unit_price < cost:
            raise QuotationError(f"price below cost for {item} needs override_price")


def simulate_quotation(
    lines: str | Sequence[dict[str, Any]], tax_inclusive: bool
) -> dict[str, str]:
    t = q.quotation_totals(_quote_lines(_parse(lines)), bool(tax_inclusive))
    return {"net": str(t.net), "tax": str(t.tax), "total": str(t.total)}


def create_quotation(
    customer: str,
    lines: str | Sequence[dict[str, Any]],
    tax_inclusive: bool,
    *,
    can_override_price: bool,
) -> dict[str, Any]:
    data = _parse(lines)
    parsed = _quote_lines(data)
    _check_below_cost(data, parsed, can_override_price)
    t = q.quotation_totals(parsed, bool(tax_inclusive))
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "customer": customer,
            "tax_inclusive": int(bool(tax_inclusive)),
            "lines_json": json.dumps(data),
            "total": t.total,
            "status": q.DRAFT,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api (Employee không còn DocPerm ghi)
    return {"name": doc.name, "status": doc.status, "total": str(t.total)}


def update_quotation(
    name: str,
    lines: str | Sequence[dict[str, Any]],
    tax_inclusive: bool,
    *,
    can_override_price: bool,
) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    if not q.can_edit(doc.status):
        raise q.BadTransitionError(f"cannot edit quotation in status {doc.status}")
    data = _parse(lines)
    parsed = _quote_lines(data)
    _check_below_cost(data, parsed, can_override_price)
    t = q.quotation_totals(parsed, bool(tax_inclusive))
    doc.lines_json = json.dumps(data)
    doc.tax_inclusive = int(bool(tax_inclusive))
    doc.total = t.total
    if doc.status == q.REJECTED:
        q.assert_transition(doc.status, q.DRAFT)
        doc.status = q.DRAFT
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "status": doc.status, "total": str(t.total)}


def submit_for_approval(name: str) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    q.assert_transition(doc.status, q.PENDING)
    outcome = get_ports().approval.request(
        DOCTYPE, doc.name, Decimal(str(doc.total)), frappe.session.user
    )
    doc.status = q.PENDING
    if outcome.approved and not outcome.pending:
        q.assert_transition(doc.status, q.APPROVED)
        doc.status = q.APPROVED
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "status": doc.status, "reason": outcome.reason}


def finalize_approval(name: str, approved: bool) -> dict[str, Any]:
    """Nhận kết quả duyệt: Pending Approval -> Approved/Rejected. Idempotent: báo giá không còn ở
    Pending Approval (đã huỷ, đã xác nhận...) thì giữ nguyên."""
    status = frappe.db.get_value(DOCTYPE, name, "status")
    if status != q.PENDING:  # không còn chờ duyệt (hoặc phiếu duyệt trỏ tới chứng từ không có)
        return {"name": name, "status": status}
    target = q.APPROVED if approved else q.REJECTED
    q.assert_transition(status, target)
    doc = frappe.get_doc(DOCTYPE, name)
    doc.status = target
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "status": doc.status}


def _default_warehouse() -> str:
    """Kho mặc định cho dòng thiếu `warehouse`: Vita ERP Settings, rồi Stock Settings."""
    wh = get_setting("vita_default_warehouse")
    if not wh:
        # v16 bỏ `default_warehouse` khỏi Stock Settings: chỉ đọc khi trường còn tồn tại.
        try:
            has = frappe.get_meta("Stock Settings").has_field("default_warehouse")
        except Exception:  # meta thiếu thì coi như không có trường
            has = False
        if has:
            wh = frappe.db.get_single_value("Stock Settings", "default_warehouse")
    return str(wh or "")


@retry_on_lock_conflict
def confirm_quotation(name: str) -> dict[str, Any]:
    """Approved -> Confirmed và giữ chỗ tồn từng dòng trong MỘT giao dịch.

    Lỗi ở bất kỳ bước nào (thiếu tồn, mod_inventory tắt mà có dòng tồn kho) làm Frappe rollback,
    nên không có giữ chỗ một phần và trạng thái không đổi.
    """
    doc = frappe.get_doc(DOCTYPE, name)
    required = q.confirm_plan(doc.status, json.loads(doc.lines_json or "[]"), _default_warehouse())
    get_ports().stock_reservation.reserve(doc.name, required)
    doc.status = q.CONFIRMED
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "status": doc.status}


def cancel_quotation(name: str) -> dict[str, Any]:
    """Chuyển Cancelled, trả giữ chỗ và đóng mọi phiếu duyệt còn mở trong MỘT giao dịch.

    Idempotent: huỷ lặp không lỗi, không đổi tồn, không đóng thêm phiếu nào.
    """
    doc = frappe.get_doc(DOCTYPE, name)
    changed = q.cancel_plan(doc.status)
    ports = get_ports()
    released = ports.stock_reservation.release(doc.name, q.CANCEL_REASON)
    approvals_closed = ports.approval.cancel_open_requests(DOCTYPE, doc.name, q.CANCEL_REASON)
    if changed:
        doc.status = q.CANCELLED
        doc.save(ignore_permissions=True)
    return {
        "name": doc.name,
        "status": doc.status,
        "released": released,
        "approvals_closed": approvals_closed,
    }
