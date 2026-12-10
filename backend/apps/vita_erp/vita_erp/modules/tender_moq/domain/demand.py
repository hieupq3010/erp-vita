"""Hàng đợi nhu cầu mua hợp nhất (Đơn gọi thiếu + Nối kho Min/Max): vòng đời và quyền thao tác.

Hàm thuần, Decimal; không import frappe.
"""

from __future__ import annotations

from decimal import Decimal

from .forecast_minmax import MTS, reorder_qty

SOURCE_CALL_OFF = "CALL_OFF_SHORTAGE"
SOURCE_MIN_MAX = "MIN_MAX_TRIGGER"
SOURCES = (SOURCE_CALL_OFF, SOURCE_MIN_MAX)

OPEN = "OPEN"
VERIFIED = "VERIFIED"
IN_POOL = "IN_POOL"
PO_CREATED = "PO_CREATED"
AIR_APPROVAL = "AIR_APPROVAL"
RECEIVED = "RECEIVED"
CANCELLED = "CANCELLED"

# Đã có Material Request nhưng chưa thành PO: tính vào tồn dự báo ròng để không đặt trùng.
OPEN_STATES = (OPEN, VERIFIED, IN_POOL, AIR_APPROVAL)
# PO đã phát hành nhưng hàng chưa về: tính là hàng đang về.
INCOMING_STATES = (PO_CREATED,)

ACT_VERIFY = "VERIFY_STOCK"  # Thủ kho
ACT_PO = "CREATE_PO"  # Người mua
ACT_POOL = "ADD_TO_POOL"  # Người mua
ACT_AIR = "SUBMIT_AIR"  # Người mua
ACT_APPROVE_AIR = "APPROVE_AIR"  # Người duyệt

WAREHOUSE_ACTIONS = frozenset({ACT_VERIFY})
BUYER_ACTIONS = frozenset({ACT_PO, ACT_POOL, ACT_AIR})


def next_actions(status: str, light: str, mode: str, qty: Decimal, moq: Decimal) -> tuple[str, ...]:
    """Thao tác hợp lệ tiếp theo của một dòng nhu cầu (chưa lọc theo quyền người dùng).

    - OPEN: Thủ kho phải xác nhận tồn thực tế trước.
    - VERIFIED: Người mua. Đèn Đỏ + gợi ý Air phải trình duyệt Air (không PO thẳng); dưới MOQ phải vào rổ gom.
    - AIR_APPROVAL: chờ người duyệt.
    """
    if status == OPEN:
        return (ACT_VERIFY,)
    if status == AIR_APPROVAL:
        return (ACT_APPROVE_AIR,)
    if status != VERIFIED:
        return ()
    if light == "RED" and mode == "AIR":
        return (ACT_AIR,)
    if moq > 0 and qty < moq:
        return (ACT_POOL,)
    return (ACT_PO, ACT_POOL)


def verified_need(
    source: str,
    current_qty: Decimal,
    actual_on_hand: Decimal,
    other_forecast: Decimal,
    reorder_level: Decimal,
    max_qty: Decimal,
) -> Decimal:
    """Số cần mua sau khi Thủ kho xác nhận tồn thực tế.

    - Đơn gọi thiếu: phần thiếu do lô/CO/CQ nên không đổi.
    - Min/Max: tính lại với tồn thực tế (`other_forecast` = hàng đang về + MR khác + rổ chủ động - đơn chưa giữ);
      đủ trên mức Min thì 0 (huỷ nhu cầu ma).
    """
    if actual_on_hand < 0:
        raise ValueError("actual on-hand must be >= 0")
    if source != SOURCE_MIN_MAX:
        return current_qty
    return reorder_qty(MTS, actual_on_hand + other_forecast, reorder_level, max_qty)
