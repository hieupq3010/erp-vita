"""Reverse geocoding TUỲ CHỌN, chỉ chạy khi `enable_external_geocoding` bật, luôn bất đồng bộ.

Luồng chấm công mặc định không bao giờ import file này. Máy chủ geocoder tự host
(`geocoder_base_url`); kết quả cache theo lưới ~11 m (`grid_key`).
"""

from __future__ import annotations

import frappe  # type: ignore[import-not-found]

from ..domain.geofence import grid_key
from .logic import reverse_geocode_url

CACHE_TTL_S = 7 * 24 * 3600


def enqueue_reverse_geocode(checkin: str, lat: float, lng: float) -> bool:
    settings = frappe.get_cached_doc("Vita HRM Settings")
    if not settings.enable_external_geocoding or not (settings.geocoder_base_url or "").strip():
        return False
    frappe.enqueue(
        "vita_erp.modules.hrm.services.geocode.reverse_geocode_job",
        queue="short",
        enqueue_after_commit=True,
        checkin=checkin,
        lat=lat,
        lng=lng,
    )
    return True


def reverse_geocode_job(checkin: str, lat: float, lng: float) -> None:
    settings = frappe.get_cached_doc("Vita HRM Settings")
    base = (settings.geocoder_base_url or "").strip()
    if not settings.enable_external_geocoding or not base:
        return
    gx, gy = grid_key(lat, lng)
    key = f"vita_geocode:{gx}:{gy}"
    address = frappe.cache().get_value(key)
    if address is None:
        # import muộn: chỉ nhánh tuỳ chọn mới chạm HTTP
        from frappe.integrations.utils import make_get_request

        data = make_get_request(reverse_geocode_url(base, lat, lng))
        address = (data or {}).get("display_name") or ""
        frappe.cache().set_value(key, address, expires_in_sec=CACHE_TTL_S)
    if address:
        frappe.get_doc("Vita Checkin", checkin).add_comment("Info", address)
