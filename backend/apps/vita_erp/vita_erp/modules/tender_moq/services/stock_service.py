"""Giữ chỗ tồn FEFO trên lô ERPNext (Batch + Stock Ledger Entry), có khoá hàng."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.attribution import clean_reserved_for
from vita_erp.vita_core.db_retry import retry_on_lock_conflict
from vita_erp.vita_core.errors import ReservationConflictError
from vita_erp.vita_core.frappe_api import check
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.locking import (
    BATCH_MOVEMENTS_OF_ITEM,
    LOCK_BATCHES_OF_ITEM,
    LOCK_READ_RESERVED_OF_ITEM,
    LOCK_RESERVATIONS_OF_DOC_WITH_STATUS,
    READ_RESERVED_OF_ITEM,
    batch_movements_params,
)

from ..domain.shelf_life_fefo import allocate
from .logic import build_batches, build_requirement, check_allocation, lot_id, split_lot_id, to_dec

MODULE = "mod_tender_moq"
RESERVATION = "Vita Stock Reservation"
# Trường tuỳ chỉnh trên Batch cho CO/CQ/số đăng ký; thiếu trường = coi như chưa xác minh.
_CUSTOM = {
    "co_status": "custom_co_status",
    "cq_status": "custom_cq_status",
    "registration_number": "custom_registration_number",
}


def _custom_cols() -> str:
    meta = frappe.get_meta("Batch")
    return ", ".join(
        f"b.`{f}` as {alias}" if meta.has_field(f) else f"NULL as {alias}"
        for alias, f in _CUSTOM.items()
    )


def _batch_rows(item: str, *, lock: bool = True) -> list[dict[str, Any]]:
    # Khoá các lô của mặt hàng (thứ tự name, tránh deadlock) TRƯỚC khi đọc tồn/đã giữ để 2 yêu cầu
    # song song không bán trùng. Mô phỏng (không ghi) không cần khoá.
    # Tồn tính từ BATCH_MOVEMENTS_OF_ITEM: hỗ trợ cả SLE.batch_no lẫn Serial and Batch Bundle.
    if lock:
        frappe.db.sql(LOCK_BATCHES_OF_ITEM, (item,))
    return frappe.db.sql(
        f"""select mv.batch_no as batch, mv.warehouse as warehouse,
                   sum(mv.qty) as on_hand, b.expiry_date as expiry,
                   b.manufacturing_date as manufacturing, {_custom_cols()}
            from {BATCH_MOVEMENTS_OF_ITEM} join `tabBatch` b on b.name = mv.batch_no
            where b.expiry_date is not null
            group by mv.batch_no, mv.warehouse
            having sum(mv.qty) > 0""",
        batch_movements_params(item),
        as_dict=True,
    )


def _reserved_rows(item: str, *, lock: bool = True) -> list[Any]:
    """Các dòng đang giữ của mặt hàng. Đường ghi dùng đọc hiện tại (`FOR UPDATE`, xem
    vita_core.locking): ảnh chụp REPEATABLE READ có thể đã mở trước khoá Batch và không thấy giữ chỗ
    vừa commit."""
    sql = LOCK_READ_RESERVED_OF_ITEM if lock else READ_RESERVED_OF_ITEM
    return list(frappe.db.sql(sql, (item,), as_dict=True))


def _totals(rows: list[Any]) -> dict[str, Decimal]:
    """Tổng đã giữ theo lô+kho."""
    out: dict[str, Decimal] = {}
    for r in rows:
        key = lot_id(r.lot_id, r.warehouse)
        out[key] = out.get(key, Decimal(0)) + to_dec(r.qty)
    return out


def _reserved(item: str, *, lock: bool = True) -> dict[str, Decimal]:
    return _totals(_reserved_rows(item, lock=lock))


def _on_hand(item: str) -> dict[str, Decimal]:
    return {lot_id(r["batch"], r["warehouse"]): to_dec(r["on_hand"]) for r in _batch_rows(item)}


@retry_on_lock_conflict
def reserve_stock(
    item: str,
    qty: Any,
    delivery_date: Any,
    requirement: dict[str, Any] | None = None,
    *,
    write: bool = True,
) -> dict[str, Any]:
    q = to_dec(qty)
    check(MODULE, "create" if write else "read", rbac.Record(owner=frappe.session.user))
    req = build_requirement(delivery_date, requirement)
    explicit = (requirement or {}).get("reserved_for")
    # Nhãn giữ chỗ: không rỗng, hình dạng hợp lệ. Mặc định = người gọi (chỉ để quy trách nhiệm,
    # KHÔNG dùng để chống giữ đôi vì một người có thể giữ nhiều lần cho nhiều thầu khác nhau).
    who = clean_reserved_for(explicit if explicit not in (None, "") else frappe.session.user)
    rows = _batch_rows(item, lock=write)
    held = _reserved_rows(item, lock=write)
    if write and explicit not in (None, ""):
        mine = [r for r in held if getattr(r, "reserved_for", None) == who]
        if mine:  # giữ đôi: cùng nhãn + mặt hàng đã có dòng RESERVED
            already = sum((to_dec(r.qty) for r in mine), Decimal(0))
            if already != q:
                raise ReservationConflictError(f"{who} already holds {already} of {item}")
            return {
                "simulated": False,
                "reserved_qty": str(already),
                "shortage": "0",
                "material_request_qty": "0",
                "allocations": [
                    {"batch": r.lot_id, "warehouse": r.warehouse, "qty": str(to_dec(r.qty))}
                    for r in mine
                ],
                "rejected": {},
                "existing": True,
            }
    batches = build_batches(rows, _totals(held))
    assert_invariant(all(b.available >= 0 for b in batches), "reserve.available_non_negative")
    alloc = allocate(batches, req, q)
    taken = check_allocation(alloc, batches, q)
    expiry = {b.batch_id: b.expiry for b in batches}
    if write:
        for lid, part in alloc.allocations:
            batch, wh = split_lot_id(lid)
            frappe.get_doc(
                {
                    "doctype": RESERVATION,
                    "item": item,
                    "warehouse": wh,
                    "qty": float(part),
                    "lot_id": batch,
                    "expiry_date": expiry[lid],
                    "reserved_for": who,
                    "status": "RESERVED",
                }
            ).insert(ignore_permissions=True)  # quyền đã kiểm ở check()
        on_hand = _on_hand(item)  # bất biến SAU: không giữ vượt tồn lô
        assert_invariant(
            all(v <= on_hand.get(k, Decimal(0)) for k, v in _reserved(item).items()),
            "reserve.reserved_le_on_hand",
        )
    return {
        "simulated": not write,
        "reserved_qty": str(taken),
        "shortage": str(alloc.shortage),
        "material_request_qty": str(alloc.shortage),  # đủ 100% -> 0
        "allocations": [
            {"batch": split_lot_id(i)[0], "warehouse": split_lot_id(i)[1], "qty": str(p)}
            for i, p in alloc.allocations
        ],
        "rejected": {k: list(v) for k, v in alloc.rejected.items()},
    }


def release_for(reserved_for: str, reason: str) -> int:
    """Nhả giữ chỗ của một đơn (RESERVED -> RELEASED, khoá dòng theo `name`). Gọi lại = không làm gì."""
    rows: list[Any] = frappe.db.sql(
        LOCK_RESERVATIONS_OF_DOC_WITH_STATUS, (reserved_for,), as_dict=True
    )
    n = 0
    for r in rows:
        if (r.status or "RESERVED") != "RESERVED":
            continue
        frappe.db.set_value(
            RESERVATION,
            r.name,
            {
                "status": "RELEASED",
                "released_at": frappe.utils.now_datetime(),
                "release_reason": reason,
            },
        )
        n += 1
    return n
