"""Cấu hình nghiệp vụ: thứ tự ưu tiên và giá trị mặc định an toàn (thuần, không import frappe).

Thứ tự đọc: Vita ERP Settings (Single DocType) -> frappe.conf (site_config) -> mặc định ở đây.
Thiếu cả hai nguồn đầu thì dùng mặc định, tuyệt đối không crash.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, cast

# Mặc định chốt ngày 2026-12-09. Giá trị là JSON-serializable.
DEFAULTS: dict[str, Any] = {
    "vita_default_approval_levels": ["Direct Manager", "Director"],
    "vita_leave_chain": ["Direct Manager", "HR Manager"],
    "vita_commission_rates": {},
    "vita_purchase_approval_threshold": "5000000",
    "vita_default_warehouse": "",
    "vita_approval_sla_hours": 48,
    "vita_allow_ceo_post_approval": False,
    "vita_crm_deal_grace_days": 30,
    "vita_crm_lead_sla_hours": 4,  # lead mở chưa phản hồi: nhắc ở N giờ, chuyển người trực khác ở 2N giờ
    "vita_crm_ownership_days": 90,  # thời hạn quyền sở hữu khách mỗi lần nhận/giao
    # Bán lẻ/CTV (gap L): thuế TNCN khấu trừ cho CTV, mức chi tối thiểu, tự hủy đơn trả trước, voucher sinh nhật.
    "vita_retail_pit_threshold": "5000000",
    "vita_retail_pit_rate": "10",
    "vita_retail_min_payout": "200000",
    "vita_retail_auto_cancel_hours": 24,
    "vita_retail_hold_min_orders": 5,
    "vita_retail_hold_max_return_pct": "10",
    "vita_retail_birthday_percent": "10",
    "vita_retail_birthday_max_discount": "200000",
    "vita_retail_birthday_lead_days": 7,
    # Tích hợp ngoài (Zalo/Meta/PayOS/Vietinvoice): SANDBOX (an toàn) | PRODUCTION. Khoá secret chỉ ở env/frappe.conf.
    "vita_integration_mode": "SANDBOX",
    # Phòng họp {tên: sức chứa}; quá sức chứa chỉ cảnh báo. Sửa ở Vita ERP Settings hoặc site_config.
    "vita_meeting_rooms": {"Phòng họp 1": 8, "Phòng họp 2": 12, "Phòng họp lớn": 30},
    # Web Push: rỗng = tắt. Khoá riêng chỉ đặt trong frappe.conf (site_config), không vào DB.
    "vita_push_vapid_public_key": "",
    "vita_push_vapid_private_key": "",
    "vita_push_vapid_subject": "",
}

_EMPTY: tuple[Any, ...] = (None, "", [], {})


def _is_empty(value: Any) -> bool:
    return value in _EMPTY if not isinstance(value, bool) else False


def _parse(value: Any) -> Any:
    """Single DocType lưu JSON dạng chuỗi cho list/dict; chuỗi không phải JSON giữ nguyên."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in ("[", "{"):
            try:
                return json.loads(text)
            except ValueError:
                return None
    return value


def resolve(key: str, settings_value: Any, conf_value: Any) -> Any:
    """Chọn giá trị đầu tiên không rỗng theo thứ tự ưu tiên; rơi về DEFAULTS."""
    for candidate in (settings_value, conf_value):
        parsed = _parse(candidate)
        if not _is_empty(parsed):
            return parsed
    default = DEFAULTS.get(key)
    return json.loads(json.dumps(default))  # bản sao, tránh sửa nhầm hằng


def purchase_threshold(value: Any) -> Decimal:
    """Ngưỡng duyệt mua hàng; giá trị hỏng hoặc âm rơi về mặc định (không bao giờ 0 ngầm)."""
    default = Decimal(str(DEFAULTS["vita_purchase_approval_threshold"]))
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default
    return d if d.is_finite() and d >= 0 else default


def as_levels(value: Any, key: str) -> list[str]:
    """Danh sách cấp duyệt: chỉ nhận list chuỗi không rỗng; sai kiểu thì dùng mặc định."""
    if isinstance(value, list):
        items = cast("list[Any]", value)
        if items and all(isinstance(x, str) and x for x in items):
            return [str(x) for x in items]
    fallback = DEFAULTS[key]
    return [str(x) for x in cast("list[Any]", fallback)] if isinstance(fallback, list) else []
