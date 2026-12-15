"""Dịch vụ Hộp thư đa kênh (ORM Frappe). Domain làm logic; ở đây nạp/ghi + audit. Secret chỉ từ ENV."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import (
    apply_data_scope,
    can_user,
    check,
    get_setting,
    record_of,
    write_audit,
)
from vita_erp.vita_core.integration_runtime import load_config

from ..domain import adapters as ad
from ..domain import guard, security
from ..domain.errors import WebchatForbiddenError
from ..domain.inbox import STATUSES, normalize_phone
from ..integrations.meta_graph import MetaChannelAdapter, MetaGraphClient
from ..integrations.zalo_oa import ZaloOAChannelAdapter, ZaloOAClient
from . import guest_guard
from .zalo_token_store import FrappeTokenStore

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
        cfg = load_config("zalo")  # webhook chỉ cần app_id + oa_secret; gửi/poll cần đủ cấu hình
        if cfg.configured:
            return ZaloOAChannelAdapter(cfg, ZaloOAClient(cfg, FrappeTokenStore()))
        return ad.ZaloAdapter(app_id=cfg.get("ZALO_APP_ID"), oa_secret=cfg.get("ZALO_OA_SECRET"))
    if channel == ad.FACEBOOK:
        mcfg = load_config("meta")
        if mcfg.configured:
            return MetaChannelAdapter(mcfg, MetaGraphClient(mcfg))
        return ad.MetaAdapter(app_secret=mcfg.get("META_APP_SECRET"))
    if channel == ad.WEBCHAT:
        return ad.WebchatAdapter()
    if channel == ad.TELEPHONY:
        return ad.TelephonyAdapter(webhook_token=_secret("TELEPHONY_WEBHOOK_TOKEN"))
    raise InvalidArgumentError(f"Kênh không hỗ trợ webhook: {channel}")


def _persist(m: ad.InboundMessage, on_new_conversation: Callable[[], None] | None = None) -> bool:
    """Ghi tin vào DB; trả False nếu trùng `external_id` (idempotent). `on_new_conversation` chạy trước khi
    tạo hội thoại mới (webchat guest dùng để áp hạn mức hội thoại mới theo IP)."""
    if frappe.db.exists(MSG, {"external_id": m.message_id, "channel": m.channel}):
        return False
    conv_id = f"{m.channel}:{m.account_id}:{m.external_user_id}"
    is_new = not frappe.db.exists(CONV, conv_id)
    if is_new and on_new_conversation is not None:
        on_new_conversation()
    if not is_new:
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
    # v16: doc có `name` đặt sẵn mà gọi save() sẽ coi là bản ghi đã có -> DoesNotExistError.
    if is_new:
        conv.insert(ignore_permissions=True)
    else:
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


def _header(headers: Mapping[str, str], name: str) -> str | None:
    low = name.lower()
    return next((str(v) for k, v in headers.items() if str(k).lower() == low), None)


def _client_ip() -> str:
    return str(getattr(frappe.local, "request_ip", "") or "anon")


def guard_guest_webchat(headers: Mapping[str, str], raw_body: bytes) -> None:
    """Webchat là cổng guest không có chữ ký: kiểm origin/widget token rồi giới hạn tần suất (IP, phiên)."""
    allowed = guard.parse_origins(str(get_setting("omni_webchat_allowed_origins") or ""))
    if not guard.webchat_authorized(
        origin=_header(headers, "Origin"),
        widget_token=_header(headers, "X-Vita-Widget-Token"),
        allowed_origins=allowed,
        expected_widget_token=_secret("WEBCHAT_WIDGET_TOKEN"),
    ):
        raise WebchatForbiddenError("Webchat không được phép từ nguồn này")
    guest_guard.enforce_webchat_rate(_client_ip(), guard.guest_session_id(raw_body))


def _webchat_new_conv_quota() -> None:
    limit = guard.parse_daily_quota(get_setting("omni_webchat_new_conv_per_ip_day"))
    guest_guard.enforce_new_conversation_quota(_client_ip(), limit)


def handle_webhook(channel: str, headers: Mapping[str, str], raw_body: bytes) -> dict[str, Any]:
    ad.ensure_enabled(channel, enabled_channels())
    guard.require_payload_size(len(raw_body))  # <= 64 KB, mọi kênh; trước khi parse/verify
    if channel == ad.WEBCHAT:
        guard_guest_webchat(headers, raw_body)
    msgs = ad.receive_webhook(build_adapter(channel), headers, raw_body, enabled_channels())
    quota = _webchat_new_conv_quota if channel == ad.WEBCHAT else None
    new = sum(1 for m in msgs if _persist(m, quota))
    return {"received": len(msgs), "created": new, "duplicates": len(msgs) - new}


def meta_challenge(mode: str | None, token: str | None, challenge: str) -> str | None:
    ad.ensure_enabled(ad.FACEBOOK, enabled_channels())
    return security.verify_meta_challenge(
        mode=mode,
        token=token,
        expected_token=load_config("meta").get("META_VERIFY_TOKEN"),
        challenge=challenge,
    )


def poll(channel: str, since: int) -> dict[str, Any]:
    """Job nền: kênh tắt/module tắt -> ném lỗi 403 (dừng)."""
    msgs = ad.poll_channel(build_adapter(channel), since, enabled_channels())
    return {"created": sum(1 for m in msgs if _persist(m))}


def conv_record(conv: str) -> rbac.Record:
    """Record phạm vi của hội thoại đọc từ DB. Hội thoại do webhook tạo (owner hệ thống) nên người được gán
    (`assigned_to`) coi như chủ để scope OWN_ONLY khớp; phòng ban/chi nhánh lấy từ bản ghi. Không có -> 404."""
    rec = record_of(CONV, conv)
    assignee = frappe.db.get_value(CONV, conv, "assigned_to")
    return replace(rec, owner=str(assignee)) if assignee else rec


def scope_rows(action: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lọc danh sách hội thoại theo Data Scope (chủ = người được gán nếu có). Dòng cần `owner`+`assigned_to`."""
    shaped = [{**r, "owner": r.get("assigned_to") or r.get("owner")} for r in rows]
    return apply_data_scope(M, action, shaped)


def list_conversations(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    check(M, "read")
    filters: dict[str, Any] = {}
    if status:
        if status not in STATUSES:
            raise InvalidArgumentError("status không hợp lệ")
        filters["status"] = status
    cap = max(1, min(int(limit), 200))
    rows = frappe.get_all(
        CONV,
        filters=filters,
        limit_page_length=1000,
        order_by="modified desc",
        fields=[
            "name", "channel", "contact_name", "status", "assigned_to", "unread", "phone",
            "owner", "department", "branch",
        ],
    )  # fmt: skip
    return [
        {k: v for k, v in r.items() if k not in ("owner", "department", "branch")}
        for r in scope_rows("read", [dict(r) for r in rows])[:cap]
    ]


def assign(conv: str, user: str) -> dict[str, Any]:
    rec = conv_record(conv)
    check(M, "write", rec)
    user = str(user or "").strip()
    enabled = frappe.db.get_value("User", user, "enabled") if user else None
    if not enabled:
        raise InvalidArgumentError("Người nhận không tồn tại hoặc đã bị khoá")
    if not can_user(
        user, M, "write", rbac.Record(owner=user, department=rec.department, branch=rec.branch)
    ):
        raise InvalidArgumentError("Người nhận không có quyền xử lý hộp thư này")
    frappe.db.set_value(CONV, conv, "assigned_to", user)
    write_audit(CONV, conv, "assign", {"user": user})
    return {"name": conv, "assigned_to": user}


def set_status(conv: str, status: str) -> dict[str, Any]:
    check(M, "write", conv_record(conv))
    if status not in STATUSES:
        raise InvalidArgumentError("status không hợp lệ")
    frappe.db.set_value(CONV, conv, "status", status)
    write_audit(CONV, conv, "set_status", {"status": status})
    return {"name": conv, "status": status}


def send_message(conv: str, text: str) -> dict[str, Any]:
    """Gửi tin trả lời qua kênh của hội thoại (Zalo OA/Messenger/Webchat) rồi ghi tin ra (idempotent
    theo `external_id` do nhà cung cấp trả). Lỗi nhà cung cấp -> không ghi tin, trả mã lỗi + ref."""
    check(M, "write", conv_record(conv))
    body = text.strip()
    if not body:
        raise InvalidArgumentError("text required")
    if not frappe.db.exists(CONV, conv):
        raise NotFoundError("conversation")
    row = frappe.db.get_value(CONV, conv, ["channel", "external_user_id"], as_dict=True)
    ad.ensure_enabled(row.channel, enabled_channels())
    result = build_adapter(row.channel).send(row.external_user_id, body)
    if not result.ok:
        write_audit(CONV, conv, "send_failed", {"channel": row.channel, "error": result.error})
        raise InvalidArgumentError(f"Gửi tin thất bại: {result.error}")
    frappe.get_doc(
        {
            "doctype": MSG,
            "conversation": conv,
            "direction": "OUT",
            "channel": row.channel,
            "external_id": result.external_id,
            "text": body[: ad.TEXT_MAX],
        }
    ).insert(ignore_permissions=True)
    frappe.db.set_value(CONV, conv, "status", "WAITING_CUSTOMER")
    write_audit(CONV, conv, "send", {"channel": row.channel, "external_id": result.external_id})
    return {"name": conv, "external_id": result.external_id}


def sync_channel(channel: str, since: int) -> dict[str, Any]:
    """Đồng bộ chủ động (Zalo listrecentchat; Facebook Inbox + bình luận). `since`: Zalo ms, Facebook s."""
    check(M, "manage_config")
    if channel not in (ad.ZALO, ad.FACEBOOK):
        raise InvalidArgumentError("Kênh không hỗ trợ đồng bộ")
    res = poll(channel, max(0, int(since)))
    write_audit(CONV, channel, "sync", {"channel": channel, "created": res["created"]})
    return res


def _meta_client() -> MetaGraphClient:
    ad.ensure_enabled(ad.FB_ADS, enabled_channels())
    return MetaGraphClient(load_config("meta"))


def fb_posts(limit: int = 25) -> list[dict[str, Any]]:
    check(M, "read")
    ad.ensure_enabled(ad.FACEBOOK, enabled_channels())
    client = MetaGraphClient(load_config("meta"))
    return [
        {"id": p.post_id, "message": p.message, "created_time": p.created_time, "url": p.permalink}
        for p in client.posts(max(1, min(int(limit), 100)))
    ]


def fb_ads_insights(date_preset: str = "last_7d", level: str = "campaign") -> list[dict[str, Any]]:
    check(M, "read")
    return [
        {
            "campaign_id": i.campaign_id,
            "campaign_name": i.campaign_name,
            "impressions": i.impressions,
            "clicks": i.clicks,
            "reach": i.reach,
            "spend": str(i.spend),
            "date_start": i.date_start,
            "date_stop": i.date_stop,
        }
        for i in _meta_client().insights(date_preset, level)
    ]
