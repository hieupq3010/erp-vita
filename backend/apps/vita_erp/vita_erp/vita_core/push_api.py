# pyright: basic
"""API Web Push: mỗi người dùng chỉ đăng ký/xoá thiết bị của chính mình (không phụ thuộc module)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api, push
from .errors import PermissionDeniedError
from .push_logic import clean_subscription, endpoint_hash

DOCTYPE = push.SUBSCRIPTION


def _need_user() -> str:
    if frappe.session.user == "Guest":
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("Cần đăng nhập")
    return str(frappe.session.user)


def _count(user: str) -> int:
    return len(frappe.get_all(DOCTYPE, filters={"user": user}, pluck="name", limit_page_length=500))


@frappe.whitelist()
@frappe_api.map_errors
def push_config() -> dict[str, Any]:
    """Khoá công khai VAPID; `enabled` false khi chưa cấu hình đủ cặp khoá (không lộ khoá riêng)."""
    user = _need_user()
    enabled = push.push_enabled()
    return {
        "enabled": enabled,
        "public_key": push.vapid_public_key() if enabled else "",
        "subscribed": _count(user),
    }


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def push_subscribe(endpoint: str, p256dh: str, auth: str, user_agent: str = "") -> dict[str, Any]:
    user = _need_user()
    sub = clean_subscription(endpoint, p256dh, auth, user_agent)
    h = endpoint_hash(sub.endpoint)
    existing = frappe.get_all(
        DOCTYPE, filters={"endpoint_hash": h}, fields=["name"], limit_page_length=1
    )
    values = {
        "user": user,
        "endpoint": sub.endpoint,
        "p256dh": sub.p256dh,
        "auth": sub.auth,
        "user_agent": sub.user_agent,
        "endpoint_hash": h,
    }
    if existing:  # cùng thiết bị: gán cho người đang đăng nhập (đổi tài khoản trên một máy)
        doc = frappe.get_doc(DOCTYPE, existing[0]["name"])
        doc.update(values)
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": DOCTYPE, **values}).insert(ignore_permissions=True)
    return {"subscribed": True, "count": _count(user)}


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def push_unsubscribe(endpoint: str = "") -> dict[str, Any]:
    """Xoá thiết bị của chính mình theo endpoint; bỏ trống = xoá mọi thiết bị của mình."""
    user = _need_user()
    flt: dict[str, Any] = {"user": user}
    if endpoint:
        flt["endpoint_hash"] = endpoint_hash(str(endpoint).strip())
    names = frappe.get_all(DOCTYPE, filters=flt, pluck="name", limit_page_length=100)
    for n in names:
        frappe.delete_doc(DOCTYPE, n, ignore_permissions=True)
    return {"removed": len(names)}
