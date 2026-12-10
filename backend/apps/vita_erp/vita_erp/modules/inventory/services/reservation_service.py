"""Giữ chỗ tồn FEFO trên ORM Frappe. Quyết định nằm ở vita_core.fefo (thuần, đã có test + Z3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.attribution import clean_reserved_for
from vita_erp.vita_core.db_retry import retry_on_lock_conflict
from vita_erp.vita_core.errors import ReservationConflictError
from vita_erp.vita_core.fefo import Lot, Reservation, reserve_fefo
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.locking import (
    BATCH_MOVEMENTS_OF_ITEM,
    LOCK_BATCHES_OF_ITEM,
    LOCK_READ_RESERVED_OF_ITEM,
    LOCK_RESERVATIONS_OF_DOC_WITH_STATUS,
    READ_RESERVED_OF_ITEM,
    batch_movements_params,
)

from ..domain import reservation_state as rs

DOCTYPE = "Vita Stock Reservation"


def _load(item: str, warehouse: str, *, lock: bool = True) -> tuple[list[Lot], list[Any]]:
    """(lô còn trống, các dòng đang giữ của mặt hàng). Khoá các lô của mặt hàng TRƯỚC, rồi đọc
    tồn và dòng đã giữ (cùng giao dịch, thứ tự `name`).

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
            order by b.name""",  # hằng số SQL nội bộ, giá trị truyền qua tham số
        (*batch_movements_params(item), item, warehouse, date.today().isoformat()),
        as_dict=True,
    )
    reserved: dict[str, Decimal] = {}
    sql = LOCK_READ_RESERVED_OF_ITEM if lock else READ_RESERVED_OF_ITEM
    held: list[Any] = list(frappe.db.sql(sql, (item,), as_dict=True))
    for r in held:
        if r.warehouse == warehouse:
            reserved[r.lot_id] = reserved.get(r.lot_id, Decimal(0)) + Decimal(str(r.qty))
    out: list[Lot] = []
    for r in rows:
        expiry = r.expiry or date.max
        free = Decimal(str(r.qty)) - reserved.get(r.lot_id, Decimal(0))
        out.append(Lot(r.lot_id, expiry, max(free, Decimal(0))))
    return out, held


def _lots(item: str, warehouse: str, *, lock: bool = True) -> list[Lot]:
    return _load(item, warehouse, lock=lock)[0]


def existing_reserved(reserved_for: str, item: str, warehouse: str) -> Decimal:
    """Tổng đang giữ (RESERVED) của một chứng từ cho (mặt hàng, kho); không khoá, dùng để bỏ qua
    bước mô phỏng thiếu tồn khi gọi lại giữ chỗ đã làm (idempotent)."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={
            "reserved_for": reserved_for,
            "item": item,
            "warehouse": warehouse,
            "status": rs.RESERVED,
        },
        fields=["qty"],
    )
    return sum((Decimal(str(r.qty)) for r in rows), Decimal(0))


def simulate(item: str, warehouse: str, qty: Decimal) -> Reservation:
    """Không ghi DB: không khoá."""
    return reserve_fefo(_lots(item, warehouse, lock=False), qty)


@retry_on_lock_conflict
def reserve(item: str, warehouse: str, qty: Decimal, reserved_for: str) -> Reservation:
    """Giữ chỗ FEFO cho một chứng từ. Idempotent theo (reserved_for, item, warehouse): đã có dòng
    RESERVED cho bộ ba này thì KHÔNG giữ thêm (bấm đúp/gọi lại không giữ đôi); trả đúng phần đã giữ
    nếu cùng số lượng, khác số lượng -> ReservationConflictError (trả chỗ cũ trước)."""
    reserved_for = clean_reserved_for(reserved_for)
    lots, held = _load(item, warehouse)  # khoá Batch trước, rồi đọc hiện tại các dòng đã giữ
    mine = [
        r
        for r in held
        if r.warehouse == warehouse and getattr(r, "reserved_for", None) == reserved_for
    ]
    if mine:
        already = sum((Decimal(str(r.qty)) for r in mine), Decimal(0))
        if already != qty:
            raise ReservationConflictError(
                f"{reserved_for} already holds {already} of {item} in {warehouse}; release first"
            )
        return Reservation(tuple((r.lot_id, Decimal(str(r.qty))) for r in mine), Decimal(0))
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
        doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api / cổng StockReservationPort
    after = sum((lot.available for lot in _lots(item, warehouse)), Decimal(0))
    assert_invariant(after >= 0 and before - after == qty - res.shortage, "inventory.reserve")
    return res


def _transition_all(reserved_for: str, action: str, reason: str) -> int:
    """Khoá các dòng của chứng từ (theo `name`) rồi chỉ chuyển dòng còn RESERVED (idempotent)."""
    # Câu khoá đọc luôn cả `status` (đọc hiện tại): không có nó thì dòng đã CONSUMED/RELEASED bị
    # coi là
    # còn RESERVED và bị chuyển nhầm sang RELEASED.
    rows: list[Any] = frappe.db.sql(
        LOCK_RESERVATIONS_OF_DOC_WITH_STATUS, (reserved_for,), as_dict=True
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
