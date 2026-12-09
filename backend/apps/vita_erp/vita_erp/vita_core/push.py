# pyright: basic
"""Hàng đợi Web Push. `pywebpush` và khoá VAPID là tuỳ chọn: thiếu thì ghi nhật ký và bỏ qua.

Khoá riêng chỉ đọc từ `frappe.conf` (`vita_push_vapid_private_key`), không bao giờ vào DB, phản hồi
API hay nhật ký.
"""

from __future__ import annotations

import frappe  # type: ignore[import-not-found]

from . import frappe_api
from .push_logic import build_payload, push_ready

SUBSCRIPTION = "Vita Push Subscription"
PUB_KEY = "vita_push_vapid_public_key"
PRIV_KEY = "vita_push_vapid_private_key"
SUBJECT_KEY = "vita_push_vapid_subject"
FALLBACK_SUBJECT = "mailto:noreply@example.com"


def vapid_public_key() -> str:
    return str(frappe_api.get_setting(PUB_KEY) or "").strip()


def push_enabled() -> bool:
    return push_ready(frappe_api.get_setting(PUB_KEY), frappe_api.get_setting(PRIV_KEY))


def notify_push(user: str, title: str, body: str = "", url: str = "") -> bool:
    """Xếp hàng gửi đẩy cho `user`. Không ném lỗi; False khi chưa cấu hình hoặc chưa có máy."""
    try:
        if not user or user == "Guest" or not push_enabled():
            return False
        if not frappe.db.exists(SUBSCRIPTION, {"user": user}):
            return False
        frappe.enqueue(
            "vita_erp.vita_core.push.send_push_job",
            queue="short",
            enqueue_after_commit=True,
            user=user,
            payload=build_payload(title, body, url),
        )
        return True
    except Exception:
        frappe.log_error(title="Vita push: không xếp hàng được")
        return False


def send_push_job(user: str, payload: str) -> int:
    """Gửi tới mọi máy của `user`; trả số máy gửi được. Máy hết hạn (404/410) bị xoá."""
    if not push_enabled():
        return 0
    try:
        from pywebpush import WebPushException, webpush  # type: ignore[import-not-found]  # tuỳ chọn
    except ImportError:
        frappe.log_error(title="Vita push: thiếu thư viện pywebpush, bỏ qua")
        return 0
    private = str(frappe_api.get_setting(PRIV_KEY) or "").strip()
    subject = str(frappe_api.get_setting(SUBJECT_KEY) or "").strip() or FALLBACK_SUBJECT
    sent = 0
    rows = frappe.get_all(
        SUBSCRIPTION, filters={"user": user}, fields=["name", "endpoint", "p256dh", "auth"]
    )
    for r in rows:
        try:
            webpush(
                subscription_info={
                    "endpoint": r["endpoint"],
                    "keys": {"p256dh": r["p256dh"], "auth": r["auth"]},
                },
                data=payload,
                vapid_private_key=private,
                vapid_claims={"sub": subject},
                timeout=10,
            )
            sent += 1
        except WebPushException as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status in (404, 410):
                frappe.delete_doc(SUBSCRIPTION, r["name"], ignore_permissions=True)
            else:
                frappe.log_error(title=f"Vita push: gửi lỗi (HTTP {status})")
        except Exception:
            frappe.log_error(title="Vita push: gửi lỗi")
    return sent
