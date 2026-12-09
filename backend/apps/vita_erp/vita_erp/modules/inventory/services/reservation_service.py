"""Giữ chỗ tồn FEFO trên ORM Frappe. Quyết định nằm ở vita_core.fefo (thuần, đã có test + Z3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.fefo import Lot, Reservation, reserve_fefo
from vita_erp.vita_core.invariants import assert_invariant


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
        "Vita Stock Reservation",
        filters={"item": item, "warehouse": warehouse},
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
            }
        )
        doc.insert()
    after = sum((lot.available for lot in _lots(item, warehouse)), Decimal(0))
    assert_invariant(after >= 0 and before - after == qty - res.shortage, "inventory.reserve")
    return res


def release(reserved_for: str) -> int:
    names = frappe.get_all(
        "Vita Stock Reservation", filters={"reserved_for": reserved_for}, pluck="name"
    )
    for n in names:
        frappe.delete_doc("Vita Stock Reservation", n)
    return len(names)
