"""Tồn dự báo ròng chống đặt trùng MTO / Min-Max / Pooling."""

from __future__ import annotations

from decimal import Decimal

MTS = "MTS_MIN_MAX"
MTO = "MTO_TENDER"


def forecast_qty(
    eligible_std: Decimal,
    incoming_po: Decimal,
    open_mr_not_in_po: Decimal,
    active_pool_proactive: Decimal,
    unreserved_so: Decimal,
) -> Decimal:
    return eligible_std + incoming_po + open_mr_not_in_po + active_pool_proactive - unreserved_so


def reorder_qty(
    strategy: str, forecast: Decimal, reorder_level: Decimal, max_qty: Decimal
) -> Decimal:
    """Số lượng cần đặt thêm (0 = không sinh Material Request).

    Idempotent: MR Min/Max đang mở đã nằm trong `open_mr_not_in_po`,
    nên lần chạy sau forecast >= max.
    """
    if strategy != MTS:
        return Decimal(0)
    if forecast >= reorder_level:
        return Decimal(0)
    return max(Decimal(0), max_qty - forecast)
