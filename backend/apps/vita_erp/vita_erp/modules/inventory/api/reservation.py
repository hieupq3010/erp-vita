"""API mỏng: giữ chỗ tồn. Quyền kiểm ở server trước, FE chỉ phản chiếu.

Quy tắc trả chỗ qua API (`release`): `reserved_for` chỉ là nhãn tự do (tên chứng từ của module khác,
module tồn kho không import chéo nên không tra được chứng từ gốc). Vì vậy quyền dựa trên CHÍNH các
dòng giữ chỗ đang RESERVED mang nhãn đó: người gọi cần `write` đúng phạm vi của từng dòng, và với
dòng do NGƯỜI KHÁC giữ phải có thêm `lock_unlock` (cũng đúng phạm vi dòng). Không có dòng nào -> trả
0, không lộ chứng từ có tồn tại hay không. Trả chỗ khi chứng từ gốc bị huỷ đi đường sự kiện
(`reservation_hooks`), không qua API này.
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.inventory.services import reservation_service as svc
from vita_erp.vita_core import rbac
from vita_erp.vita_core.attribution import clean_reserved_for, parse_qty
from vita_erp.vita_core.audit import clean_reason
from vita_erp.vita_core.errors import ReservationConflictError
from vita_erp.vita_core.frappe_api import (
    check,
    get_setting,
    is_system_manager,
    map_errors,
    module_guard,
    record_of,
)

MOD = "mod_inventory"
DEFAULT_OPEN_LABEL_CAP = 100


def _out(res: Any) -> dict[str, Any]:
    return {
        "allocations": [{"lot_id": i, "qty": str(q)} for i, q in res.allocations],
        "shortage": str(res.shortage),
        "full": res.shortage == 0,
    }


@frappe.whitelist()
@module_guard(MOD)
@map_errors
def simulate_reserve(item: str, warehouse: str, qty: str) -> dict[str, Any]:
    check(MOD, "read")
    return _out(svc.simulate(item, warehouse, parse_qty(qty)))


def warehouse_record(warehouse: str) -> rbac.Record:
    """Phạm vi của giữ chỗ SẼ tạo: chủ = người gọi, chi nhánh = `Warehouse.branch` (kho không có -> 404).
    Kho thuộc chi nhánh khác scope người gọi (BRANCH_WAREHOUSE/DEPARTMENT) thì bị từ chối."""
    wh = record_of("Warehouse", warehouse, scope_fields=("branch",))
    return rbac.Record(owner=frappe.session.user, department=None, branch=wh.branch)


def _open_cap() -> int:
    try:
        v = int(str(get_setting("inventory_max_open_reservations_per_user") or "").strip())
    except ValueError:
        return DEFAULT_OPEN_LABEL_CAP
    return v if v > 0 else DEFAULT_OPEN_LABEL_CAP


def assert_open_label_cap(label: str) -> None:
    """Chặn chiếm chỗ hàng loạt: mỗi người gọi giữ tối đa N nhãn `reserved_for` đang RESERVED (mặc định 100,
    `inventory_max_open_reservations_per_user`). Nhãn đã có (gọi lại) không tính thêm; System Manager miễn."""
    if is_system_manager():
        return
    mine = {
        str(x)
        for x in frappe.get_all(
            svc.DOCTYPE,
            filters={"owner": frappe.session.user, "status": "RESERVED"},
            pluck="reserved_for",
        )
    }
    if label not in mine and len(mine) >= _open_cap():
        raise ReservationConflictError(
            f"Đã giữ chỗ {len(mine)} chứng từ chưa xác nhận; trả bớt hoặc xác nhận trước khi giữ thêm"
        )


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def reserve(item: str, warehouse: str, qty: str, reserved_for: str) -> dict[str, Any]:
    check(MOD, "write", warehouse_record(warehouse))
    assert_open_label_cap(clean_reserved_for(reserved_for))
    # Idempotent theo (reserved_for, item, warehouse): gọi lại không giữ đôi (xem svc.reserve)
    return _out(svc.reserve(item, warehouse, parse_qty(qty), clean_reserved_for(reserved_for)))


@frappe.whitelist(methods=["POST"])
@module_guard(MOD)
@map_errors
def release(reserved_for: str, reason: str = "MANUAL") -> dict[str, int]:
    check(MOD, "write")
    label = clean_reserved_for(reserved_for)
    why = clean_reason(reason, required=False)[:140] or "MANUAL"  # cột Data 140
    rows = frappe.get_all(
        svc.DOCTYPE,
        filters={"reserved_for": label, "status": "RESERVED"},
        fields=["name", "owner", "department", "branch"],
    )
    for r in rows:
        rec = rbac.Record(owner=r.owner or "", department=r.department, branch=r.branch)
        check(MOD, "write", rec)
        if r.owner != frappe.session.user:
            check(MOD, "lock_unlock", rec)  # trả chỗ của người khác là thao tác khoá/mở khoá
    return {"released": svc.release_reservation(label, why)}
