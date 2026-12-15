"""Hộp thư 3 cột: danh sách lọc, xem hội thoại, trả lời, cập nhật hồ sơ, gắn quảng cáo/bài đăng, link thanh toán.

Quyền kiểm ở server (`check`). Gửi tin dùng adapter kênh thật (`send_message`); link thanh toán qua Port
(`ports.payment_link_port`), thiếu cấu hình thì trả lỗi 503 trung thực, không giả link.
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import can, check, requested_modules, write_audit

from ..domain import inbox_ops as ops
from ..domain.inbox import STATUSES
from ..ports import crm_port, payment_link_port
from . import CONV, MSG, M, conv_record, scope_rows, send_message

SNIPPET = 90


def _norm_status(s: Any) -> str:
    v = str(s or "OPEN").upper()
    return v if v in STATUSES else "OPEN"


def _last_texts(conv_names: list[str]) -> dict[str, str]:
    """Tin mới nhất mỗi hội thoại (1 truy vấn, sắp tăng dần nên bản sau đè bản trước)."""
    if not conv_names:
        return {}
    rows = frappe.get_all(
        MSG,
        filters={"conversation": ["in", conv_names]},
        fields=["conversation", "text"],
        order_by="creation asc",
        limit_page_length=5000,
    )
    return {r["conversation"]: str(r["text"] or "")[:SNIPPET] for r in rows}


def list_inbox(
    status: str = "",
    channel: str = "",
    mine: bool = False,
    has_phone: bool = False,
    q: str = "",
    limit: int = 100,
) -> dict[str, Any]:
    """Danh sách hội thoại + số đếm theo trạng thái/kênh (đếm trên toàn bộ, không theo bộ lọc)."""
    check(M, "read")
    me = frappe.session.user
    rows = frappe.get_all(
        CONV,
        fields=[
            "name",
            "channel",
            "contact_name",
            "status",
            "assigned_to",
            "unread",
            "phone",
            "modified",
            "ad_id",
            "post_id",
            "owner",
            "department",
            "branch",
        ],
        order_by="modified desc",
        limit_page_length=1000,
    )
    rows = scope_rows("read", [dict(r) for r in rows])
    counts: dict[str, int] = {s: 0 for s in STATUSES}
    by_channel: dict[str, int] = {}
    for r in rows:
        r["status"] = _norm_status(r.get("status"))
        counts[r["status"]] += 1
        by_channel[r["channel"]] = by_channel.get(r["channel"], 0) + 1
    needle = q.strip().lower()
    keep = [
        r
        for r in rows
        if (not status or r["status"] == status)
        and (not channel or r["channel"] == channel)
        and (not mine or r.get("assigned_to") == me)
        and (not has_phone or bool(r.get("phone")))
        and (
            not needle
            or needle in str(r.get("contact_name") or "").lower()
            or needle in str(r.get("phone") or "")
        )
    ][: max(1, min(int(limit), 200))]
    last = _last_texts([r["name"] for r in keep])
    items = [
        {
            "name": r["name"], "channel": r["channel"], "contact_name": r.get("contact_name") or "",
            "status": r["status"], "assigned_to": r.get("assigned_to") or "", "unread": int(r.get("unread") or 0),
            "phone": r.get("phone") or "", "modified": str(r.get("modified") or ""),
            "last_text": last.get(r["name"], ""),
            "ad_id": r.get("ad_id") or "", "post_id": r.get("post_id") or "",
        }
        for r in keep
    ]  # fmt: skip
    return {"items": items, "counts": counts, "by_channel": by_channel}


def _conv(name: str) -> Any:
    if not frappe.db.exists(CONV, name):
        raise NotFoundError("conversation")
    return frappe.get_doc(CONV, name)


def get_conversation(conv: str, limit: int = 100) -> dict[str, Any]:
    """Hội thoại + tin (cũ -> mới). Người có quyền ghi mở xem thì unread về 0."""
    doc = _conv(conv)
    check(M, "read", conv_record(conv))
    msgs = frappe.get_all(
        MSG,
        filters={"conversation": conv},
        fields=["name", "direction", "text", "creation", "external_id"],
        order_by="creation desc",
        limit_page_length=max(1, min(int(limit), 500)),
    )
    msgs.reverse()
    if int(doc.unread or 0) > 0 and can(M, "write", conv_record(conv)):
        frappe.db.set_value(CONV, conv, "unread", 0)
    return {
        "name": doc.name,
        "channel": doc.channel,
        "status": _norm_status(doc.status),
        "contact_name": doc.contact_name or "",
        "phone": doc.phone or "",
        "assigned_to": doc.assigned_to or "",
        "referral_code": doc.referral_code or "",
        "ad_id": doc.ad_id or "",
        "post_id": doc.post_id or "",
        "note": doc.note or "",
        "lead": getattr(doc, "lead", "") or "",
        "messages": [
            {
                "name": m["name"],
                "direction": str(m["direction"] or "IN").upper(),
                "text": m["text"] or "",
                "creation": str(m["creation"]),
            }
            for m in msgs
        ],
    }


def send_reply(conv: str, text: str) -> dict[str, Any]:
    """Trả lời qua kênh của hội thoại (adapter thật); lỗi nhà cung cấp -> không ghi tin."""
    return send_message(conv, text)


def update_contact(
    conv: str,
    contact_name: str | None = None,
    phone: str | None = None,
    referral_code: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    _conv(conv)
    check(M, "write", conv_record(conv))
    upd = ops.clean_contact(contact_name, phone, referral_code, note)
    values = {
        k: v
        for k, v in (
            ("contact_name", upd.contact_name),
            ("phone", upd.phone),
            ("referral_code", upd.referral_code),
            ("note", upd.note),
        )
        if v is not None
    }
    frappe.db.set_value(CONV, conv, values)
    write_audit(CONV, conv, "update_contact", {"fields": sorted(values)})
    return {"name": conv, **values}


def tag_attribution(conv: str, ad_id: str = "", post_id: str = "") -> dict[str, Any]:
    """Gắn (hoặc bỏ gắn khi rỗng) quảng cáo/bài đăng nguồn cho hội thoại."""
    _conv(conv)
    check(M, "write", conv_record(conv))
    ad = ops.clean_ref_id(ad_id, "Mã quảng cáo")
    post = ops.clean_ref_id(post_id, "Mã bài đăng")
    frappe.db.set_value(CONV, conv, {"ad_id": ad, "post_id": post})
    write_audit(CONV, conv, "tag_attribution", {"ad_id": ad, "post_id": post})
    return {"name": conv, "ad_id": ad, "post_id": post}


def send_payment_link(conv: str, amount: str, order_ref: str = "") -> dict[str, Any]:
    """Tạo link thanh toán qua Port rồi gửi cho khách trong hội thoại. Chưa cấu hình -> 503 trung thực."""
    _conv(conv)
    check(M, "write", conv_record(conv))
    amt = ops.money(amount)
    if amt <= 0:
        raise InvalidArgumentError("Số tiền phải lớn hơn 0")
    ref = ops.clean_ref_id(order_ref, "Mã đơn")
    _conv(conv)
    link = payment_link_port(requested_modules()).create_link(
        amount=amt, ref_doctype=CONV, ref_name=conv
    )
    sent = send_message(conv, ops.payment_text(link.amount, link.url, ref))
    write_audit(
        CONV, conv, "send_payment_link", {"order_code": link.order_code, "amount": str(amt)}
    )
    return {"name": conv, "order_code": link.order_code, "checkout_url": link.url, **sent}


def create_lead_from_conversation(conv: str) -> dict[str, Any]:
    """Tạo lead CRM từ hội thoại (Port, không import module CRM). Đã gắn lead thì trả lead cũ; cùng SĐT với lead
    đang mở thì dùng lại. CRM tắt hoặc người gọi không có quyền tạo lead -> lỗi thật (409/403)."""
    doc = _conv(conv)
    check(M, "write", conv_record(conv))
    have = str(doc.get("lead") or "")
    if have:
        return {"name": conv, "lead": have, "created": False}
    name, phone = str(doc.contact_name or "").strip(), str(doc.phone or "").strip()
    if not name and not phone:
        raise InvalidArgumentError(
            "Hội thoại chưa có tên hoặc số điện thoại: cập nhật liên hệ trước khi tạo lead"
        )
    ref = crm_port(requested_modules()).ensure_lead(
        source=ops.lead_source(str(doc.channel)), phone=phone, name=name
    )
    frappe.db.set_value(CONV, conv, "lead", ref.name)
    write_audit(CONV, conv, "create_lead", {"lead": ref.name, "created": ref.created})
    return {"name": conv, "lead": ref.name, "created": ref.created, "lead_owner": ref.owner}
