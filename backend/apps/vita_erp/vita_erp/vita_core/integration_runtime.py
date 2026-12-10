# pyright: basic
"""Nạp cấu hình tích hợp từ môi trường Frappe (chế độ + khoá). Lớp mỏng quanh `integration_policy`.

Thứ tự đọc chế độ: Vita ERP Settings -> frappe.conf -> mặc định SANDBOX.
Khoá (secret và không secret): biến môi trường -> frappe.conf (chữ thường). Secret KHÔNG nằm trong
Vita ERP Settings và không bao giờ được trả qua API.
"""

from __future__ import annotations

import os

import frappe  # type: ignore[import-not-found]

from . import integration_policy as pol
from .frappe_api import get_setting


def lookup(name: str) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    conf = frappe.conf.get(name.lower())
    return None if conf is None else str(conf)


def mode_for(spec: pol.ProviderSpec) -> str:
    override = get_setting(f"vita_{spec.id}_mode") if spec.mode_key else None
    return pol.provider_mode(spec, get_setting(pol.MODE_KEY), override)


def mode_source() -> str:
    """Nguồn của chế độ chung (để UI nói rõ): settings | conf | default."""
    try:
        rows = frappe.db.sql(
            "select value from `tabSingles` where doctype = %s and field = %s",
            ("Vita ERP Settings", pol.MODE_KEY),
        )
    except Exception:  # DocType chưa migrate
        rows = []
    if rows and rows[0][0]:
        return "settings"
    return "conf" if frappe.conf.get(pol.MODE_KEY) else "default"


def load_config(provider: str) -> pol.ResolvedConfig:
    spec = pol.get_provider_spec(provider)
    return pol.resolve_config(spec, mode_for(spec), lookup)
