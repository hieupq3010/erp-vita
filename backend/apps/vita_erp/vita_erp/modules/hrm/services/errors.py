"""Giữ đường dẫn cũ: bộ chuyển lỗi API dùng chung nằm ở `vita_core.frappe_api` (một nơi duy
nhất)."""

from __future__ import annotations

from vita_erp.vita_core.frappe_api import VitaApiError, map_errors

__all__ = ["VitaApiError", "map_errors"]
