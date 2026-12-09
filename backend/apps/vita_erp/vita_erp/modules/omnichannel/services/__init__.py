# ruff: noqa: E501
"""Dịch vụ Hộp thư đa kênh (ORM Frappe). Domain làm logic; ở đây nạp/ghi + audit. Secret chỉ từ ENV."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check, get_setting, write_audit

from ..domain import adapters as ad
from ..domain import security
from ..domain.inbox import STATUSES, normalize_phone

M = "mod_omnichannel"
CONV = "Vita Omni Conversation"
MSG = "Vita Omni Message"


def _secret(env: str) -> str:
    return os.environ.get(env) or str(frappe.conf.get(env.lower()) or "")


def enabled_channels() -> frozenset[str]:
    """Cờ sub_feature từng kênh: `omni_enabled_channels` (CSV); thiếu cấu hình = bật tất cả."""
    raw = get_setting("omni_enabled_channels")
    if not raw:
        return frozenset(ad.CHANNELS)
    return frozenset(x.strip() for x in str(raw).split(",") if x.strip() in ad.CHANNELS)


def build_adapter(channel: str) -> ad.ChannelAdapter:
    if channel == ad.ZALO:
        return ad.ZaloAdapter(app_id=_secret("ZALO_APP_ID"), oa_secret=_secret("ZALO_OA_SECRET"))
    if channel == ad.FACEBOOK:
        return ad.MetaAdapter(app_secret=_secret("META_APP_SECRET"))
    if channel == ad.WEBCHAT:
        return ad.WebchatAdapter()
    if channel == ad.TELEPHONY:
        return ad.TelephonyAdapter(webhook_token=_secret("TELEPHONY_WEBHOOK_TOKEN"))
    raise InvalidArgumentError(f"Kênh không hỗ trợ webhook: {channel}")


def _persist(m: ad.InboundMessage) -> bool:
    """Ghi tin vào DB; trả False nếu trùng `external_id` (idempotent)."""
    if frappe.db.exists(MSG, {"external_id": m.message_id, "channel": m.channel}):
        return False
    conv_id = f"{m.channel}:{m.account_id}:{m.external_user_id}"
    if frappe.db.exists(CONV, conv_id):
        conv = frappe.get_doc(CONV, conv_id)
        conv.unread = int(conv.unread or 0) + 1
        if conv.status in ("WAITING_CUSTOMER", "DONE"):
            conv.status = "OPEN"
    else:
        conv = frappe.get_doc(
            {
                "doctype": CONV,
                "name": conv_id,
                "channel": m.channel,
                "account_id": m.account_id,
                "external_user_id": m.external_user_id,
                "status": "OPEN",
                "unread": 1,
            }
        )
    phone = normalize_phone(m.phone)
    if phone:
        conv.phone = phone
    conv.save(ignore_permissions=True)
    frappe.get_doc(
        {
            "doctype": MSG,
            "conversation": conv_id,
            "direction": "IN",
            "channel": m.channel,
            "external_id": m.message_id,
            "text": m.text,
        }
    ).insert(ignore_permissions=True)
    return True


def handle_webhook(channel: str, headers: Mapping[str, str], raw_body: bytes) -> dict[str, Any]:
    msgs = ad.receive_webhook(build_adapter(channel), headers, raw_body, enabled_channels())
    new = sum(1 for m in msgs if _persist(m))
    return {"received": len(msgs), "created": new, "duplicates": len(msgs) - new}


def meta_challenge(mode: str | None, token: str | None, challenge: str) -> str | None:
    ad.ensure_enabled(ad.FACEBOOK, enabled_channels())
    return security.verify_meta_challenge(
        mode=mode, token=token, expected_token=_secret("META_VERIFY_TOKEN"), challenge=challenge
    )


def poll(channel: str, since: int) -> dict[str, Any]:
    """Job nền: kênh tắt/module tắt -> ném lỗi 403 (dừng)."""
    msgs = ad.poll_channel(build_adapter(channel), since, enabled_channels())
    return {"created": sum(1 for m in msgs if _persist(m))}


def list_conversations(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    check(M, "read")
    filters: dict[str, Any] = {}
    if status:
        if status not in STATUSES:
            raise InvalidArgumentError("status không hợp lệ")
        filters["status"] = status
    return frappe.get_all(
        CONV,
        filters=filters,
        limit_page_length=min(int(limit), 200),
        order_by="modified desc",
        fields=["name", "channel", "contact_name", "status", "assigned_to", "unread", "phone"],
    )


def assign(conv: str, user: str) -> dict[str, Any]:
    check(M, "write")
    frappe.db.set_value(CONV, conv, "assigned_to", user)
    write_audit(CONV, conv, "assign", {"user": user})
    return {"name": conv, "assigned_to": user}


def set_status(conv: str, status: str) -> dict[str, Any]:
    check(M, "write")
    if status not in STATUSES:
        raise InvalidArgumentError("status không hợp lệ")
    frappe.db.set_value(CONV, conv, "status", status)
    write_audit(CONV, conv, "set_status", {"status": status})
    return {"name": conv, "status": status}
