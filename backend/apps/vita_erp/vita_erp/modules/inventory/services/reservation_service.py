"""Giữ chỗ tồn FEFO trên ORM Frappe. Quyết định nằm ở vita_core.fefo (thuần, đã có test + Z3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.fefo import Lot, Reservation, reserve_fefo
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.locking import (
    BATCH_MOVEMENTS_OF_ITEM,
    LOCK_BATCHES_OF_ITEM,
    LOCK_READ_RESERVED_OF_ITEM,
    LOCK_RESERVATIONS_OF_DOC,
    READ_RESERVED_OF_ITEM,
    batch_movements_params,
)

from ..domain import reservation_state as rs

DOCTYPE = "Vita Stock Reservation"


def _lots(item: str, warehouse: str, *, lock: bool = True) -> list[Lot]:
    """Khoá các lô của mặt hàng TRƯỚC, rồi đọc tồn và dòng đã giữ (cùng giao dịch, thứ tự `name`).

    Hai giao dịch giữ chỗ cùng mặt hàng bị tuần tự hoá ở bước khoá này nên không giữ trùng một tồn.
    Dòng đã giữ đọc bằng `FOR UPDATE` (đọc hiện tại, bỏ qua ảnh chụp REPEATABLE READ mở trước khoá)
    nên thấy giữ chỗ vừa commit của giao dịch đối thủ; chặn trùng chỉ cần phía này vì giữ chỗ là dữ
    liệu của chính Vita. Tổng Stock Ledger Entry vẫn đọc thường (không khoá sổ kho, tránh chặn nhập/
    xuất và deadlock): một phiếu xuất commit giữa chừng chỉ làm tồn đọc hơi cũ, không gây giữ trùng.
    `lock=False` (mô phỏng, không ghi) bỏ qua khoá và đọc thường.
    Lô đã hết hạn (expiry < hôm nay) không đủ điều kiện giữ chỗ (`reserved <= eligible_on_hand`).
    """
    if lock:
        frappe.db.sql(LOCK_BATCHES_OF_ITEM, (item,))
    rows: list[Any] = frappe.db.sql(
        f"""select b.name as lot_id, b.expiry_date as expiry,
                   coalesce(sum(mv.qty), 0) as qty
            from `tabBatch` b
            join {BATCH_MOVEMENTS_OF_ITEM} on mv.batch_no = b.name
            where b.item = %s and mv.warehouse = %s and b.disabled = 0
              and (b.expiry_date is null or b.expiry_date >= %s)
            group by b.name, b.expiry_date
            order by b.name""",  # noqa: S608  # hằng số SQL nội bộ, giá trị truyền qua tham số
        (*batch_movements_params(item), item, warehouse, date.today().isoformat()),
        as_dict=True,
    )
    reserved: dict[str, Decimal] = {}
    sql = LOCK_READ_RESERVED_OF_ITEM if lock else READ_RESERVED_OF_ITEM
    for r in frappe.db.sql(sql, (item,), as_dict=True):
        if r.warehouse == warehouse:
            reserved[r.lot_id] = reserved.get(r.lot_id, Decimal(0)) + Decimal(str(r.qty))
    out: list[Lot] = []
    for r in rows:
        expiry = r.expiry or date.max
        free = Decimal(str(r.qty)) - reserved.get(r.lot_id, Decimal(0))
        out.append(Lot(r.lot_id, expiry, max(free, Decimal(0))))
    return out


def simulate(item: str, warehouse: str, qty: Decimal) -> Reservation:
    """Không ghi DB: không khoá."""
    return reserve_fefo(_lots(item, warehouse, lock=False), qty)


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
    """Khoá các dòng của chứng từ (theo `name`) rồi chỉ chuyển dòng còn RESERVED (idempotent)."""
    rows: list[Any] = frappe.db.sql(LOCK_RESERVATIONS_OF_DOC, (reserved_for,), as_dict=True)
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
