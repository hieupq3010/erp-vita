"""Adapter StockReservationPort: module khác giữ/trả chỗ tồn qua vita_core.contracts."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from vita_erp.vita_core.contracts import StockRequest
from vita_erp.vita_core.errors import InsufficientStockError

from . import reservation_service


class FrappeStockReservation:
    def reserve(self, reserved_for: str, lines: Sequence[StockRequest]) -> None:
        # Mô phỏng hết trước (không ghi DB): thiếu một dòng thì không giữ dòng nào.
        for ln in lines:
            if reservation_service.existing_reserved(reserved_for, ln.item, ln.warehouse) > 0:
                # đã giữ cho chứng từ này: reserve() sẽ trả phần đã giữ (không đòi tồn thêm)
                continue
            short = reservation_service.simulate(ln.item, ln.warehouse, ln.qty).shortage
            if short > 0:
                raise InsufficientStockError(f"không đủ tồn khả dụng cho {ln.item} (thiếu {short})")
        for ln in lines:
            res = reservation_service.reserve(ln.item, ln.warehouse, ln.qty, reserved_for)
            if res.shortage > Decimal(0):  # đua giao dịch: ném để Frappe rollback toàn bộ
                raise InsufficientStockError(f"không đủ tồn khả dụng cho {ln.item}")

    def release(self, reserved_for: str, reason: str) -> int:
        return reservation_service.release_reservation(reserved_for, reason)


def stock_reservation_port() -> FrappeStockReservation:
    return FrappeStockReservation()
