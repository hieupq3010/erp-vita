# pyright: basic
"""Hàng đợi Web Push. `pywebpush` và khoá VAPID là tuỳ chọn: thiếu thì ghi nhật ký và bỏ qua.

Khoá riêng chỉ đọc từ `frappe.conf` (`vita_push_vapid_private_key`) hoặc biến môi trường
`VAPID_PRIVATE_KEY`, không bao giờ vào DB, phản hồi API hay nhật ký. Nhật ký không ghi endpoint
(URL đẩy là "chìa khoá" gửi thông báo tới máy người dùng).

Quyết định theo mã HTTP, thử lại, che dữ liệu nhạy cảm nằm ở `push_logic` (hàm thuần, có test).
"""

from __future__ import annotations

import os
import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api
from .push_logic import (
    build_payload,
    classify_status,
    endpoint_allowed,
    push_ready,
    retry_delay,
    should_retry,
)

SUBSCRIPTION = "Vita Push Subscription"
PUB_KEY = "vita_push_vapid_public_key"
PRIV_KEY = "vita_push_vapid_private_key"
SUBJECT_KEY = "vita_push_vapid_subject"
# Cờ dev, chỉ đọc từ frappe.conf (không có trong Vita ERP Settings): cho endpoint loopback để thử
# với receiver cục bộ. Production không đặt cờ này nên endpoint phải là HTTPS của trình duyệt.
ALLOW_LOCAL_KEY = "vita_push_allow_local_endpoint"
FALLBACK_SUBJECT = "mailto:noreply@example.com"
SEND_TIMEOUT = 10
TTL = 3600  # giây dịch vụ đẩy giữ thông báo khi máy tắt; quá hạn thì bỏ, không dồn thông báo cũ

_sleep = time.sleep  # test thay bằng hàm không chờ


def _conf_or_env(key: str, env: str) -> str:
    return str(frappe.conf.get(key) or os.environ.get(env) or "").strip()


def vapid_public_key() -> str:
    return str(frappe_api.get_setting(PUB_KEY) or "").strip() or _conf_or_env(
        PUB_KEY, "VAPID_PUBLIC_KEY"
    )


def _private_key() -> str:
    return _conf_or_env(PRIV_KEY, "VAPID_PRIVATE_KEY")


def _subject() -> str:
    return (
        str(frappe_api.get_setting(SUBJECT_KEY) or "").strip()
        or _conf_or_env(SUBJECT_KEY, "VAPID_SUBJECT")
        or FALLBACK_SUBJECT
    )


def allow_local_endpoint() -> bool:
    return bool(frappe.conf.get(ALLOW_LOCAL_KEY))


def push_enabled() -> bool:
    return push_ready(vapid_public_key(), _private_key())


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


def _load_webpush() -> Any | None:
    try:
        import pywebpush  # type: ignore[import-not-found]  # tuỳ chọn: nạp trễ
    except ImportError:
        return None
    return pywebpush


def _post(lib: Any, row: dict[str, Any], payload: str) -> tuple[int | None, str | None]:
    """Gửi một thiết bị. Trả (mã HTTP | None khi lỗi mạng, Retry-After)."""
    import requests  # type: ignore[import-not-found]  # là phụ thuộc của pywebpush

    session = requests.Session()
    session.max_redirects = (
        0  # không theo chuyển hướng: endpoint đã kiểm không được dẫn sang nơi khác
    )
    try:
        resp = lib.webpush(
            subscription_info={
                "endpoint": row["endpoint"],
                "keys": {"p256dh": row["p256dh"], "auth": row["auth"]},
            },
            data=payload,
            vapid_private_key=_private_key(),
            vapid_claims={"sub": _subject()},  # dict mới mỗi lần: pywebpush ghi thêm aud/exp vào đó
            ttl=TTL,
            timeout=SEND_TIMEOUT,
            requests_session=session,
        )
    except lib.WebPushException as e:
        return getattr(e, "status_code", None), getattr(e, "retry_after", None)
    except requests.RequestException:
        return None, None
    finally:
        session.close()
    return int(getattr(resp, "status_code", 201)), None


def _deliver(lib: Any, row: dict[str, Any], payload: str, attempt: int) -> bool:
    """Gửi một thiết bị rồi áp quyết định theo mã HTTP. True khi dịch vụ đẩy nhận."""
    if not endpoint_allowed(str(row["endpoint"]), allow_local_endpoint()):
        frappe.delete_doc(
            SUBSCRIPTION, row["name"], ignore_permissions=True
        )  # không bao giờ gửi được
        return False
    status, retry_after = _post(lib, row, payload)
    outcome = classify_status(status)
    if outcome == "sent":
        return True
    if outcome == "remove":  # 404/410: máy đã huỷ đăng ký hoặc hết hạn
        frappe.delete_doc(SUBSCRIPTION, row["name"], ignore_permissions=True)
    elif outcome == "retry" and should_retry(attempt):
        frappe.enqueue(
            "vita_erp.vita_core.push.send_push_retry",
            queue="short",
            subscription=row["name"],
            payload=payload,
            attempt=attempt + 1,
            delay=retry_delay(attempt, retry_after),
        )
    else:
        frappe.log_error(title=f"Vita push: gửi lỗi (HTTP {status}, lần {attempt})")
    return False


_FIELDS = ["name", "endpoint", "p256dh", "auth"]


def send_push_job(user: str, payload: str) -> int:
    """Gửi tới mọi máy của `user`; trả số máy gửi được. Máy hết hạn (404/410) bị xoá."""
    if not push_enabled():
        return 0
    lib = _load_webpush()
    if lib is None:
        frappe.log_error(title="Vita push: thiếu thư viện pywebpush, bỏ qua")
        return 0
    rows = frappe.get_all(SUBSCRIPTION, filters={"user": user}, fields=_FIELDS)
    sent = 0
    for r in rows:
        try:
            sent += int(_deliver(lib, r, payload, 1))
        except Exception:
            frappe.log_error(title="Vita push: gửi lỗi")
    return sent


def send_push_retry(subscription: str, payload: str, attempt: int, delay: int = 0) -> bool:
    """Thử lại một thiết bị sau `delay` giây (trần ở `retry_delay`). Đã bị xoá thì thôi."""
    lib = _load_webpush()
    if lib is None or not push_enabled():
        return False
    row = frappe.db.get_value(SUBSCRIPTION, subscription, _FIELDS, as_dict=True)
    if not row:
        return False
    if delay > 0:
        _sleep(delay)
    try:
        return _deliver(lib, dict(row), payload, attempt)
    except Exception:
        frappe.log_error(title="Vita push: thử lại lỗi")
        return False
