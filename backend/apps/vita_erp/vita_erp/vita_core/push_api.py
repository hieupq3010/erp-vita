# pyright: basic
"""API Web Push: mỗi người dùng chỉ đăng ký/xoá thiết bị của chính mình (không phụ thuộc module)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api, push
from .errors import InvalidArgumentError, PermissionDeniedError
from .push_logic import (
    MAX_SUBSCRIPTIONS_PER_USER,
    clean_subscription,
    endpoint_hash,
    subscriptions_overflow,
)

DOCTYPE = push.SUBSCRIPTION


def _need_user() -> str:
    if frappe.session.user == "Guest":
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("Cần đăng nhập")
    return str(frappe.session.user)


def _count(user: str) -> int:
    return len(frappe.get_all(DOCTYPE, filters={"user": user}, pluck="name", limit_page_length=500))


def _evict_oldest(user: str, keep_hash: str) -> None:
    """Giữ tối đa MAX_SUBSCRIPTIONS_PER_USER thiết bị: gỡ máy cũ nhất, không gỡ máy vừa đăng ký."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={"user": user},
        fields=["name", "endpoint_hash"],
        order_by="creation asc",
        limit_page_length=500,
    )
    drop = [r["name"] for r in rows if r["endpoint_hash"] != keep_hash]
    for name in drop[: subscriptions_overflow(len(rows))]:
        frappe.delete_doc(DOCTYPE, name, ignore_permissions=True)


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
        "max_devices": MAX_SUBSCRIPTIONS_PER_USER,
    }


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def push_subscribe(endpoint: str, p256dh: str, auth: str, user_agent: str = "") -> dict[str, Any]:
    user = _need_user()
    sub = clean_subscription(endpoint, p256dh, auth, user_agent, push.allow_local_endpoint())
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
    _evict_oldest(user, h)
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


TEST_COOLDOWN_SEC = 10


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def push_test() -> dict[str, Any]:
    """Gửi thông báo thử tới mọi máy của chính mình để tự kiểm tra; giãn 10 giây mỗi lần."""
    user = _need_user()
    if not push.push_enabled():
        raise InvalidArgumentError("Hệ thống chưa cấu hình khoá thông báo đẩy.")
    devices = _count(user)
    if devices == 0:
        raise InvalidArgumentError("Chưa có máy nào bật thông báo đẩy.")
    key = f"vita_push_test:{user}"
    if frappe.cache().get_value(key):
        raise InvalidArgumentError("Vừa gửi thông báo thử, vui lòng đợi vài giây rồi thử lại.")
    frappe.cache().set_value(key, 1, expires_in_sec=TEST_COOLDOWN_SEC)
    queued = push.notify_push(
        user,
        "Thông báo thử từ Vita",
        "Nếu bạn thấy dòng này, thông báo đẩy đã hoạt động trên máy này.",
        "/vita/account",
    )
    return {"queued": queued, "devices": devices}
