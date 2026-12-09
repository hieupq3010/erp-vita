"""Giữ chỗ tồn FEFO trên ORM Frappe. Quyết định nằm ở vita_core.fefo (thuần, đã có test + Z3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.fefo import Lot, Reservation, reserve_fefo
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import reservation_state as rs

DOCTYPE = "Vita Stock Reservation"


def _lots(item: str, warehouse: str) -> list[Lot]:
    """Khoá dòng lô (SELECT ... FOR UPDATE) để hai giao dịch không giữ trùng cùng một tồn."""
    rows: list[Any] = frappe.db.sql(
        """select b.name as lot_id, b.expiry_date as expiry,
                  coalesce(sum(sle.actual_qty), 0) as qty
           from `tabBatch` b
           join `tabStock Ledger Entry` sle on sle.batch_no = b.name and sle.is_cancelled = 0
           where b.item = %s and sle.warehouse = %s and b.disabled = 0
           group by b.name, b.expiry_date
           for update""",
        (item, warehouse),
        as_dict=True,
    )
    reserved: dict[str, Decimal] = {}
    for r in frappe.get_all(
        DOCTYPE,
        filters={"item": item, "warehouse": warehouse, "status": rs.RESERVED},
        fields=["lot_id", "qty"],
    ):
        reserved[r.lot_id] = reserved.get(r.lot_id, Decimal(0)) + Decimal(str(r.qty))
    out: list[Lot] = []
    for r in rows:
        expiry = r.expiry or date.max
        free = Decimal(str(r.qty)) - reserved.get(r.lot_id, Decimal(0))
        out.append(Lot(r.lot_id, expiry, max(free, Decimal(0))))
    return out


def simulate(item: str, warehouse: str, qty: Decimal) -> Reservation:
    """Không ghi DB."""
    return reserve_fefo(_lots(item, warehouse), qty)


def reserve(item: str, warehouse: str, qty: Decimal, reserved_for: str) -> Reservation:
    lots = _lots(item, warehouse)
    before = sum((lot.available for lot in lots), Decimal(0))
    res = reserve_fefo(lots, qty)
    expiry = {lot.lot_id: lot.expiry for lot in lots}
    for lot_id, take in res.allocations:
        doc = frappe.new_doc("Vita Stock Reservation")
        doc.update(
            {
                "item": item,
                "warehouse": warehouse,
                "qty": float(take),  # cột Float của DocType; số học đã xong bằng Decimal
                "lot_id": lot_id,
                "expiry_date": expiry[lot_id],
                "reserved_for": reserved_for,
                "status": rs.RESERVED,
            }
        )
        doc.insert()
    after = sum((lot.available for lot in _lots(item, warehouse)), Decimal(0))
    assert_invariant(after >= 0 and before - after == qty - res.shortage, "inventory.reserve")
    return res


def _transition_all(reserved_for: str, action: str, reason: str) -> int:
    """Khoá các dòng của chứng từ (FOR UPDATE) rồi chỉ chuyển dòng còn RESERVED (idempotent)."""
    rows: list[Any] = frappe.db.sql(
        f"select name, status from `tab{DOCTYPE}` where reserved_for = %s for update",  # noqa: S608
        (reserved_for,),
        as_dict=True,
    )
    changed = 0
    for r in rows:
        status = r.status or rs.RESERVED  # dòng cũ chưa có cột status = đang giữ
        if not rs.can_transition(status, action):
            continue  # đã CONSUMED/RELEASED: không đổi (trạng thái cuối)
        new_status = rs.transition(status, action)
        values: dict[str, Any] = {"status": new_status}
        if new_status == rs.RELEASED:
            values["released_at"] = frappe.utils.now_datetime()
            values["release_reason"] = reason
        frappe.db.set_value(DOCTYPE, r.name, values)
        changed += 1
    return changed


def release_reservation(reserved_for: str, reason: str) -> int:
    """Huỷ giữ chỗ của một chứng từ: RESERVED -> RELEASED, trả 100% tồn. Gọi lại = không làm gì."""
    return _transition_all(reserved_for, rs.RELEASE, reason)


def consume_reservation(reserved_for: str) -> int:
    """Hàng đã xuất kho (Stock Ledger Entry): RESERVED -> CONSUMED, không còn tính là giữ chỗ."""
    return _transition_all(reserved_for, rs.CONSUME, "")
