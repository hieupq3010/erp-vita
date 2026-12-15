"""Endpoint Hộp thư đa kênh: webhook công khai (guest) chỉ qua verify chữ ký; còn lại cần quyền."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..domain.guard import require_payload_size
from ..services import (
    assign as _assign,
)
from ..services import (
    fb_ads_insights as _fb_ads_insights,
)
from ..services import (
    fb_posts as _fb_posts,
)
from ..services import (
    handle_webhook,
    meta_challenge,
)
from ..services import inbox_service as inbox
from ..services import (
    list_conversations as _list,
)
from ..services import marketing_service as mkt
from ..services import (
    send_message as _send_message,
)
from ..services import (
    set_status as _set_status,
)
from ..services import (
    sync_channel as _sync_channel,
)

M = "mod_omnichannel"


def _headers() -> dict[str, str]:
    return {str(k): str(v) for k, v in frappe.request.headers.items()}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def webhook(channel: str) -> dict[str, Any]:
    declared = getattr(frappe.request, "content_length", None)
    require_payload_size(
        int(declared) if declared is not None else None
    )  # từ chối trước khi đọc body
    return handle_webhook(channel, _headers(), frappe.request.get_data())


@frappe.whitelist(allow_guest=True, methods=["GET"])
@module_guard(M)
@map_errors
def meta_verify(**kw: Any) -> str | None:
    return meta_challenge(
        kw.get("hub.mode"), kw.get("hub.verify_token"), str(kw.get("hub.challenge", ""))
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_conversations(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return _list(status, limit)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def assign(conv: str, user: str) -> dict[str, Any]:
    return _assign(conv, user)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_status(conv: str, status: str) -> dict[str, Any]:
    return _set_status(conv, status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def send_message(conv: str, text: str) -> dict[str, Any]:
    return _send_message(conv, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def sync_channel(channel: str, since: int = 0) -> dict[str, Any]:
    return _sync_channel(channel, int(since))


@frappe.whitelist()
@module_guard(M)
@map_errors
def fb_posts(limit: int = 25) -> list[dict[str, Any]]:
    return _fb_posts(int(limit))


@frappe.whitelist()
@module_guard(M)
@map_errors
def fb_ads_insights(date_preset: str = "last_7d", level: str = "campaign") -> list[dict[str, Any]]:
    return _fb_ads_insights(date_preset, level)


# ---- Hộp thư 3 cột (gap #1)
def _flag(v: Any) -> bool:
    return str(v).lower() in ("1", "true", "yes")


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_inbox(status: str = "", channel: str = "", mine: Any = 0, has_phone: Any = 0, q: str = "", limit: Any = 100) -> dict[str, Any]:  # fmt: skip
    return inbox.list_inbox(status, channel, _flag(mine), _flag(has_phone), q, int(limit))


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_conversation(conv: str, limit: Any = 100) -> dict[str, Any]:
    return inbox.get_conversation(conv, int(limit))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_lead_from_conversation(conv: str) -> dict[str, Any]:
    return inbox.create_lead_from_conversation(conv)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def send_reply(conv: str, text: str) -> dict[str, Any]:
    return inbox.send_reply(conv, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_contact(conv: str, contact_name: str | None = None, phone: str | None = None, referral_code: str | None = None, note: str | None = None) -> dict[str, Any]:  # fmt: skip
    return inbox.update_contact(conv, contact_name, phone, referral_code, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def tag_attribution(conv: str, ad_id: str = "", post_id: str = "") -> dict[str, Any]:
    return inbox.tag_attribution(conv, ad_id, post_id)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def send_payment_link(conv: str, amount: str, order_ref: str = "") -> dict[str, Any]:
    return inbox.send_payment_link(conv, amount, order_ref)


# ---- Kênh, quảng cáo, bài đăng (gap #13)
def _obj(v: Any) -> dict[str, Any]:
    parsed = frappe.parse_json(v) if isinstance(v, str) and v.strip() else v
    return parsed if isinstance(parsed, dict) else {}


@frappe.whitelist()
@module_guard(M)
@map_errors
def channel_overview() -> dict[str, Any]:
    return mkt.channel_overview()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_channel_account(data: Any = None, name: str = "") -> dict[str, Any]:
    return mkt.save_channel_account(_obj(data), name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_channel_account(name: str) -> dict[str, Any]:
    return mkt.delete_channel_account(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_ad_spend(date_from: str = "", date_to: str = "", channel: str = "") -> dict[str, Any]:
    return mkt.list_ad_spend(date_from, date_to, channel)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_ad_spend(data: Any = None) -> dict[str, Any]:
    return mkt.save_ad_spend(_obj(data))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_ad_spend(name: str) -> dict[str, Any]:
    return mkt.delete_ad_spend(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def sync_ad_spend(date_preset: str = "yesterday") -> dict[str, Any]:
    return mkt.sync_ad_spend(date_preset)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_posts() -> list[dict[str, Any]]:
    return mkt.list_posts()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def sync_posts(limit: Any = 25) -> dict[str, Any]:
    return mkt.sync_posts(int(limit))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_post_topic(name: str, topic: str = "") -> dict[str, Any]:
    return mkt.set_post_topic(name, topic)


@frappe.whitelist()
@module_guard(M)
@map_errors
def post_comments(post_id: str, limit: Any = 50) -> list[dict[str, Any]]:
    return mkt.post_comments(post_id, int(limit))
