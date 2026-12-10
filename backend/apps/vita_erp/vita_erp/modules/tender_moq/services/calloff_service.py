"""Chi tiết đơn gọi hàng: lưới phân bổ (tồn vật lý vs tồn đạt chuẩn), xác nhận giữ chỗ FEFO + đẩy phần thiếu,
AI bóc tách công văn (chỉ đề xuất), thay dòng hàng khi chưa giữ chỗ."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.db_retry import retry_on_lock_conflict
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import allocation as al
from ..domain.errors import AiUnavailableError, AlreadyAllocatedError
from ..domain.shelf_life_fefo import Requirement
from ..ports import tender_ai
from . import common as c
from . import demand_service, stock_service, tender_service
from .logic import parse_date, to_dec

EDITABLE = (al.RECEIVED,)


def _get(call_off: str, *, for_update: bool = False) -> Any:
    try:
        return frappe.get_doc(c.CALL_OFF, call_off, for_update=for_update)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"đơn gọi hàng {call_off} không tồn tại") from e


def _req(t: Any, delivery: date) -> Requirement:
    return Requirement(
        delivery_date=delivery,
        min_months=to_dec(t.min_shelf_life_months),
        min_ratio=to_dec(t.min_shelf_life_ratio),
        require_full_compliance=bool(t.require_full_compliance),
    )


def _requirement_dict(t: Any, label: str) -> dict[str, Any]:
    return {
        "min_months": str(to_dec(t.min_shelf_life_months)),
        "min_ratio": str(to_dec(t.min_shelf_life_ratio)),
        "require_full_compliance": bool(t.require_full_compliance),
        "reserved_for": label,
    }


def _lines(co: str) -> list[Any]:
    return frappe.get_all(
        c.CALL_OFF_LINE,
        filters={"call_off": co},
        fields=[
            "name",
            "item",
            "qty",
            "allocated_qty",
            "shortage_qty",
            "uses_tolerance_warning",
            "branch_color",
        ],
        order_by="creation asc",
        limit_page_length=200,
    )


def _label(t: Any) -> str:
    from .contract_service import standard_label

    return standard_label(
        to_dec(t.min_shelf_life_months),
        to_dec(t.min_shelf_life_ratio),
        bool(t.require_full_compliance),
    )


def _grid(co: Any, t: Any, lines: list[Any]) -> list[dict[str, Any]]:
    today = c.today()
    delivery = parse_date(co.delivery_date)
    frozen = (co.allocation_status or al.RECEIVED) != al.RECEIVED
    names = c.item_names(ln.item for ln in lines)
    out: list[dict[str, Any]] = []
    for ln in lines:
        need = to_dec(ln.qty)
        st = c.item_stock(ln.item, _req(t, delivery))
        sla, default = c.sla_for(ln.item, delivery, today)
        level = (
            sla.level if co.status == "Open" else al.NONE
        )  # đơn đã đóng/huỷ: đèn lead time không còn ý nghĩa
        if frozen:  # đã giữ chỗ: hiển thị kết quả đã chốt (tồn đạt chuẩn hiện tại đã trừ phần giữ của đơn này)
            allocated, shortage = to_dec(ln.allocated_qty), to_dec(ln.shortage_qty)
            row = al.GridRow(
                st.physical,
                st.eligible,
                need,
                allocated,
                shortage,
                max(Decimal(0), st.physical - st.eligible),
                al.classify_branch(need, allocated, level),
            )
        else:
            row = al.grid_row(st.physical, st.eligible, need, level)
        out.append({
            "line": ln.name, "item": ln.item, "item_name": names.get(ln.item, ln.item), "need": c.s(row.need), "physical": c.s(row.physical), "eligible": c.s(row.eligible),
            "excluded": c.s(row.excluded), "allocatable": c.s(row.allocatable), "shortage": c.s(row.shortage), "branch": row.branch,
            "lead_light": level, "slack_sea": sla.slack_sea, "slack_air": sla.slack_air, "latest_po_sea": sla.latest_po_sea.isoformat(), "mode": sla.recommended_mode,
            "default_lead_time": default, "tolerance_warning": bool(ln.uses_tolerance_warning),
        })  # fmt: skip
    return out


def _status_of(grid: list[dict[str, Any]]) -> str:
    return al.allocation_status(
        [Decimal(g["need"]) for g in grid], [Decimal(g["allocatable"]) for g in grid]
    )


def detail(call_off: str) -> dict[str, Any]:
    co = _get(call_off)
    check(c.MODULE, "read", c.rec_of(co))
    t = frappe.get_doc(c.TENDER, co.tender)
    lines = _lines(call_off)
    grid = _grid(co, t, lines)
    ai_on = c.module_on(c.AI_MODULE)
    ai_ok, ai_reason = (False, "")
    if ai_on:
        ai_ok, ai_reason = tender_ai().available()
    status = co.allocation_status or al.RECEIVED
    demands = frappe.get_all(
        c.DEMAND,
        filters={"call_off": call_off},
        fields=[
            "name",
            "item",
            "qty",
            "status",
            "sla_risk_level",
            "recommended_mode",
            "po_reference",
            "pool",
        ],
        order_by="creation asc",
        limit_page_length=100,
    )
    can_write = c.allowed(c.MODULE, "create", co) and co.status == "Open"
    zero = Decimal(0)
    return {
        "name": co.name, "tender": co.tender, "tender_name": t.tender_name, "hospital": t.customer or "", "contract_no": t.contract_no or "", "status": co.status,
        "allocation_status": status, "delivery_date": str(co.delivery_date)[:10], "received_on": str(co.received_on)[:10] if co.received_on else None, "hospital_doc_ref": co.hospital_doc_ref or "",
        "dispatch_text": co.dispatch_text or "", "qty": c.s(to_dec(co.qty)), "standard_label": _label(t),
        "requirement": {"min_months": c.s(to_dec(t.min_shelf_life_months)), "min_ratio": c.s(to_dec(t.min_shelf_life_ratio)), "require_full_compliance": bool(t.require_full_compliance)},
        "grid": grid, "worst": al.worst(g["branch"] for g in grid),
        "totals": {"need": c.s(sum((Decimal(g["need"]) for g in grid), zero)), "allocatable": c.s(sum((Decimal(g["allocatable"]) for g in grid), zero)), "shortage": c.s(sum((Decimal(g["shortage"]) for g in grid), zero))},
        "demands": [{"name": d.name, "item": d.item, "qty": c.s(to_dec(d.qty)), "status": d.status, "light": d.sla_risk_level or "NONE", "mode": d.recommended_mode or "", "po": d.po_reference or "", "pool": d.pool or ""} for d in demands],
        "ai": {"module_on": ai_on, "available": ai_ok, "reason": ai_reason},
        "caps": {"confirm": can_write and status in EDITABLE and bool(lines), "edit_lines": can_write and status in EDITABLE, "cancel": c.allowed(c.MODULE, "cancel", co) and co.status == "Open"},
    }  # fmt: skip


# ------------------------------------------------------------------ xác nhận giữ chỗ FEFO + đẩy phần thiếu
@retry_on_lock_conflict
def confirm_allocation(call_off: str, simulate: Any = 0) -> dict[str, Any]:
    """Giữ chỗ FEFO từng dòng; phần thiếu sinh nhu cầu mua. `simulate=1`: chỉ tính, không ghi DB."""
    co0 = _get(call_off)
    sim = simulate in (1, True, "1", "true", "True")
    check(c.MODULE, "read" if sim else "create", c.rec_of(co0))
    t = frappe.get_doc(c.TENDER, co0.tender)
    if sim:
        grid = _grid(co0, t, _lines(call_off))
        return {"simulated": True, "allocation_status": _status_of(grid), "grid": grid}
    co = _get(call_off, for_update=True)
    if co.status != "Open":
        raise InvalidArgumentError("Đơn gọi hàng không còn mở.")
    if (co.allocation_status or al.RECEIVED) != al.RECEIVED:
        raise AlreadyAllocatedError("Đơn gọi hàng này đã được giữ chỗ.")
    lines = _lines(call_off)
    if not lines:
        raise InvalidArgumentError("Đơn gọi hàng chưa có dòng hàng nào.")
    delivery = parse_date(co.delivery_date)
    today = c.today()
    needs: list[Decimal] = []
    got: list[Decimal] = []
    colors: list[str] = []
    created: list[str] = []
    for ln in lines:
        need = to_dec(ln.qty)
        res = stock_service.reserve_stock(ln.item, need, delivery, _requirement_dict(t, co.name))
        taken = to_dec(res["reserved_qty"])
        short = need - taken
        assert_invariant(
            taken + short == need and taken >= 0 and short >= 0, "call_off.line_allocation_balanced"
        )
        level = c.sla_for(ln.item, delivery, today)[0].level
        color = al.classify_branch(need, taken, level)
        frappe.db.set_value(
            c.CALL_OFF_LINE,
            ln.name,
            {"allocated_qty": float(taken), "shortage_qty": float(short), "branch_color": color},
        )
        needs.append(need)
        got.append(taken)
        colors.append(color)
        if short > 0:
            created.append(
                demand_service.create_shortage_demand(
                    item=ln.item,
                    qty=short,
                    call_off=co.name,
                    tender=co.tender,
                    required=delivery,
                    department=co.department,
                    branch=co.branch,
                )
            )
    status = al.allocation_status(needs, got)
    co.db_set("allocation_status", status)
    co.db_set("sla_risk_level", al.worst(colors))
    write_audit(c.CALL_OFF, co.name, "confirm_allocation", {"status": status, "demands": created})
    return {
        "simulated": False,
        "name": co.name,
        "allocation_status": status,
        "reserved": c.s(sum(got, Decimal(0))),
        "shortage": c.s(sum(needs, Decimal(0)) - sum(got, Decimal(0))),
        "demands": created,
    }


# ------------------------------------------------------------------ AI bóc tách công văn + thay dòng
def ai_parse_dispatch(call_off: str, text: str = "") -> dict[str, Any]:
    """Đề xuất dòng hàng từ công văn (không ghi). AI/module tắt -> ERR_AI_UNAVAILABLE."""
    co = _get(call_off)
    check(c.MODULE, "create", c.rec_of(co))
    src = (text or co.dispatch_text or "").strip()
    if not src:
        raise InvalidArgumentError("Chưa có nội dung công văn để bóc tách.")
    port = tender_ai()
    ok, reason = port.available()
    if not ok:
        raise AiUnavailableError(reason)
    parsed = port.parse_dispatch(src)
    allowed = set(frappe.get_all(c.TENDER_ITEM, filters={"tender": co.tender}, pluck="item"))
    names = c.item_names(str(i.get("item", "")) for i in parsed.get("items", []))
    for i in parsed.get("items", []):
        i["matched"] = i.get("item", "") in names and (not allowed or i.get("item", "") in allowed)
    return {"simulated": True, "proposal": parsed}


def replace_lines(
    call_off: str,
    lines: list[dict[str, Any]],
    dispatch_text: str = "",
    hospital_doc_ref: str = "",
    delivery_date: str = "",
) -> dict[str, Any]:
    """Thay toàn bộ dòng hàng khi đơn CHƯA giữ chỗ; hạn mức thầu được tính lại (tăng thì kiểm trần)."""
    co0 = _get(call_off)
    check(c.MODULE, "create", c.rec_of(co0))
    co = _get(call_off, for_update=True)
    if co.status != "Open" or (co.allocation_status or al.RECEIVED) != al.RECEIVED:
        raise AlreadyAllocatedError("Đơn đã giữ chỗ: huỷ đơn rồi tạo lại nếu cần đổi dòng hàng.")
    parts = tender_service.clean_lines(co.tender, lines)
    if not parts:
        raise InvalidArgumentError("Cần ít nhất một dòng hàng.")
    new_total = sum((q for _, q in parts), Decimal(0))
    t = tender_service.lock_tender(co.tender)
    old_total = to_dec(co.qty)
    base = t.called_qty
    t.called_qty = float(to_dec(base) - old_total)  # tạm bỏ phần cũ để kiểm trần với số mới
    try:
        res = tender_service.quota_check(t, new_total)
    finally:
        t.called_qty = base
    for old in frappe.get_all(c.CALL_OFF_LINE, filters={"call_off": call_off}, pluck="name"):
        frappe.delete_doc(c.CALL_OFF_LINE, old, ignore_permissions=True, force=True)
    for item, q in parts:
        frappe.get_doc(
            {
                "doctype": c.CALL_OFF_LINE,
                "call_off": call_off,
                "item": item,
                "qty": float(q),
                "uses_tolerance_warning": 1 if res.uses_tolerance else 0,
                "department": co.department,
                "branch": co.branch,
            }
        ).insert(ignore_permissions=True)
    vals: dict[str, Any] = {"qty": float(new_total)}
    if dispatch_text:
        vals["dispatch_text"] = dispatch_text
    if hospital_doc_ref:
        vals["hospital_doc_ref"] = hospital_doc_ref.strip()
    if delivery_date:
        vals["delivery_date"] = parse_date(delivery_date)
    co.db_set(vals)
    t.db_set("called_qty", float(res.total_after))
    tender_service.check_ceiling(t, "tender.called_within_ceiling.after")
    write_audit(c.CALL_OFF, call_off, "replace_lines", {"lines": len(parts), "qty": str(new_total)})
    return {"name": call_off, "qty": c.s(new_total), "lines": len(parts)}
