"""Kênh, quảng cáo (Ad Spend/CIR) và bài đăng Fanpage. Số liệu nhập tay hoặc đồng bộ qua adapter Meta thật;
thiếu khoá thì adapter trả 503 (không dữ liệu giả). Tiền dùng Decimal."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.integration_http import IntegrationNotConfiguredError
from vita_erp.vita_core.integration_runtime import load_config

from ..domain import adapters as ad
from ..domain import inbox_ops as ops
from ..domain.inbox_ops import AdSpendRow
from ..integrations.meta_graph import MetaGraphClient
from . import M, enabled_channels

ACCOUNT = "Vita Channel Account"
SPEND = "Vita Ad Spend"
POST = "Vita Omni Post"
CONV = "Vita Omni Conversation"
SYNC_PRESETS = ("today", "yesterday")


def _meta() -> MetaGraphClient:
    """Adapter Meta thật; thiếu khoá thì 503 ERR_INTEGRATION_NOT_CONFIGURED (liệt kê TÊN khoá thiếu)."""
    cfg = load_config("meta")
    if not cfg.configured:
        raise IntegrationNotConfiguredError(
            "Chưa cấu hình Meta, thiếu: " + ", ".join(cfg.missing), provider="meta"
        )
    return MetaGraphClient(cfg)


_PROVIDER = {ad.ZALO: "zalo", ad.FACEBOOK: "meta", ad.FB_ADS: "meta"}


# ------------------------------------------------------------ Kênh
def channel_overview() -> dict[str, Any]:
    """Mỗi kênh: đã đủ khoá tích hợp chưa (chỉ tên khoá thiếu, không lộ giá trị) + tài khoản đã khai."""
    check(M, "read")
    accounts = frappe.get_all(
        ACCOUNT,
        fields=["name", "channel", "account_id", "display_name", "enabled", "note"],
        order_by="channel asc, account_id asc",
        limit_page_length=500,
    )
    on = enabled_channels()
    out = []
    for ch in ad.CHANNELS:
        prov = _PROVIDER.get(ch)
        cfg = load_config(prov) if prov else None
        out.append(
            {
                "channel": ch,
                "enabled": ch in on,
                "needs_keys": prov is not None,
                "configured": True if cfg is None else cfg.configured,
                "missing": [] if cfg is None else list(cfg.missing),
                "accounts": [
                    {**a, "enabled": bool(a.get("enabled"))} for a in accounts if a["channel"] == ch
                ],
            }
        )
    return {"channels": out}


def save_channel_account(data: dict[str, Any], name: str = "") -> dict[str, Any]:
    check(M, "manage_config")
    clean = ops.clean_channel_account(data)
    dup = frappe.db.get_value(
        ACCOUNT, {"channel": clean["channel"], "account_id": clean["account_id"]}, "name"
    )
    if name:
        if not frappe.db.exists(ACCOUNT, name):
            raise NotFoundError("channel account")
        if dup and dup != name:
            raise InvalidArgumentError("Tài khoản này đã tồn tại")
        frappe.db.set_value(ACCOUNT, name, clean)
        write_audit(ACCOUNT, name, "update", {"enabled": clean["enabled"]})
        return {"name": name, **clean}
    if dup:
        raise InvalidArgumentError("Tài khoản này đã tồn tại")
    doc = frappe.get_doc({"doctype": ACCOUNT, **clean}).insert(ignore_permissions=True)
    write_audit(ACCOUNT, doc.name, "create", {"channel": clean["channel"]})
    return {"name": doc.name, **clean}


def delete_channel_account(name: str) -> dict[str, Any]:
    check(M, "manage_config")
    if not frappe.db.exists(ACCOUNT, name):
        raise NotFoundError("channel account")
    write_audit(ACCOUNT, name, "delete")
    frappe.delete_doc(ACCOUNT, name, ignore_permissions=True)
    return {"name": name, "deleted": True}


# ------------------------------------------------------------ Ad Spend / CIR
def _row_dict(r: Any) -> dict[str, Any]:
    return {
        "spend_date": str(r["spend_date"])[:10], "channel": r["channel"], "campaign_id": r["campaign_id"],
        "campaign_name": r.get("campaign_name") or "", "spend": r.get("spend") or 0,
        "impressions": r.get("impressions") or 0, "clicks": r.get("clicks") or 0,
        "leads": r.get("leads") or 0, "orders": r.get("orders") or 0,
        "revenue": r.get("revenue") or 0, "source": r.get("source") or "MANUAL",
    }  # fmt: skip


def _opt(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def list_ad_spend(date_from: str = "", date_to: str = "", channel: str = "") -> dict[str, Any]:
    check(M, "read")
    filters: dict[str, Any] = {}
    if date_from or date_to:
        filters["spend_date"] = ["between", [date_from or "1900-01-01", date_to or "2999-12-31"]]
    if channel:
        filters["channel"] = channel
    rows = frappe.get_all(
        SPEND,
        filters=filters,
        fields=[
            "name",
            "spend_date",
            "channel",
            "campaign_id",
            "campaign_name",
            "spend",
            "impressions",
            "clicks",
            "leads",
            "orders",
            "revenue",
            "source",
        ],
        order_by="spend_date desc, campaign_id asc",
        limit_page_length=2000,
    )
    items = [{"name": r["name"], **_row_dict(r)} for r in rows]
    totals = ops.summarize(ops.clean_ad_spend(i, i["source"]) for i in items)
    spend = sum((t.spend for t in totals), Decimal(0))
    revenue = sum((t.revenue for t in totals), Decimal(0))
    return {
        "items": items,
        "campaigns": [
            {
                "channel": t.channel, "campaign_id": t.campaign_id, "campaign_name": t.campaign_name,
                "spend": str(t.spend), "impressions": t.impressions, "clicks": t.clicks, "leads": t.leads,
                "orders": t.orders, "revenue": str(t.revenue),
                "cir_pct": _opt(t.cir_pct), "cpl": _opt(t.cpl),
            }
            for t in totals
        ],
        "total": {"spend": str(spend), "revenue": str(revenue), "cir_pct": _opt(ops.cir(spend, revenue))},
    }  # fmt: skip


def _upsert_spend(row: AdSpendRow) -> tuple[str, bool]:
    key = {"spend_date": row.spend_date, "channel": row.channel, "campaign_id": row.campaign_id}
    values = {
        "campaign_name": row.campaign_name, "spend": str(row.spend), "impressions": row.impressions,
        "clicks": row.clicks, "leads": row.leads, "orders": row.orders, "revenue": str(row.revenue),
        "source": row.source,
    }  # fmt: skip
    existing = frappe.db.get_value(SPEND, key, "name")
    if existing:
        if not row.campaign_name:  # nhập lại không kèm tên: giữ tên cũ
            values.pop("campaign_name")
        frappe.db.set_value(SPEND, existing, values)
        return str(existing), False
    doc = frappe.get_doc({"doctype": SPEND, **key, **values}).insert(ignore_permissions=True)
    return str(doc.name), True


def save_ad_spend(data: dict[str, Any]) -> dict[str, Any]:
    """Nhập tay một dòng chi phí (idempotent theo ngày + kênh + chiến dịch)."""
    check(M, "create")
    row = ops.clean_ad_spend(data, "MANUAL")
    name, created = _upsert_spend(row)
    write_audit(SPEND, name, "save", {"created": created, "spend": str(row.spend)})
    return {"name": name, "created": created}


def delete_ad_spend(name: str) -> dict[str, Any]:
    check(M, "delete")
    if not frappe.db.exists(SPEND, name):
        raise NotFoundError("ad spend")
    write_audit(SPEND, name, "delete")
    frappe.delete_doc(SPEND, name, ignore_permissions=True)
    return {"name": name, "deleted": True}


def sync_ad_spend(date_preset: str = "yesterday") -> dict[str, Any]:
    """Đồng bộ chi phí theo chiến dịch từ Meta Ads (adapter thật). Chỉ `today`/`yesterday` để mỗi dòng
    là đúng 1 ngày (idempotent). Lead/đơn/doanh thu giữ nguyên nếu dòng đã có (nhập tay)."""
    check(M, "manage_config")
    if date_preset not in SYNC_PRESETS:
        raise InvalidArgumentError("Chỉ đồng bộ được 'today' hoặc 'yesterday'")
    ad.ensure_enabled(ad.FB_ADS, enabled_channels())
    created = updated = 0
    for i in _meta().insights(date_preset, "campaign"):
        day = date.fromisoformat(i.date_start[:10]) if i.date_start else date.today()
        key = {"spend_date": day, "channel": ad.FB_ADS, "campaign_id": i.campaign_id}
        old = frappe.db.get_value(SPEND, key, ["leads", "orders", "revenue"], as_dict=True) or {}
        row = ops.clean_ad_spend(
            {
                "spend_date": day.isoformat(), "channel": ad.FB_ADS, "campaign_id": i.campaign_id,
                "campaign_name": i.campaign_name, "spend": str(i.spend), "impressions": i.impressions,
                "clicks": i.clicks, "leads": old.get("leads") or 0, "orders": old.get("orders") or 0,
                "revenue": str(old.get("revenue") or 0),
            },
            "SYNC",
        )  # fmt: skip
        _, is_new = _upsert_spend(row)
        created += int(is_new)
        updated += int(not is_new)
    write_audit(
        SPEND, ad.FB_ADS, "sync", {"preset": date_preset, "created": created, "updated": updated}
    )
    return {"created": created, "updated": updated}


# ------------------------------------------------------------ Bài đăng Fanpage
def list_posts() -> list[dict[str, Any]]:
    check(M, "read")
    rows = frappe.get_all(
        POST,
        fields=["name", "post_id", "message", "created_time", "permalink", "topic", "synced_at"],
        order_by="created_time desc",
        limit_page_length=200,
    )
    tagged: dict[str, int] = {}
    for c in frappe.get_all(
        CONV, fields=["post_id"], filters={"post_id": ["!=", ""]}, limit_page_length=5000
    ):
        tagged[c["post_id"]] = tagged.get(c["post_id"], 0) + 1
    return [{**r, "conversations": tagged.get(r["post_id"], 0)} for r in rows]


def sync_posts(limit: int = 25) -> dict[str, Any]:
    """Kéo bài đăng Fanpage qua adapter Meta thật vào bảng cục bộ (idempotent theo post_id)."""
    check(M, "manage_config")
    ad.ensure_enabled(ad.FACEBOOK, enabled_channels())
    created = updated = 0
    now = datetime.now().isoformat(timespec="seconds")
    for p in _meta().posts(max(1, min(int(limit), 100))):
        values = {
            "channel": ad.FACEBOOK, "message": p.message[:5000], "created_time": p.created_time,
            "permalink": p.permalink, "synced_at": now,
        }  # fmt: skip
        existing = frappe.db.get_value(POST, {"post_id": p.post_id}, "name")
        if existing:
            frappe.db.set_value(POST, existing, values)
            updated += 1
        else:
            frappe.get_doc({"doctype": POST, "post_id": p.post_id, **values}).insert(
                ignore_permissions=True
            )
            created += 1
    write_audit(POST, ad.FACEBOOK, "sync", {"created": created, "updated": updated})
    return {"created": created, "updated": updated}


def set_post_topic(name: str, topic: str) -> dict[str, Any]:
    check(M, "write")
    if not frappe.db.exists(POST, name):
        raise NotFoundError("post")
    t = topic.strip()[: ops.NAME_MAX]
    frappe.db.set_value(POST, name, "topic", t)
    write_audit(POST, name, "set_topic", {"topic": t})
    return {"name": name, "topic": t}


def post_comments(post_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Bình luận của một bài, đọc trực tiếp qua adapter Meta (không lưu). Chưa cấu hình -> 503."""
    check(M, "read")
    ad.ensure_enabled(ad.FACEBOOK, enabled_channels())
    pid = ops.clean_ref_id(post_id, "Mã bài đăng")
    if pid == "":
        raise InvalidArgumentError("Mã bài đăng bắt buộc")
    return [
        {
            "id": c.comment_id,
            "from_name": c.from_name,
            "message": c.message,
            "created_time": c.created_time,
        }
        for c in _meta().comments(pid, max(1, min(int(limit), 100)))
    ]
