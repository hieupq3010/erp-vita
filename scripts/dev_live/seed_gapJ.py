"""Seed gap J: Hộp thư (hồ sơ/nguồn/link), kênh + Ad Spend nhập tay, Tri thức nội bộ, lịch có lời mời.

Dựng bằng API whitelisted thật dưới đúng người dùng (RBAC thật). Idempotent theo dấu `GJ-`.
Không có dữ liệu bài đăng/bình luận Fanpage: cần khoá Meta thật (đồng bộ qua adapter).
"""

from __future__ import annotations

import datetime as dt
import json

from .seed import api
from .seed_modules import CEO, SALES, SMGR, TODAY, M
from .shim import frappe

OM = M + "omnichannel.api."
KB = M + "collab.api.knowledge."
CA = M + "collab.api.collab."


def _fix_legacy_values() -> None:
    """Seed cũ ghi trạng thái/hướng viết thường: chuẩn hoá để lọc theo trạng thái chạy đúng."""
    for name in frappe.get_all("Vita Omni Conversation", pluck="name"):
        st = frappe.db.get_value("Vita Omni Conversation", name, "status")
        if st and st != str(st).upper():
            frappe.db.set_value(
                "Vita Omni Conversation", name, "status", str(st).upper()
            )
    for name in frappe.get_all("Vita Omni Message", pluck="name"):
        d = frappe.db.get_value("Vita Omni Message", name, "direction")
        if d and d != str(d).upper():
            frappe.db.set_value("Vita Omni Message", name, "direction", str(d).upper())
    frappe.db.commit()


def _seed_webchat() -> None:
    """Hội thoại Webchat: kênh duy nhất trả lời được ở dev (adapter ghi tin ra, không cần khoá ngoài)."""
    cid = "webchat:web-1:gj-khach-1"
    if frappe.db.exists("Vita Omni Conversation", cid):
        return
    frappe.get_doc(
        {
            "doctype": "Vita Omni Conversation", "name": cid, "channel": "webchat", "account_id": "web-1",
            "external_user_id": "gj-khach-1", "contact_name": "Khách web GJ", "phone": "0988777666",
            "status": "OPEN", "unread": 2, "assigned_to": "",
        }
    ).insert(ignore_permissions=True)  # fmt: skip
    for i, text in enumerate(
        (
            "Cho mình hỏi giá hộp găng tay nitrile 100 cái",
            "Mình lấy 20 hộp, giao Quận 7 được không?",
        )
    ):
        frappe.get_doc(
            {
                "doctype": "Vita Omni Message", "conversation": cid, "direction": "IN", "channel": "webchat",
                "external_id": f"gj-in-{i}", "text": text,
            }
        ).insert(ignore_permissions=True)  # fmt: skip
    frappe.db.commit()


def _seed_inbox() -> None:
    _seed_webchat()
    if frappe.db.count("Vita Omni Conversation", {"note": "GJ-seed"}):
        return
    convs = frappe.get_all(
        "Vita Omni Conversation", pluck="name", order_by="creation asc"
    )
    if convs:
        api(
            CEO,
            OM + "update_contact",
            conv=convs[0],
            referral_code="CTV-0042",
            note="GJ-seed",
        )
        api(CEO, OM + "tag_attribution", conv=convs[0], ad_id="AD-TET-01", post_id="")
    if len(convs) > 1:
        api(CEO, OM + "tag_attribution", conv=convs[1], ad_id="", post_id="POST-1001")


def _seed_marketing() -> None:
    if frappe.db.count("Vita Channel Account") == 0:
        for ch, acc, name in (
            ("zalo", "oa-1", "Zalo OA Novamed"),
            ("facebook", "page-1", "Fanpage Novamed"),
        ):
            api(
                CEO,
                OM + "save_channel_account",
                data=json.dumps(
                    {"channel": ch, "account_id": acc, "display_name": name}
                ),
            )
    if frappe.db.count("Vita Ad Spend") == 0:
        for i in range(5):
            day = (TODAY - dt.timedelta(days=i)).isoformat()
            for cid, cname, spend, rev, leads in (
                ("AD-TET-01", "Khuyến mại Tết", 1_200_000 + i * 50_000, 4_800_000, 6),
                ("AD-GANG-02", "Găng tay nitrile", 800_000, 2_000_000 + i * 100_000, 3),
            ):
                api(
                    CEO,
                    OM + "save_ad_spend",
                    data=json.dumps(
                        {
                            "spend_date": day,
                            "channel": "fb_ads",
                            "campaign_id": cid,
                            "campaign_name": cname,
                            "spend": spend,
                            "impressions": 9000 - i * 300,
                            "clicks": 240,
                            "leads": leads,
                            "orders": 2,
                            "revenue": rev,
                        }
                    ),
                )


def _seed_kb() -> None:
    if frappe.db.count("Vita KB Article", {"category": "GJ"}):
        return
    arts = (
        (
            SALES,
            "Kịch bản trả lời khách hỏi giá sỉ",
            "Báo giá theo bậc số lượng, nhắc MOQ và thời gian giao.",
            "pending",
        ),
        (
            SALES,
            "Checklist xử lý khiếu nại giao hàng",
            "Ghi nhận, xin ảnh, chuyển kho kiểm tra, phản hồi trong 24 giờ.",
            "draft",
        ),
        (
            SMGR,
            "Chính sách chiết khấu nội bộ Q1",
            "Chiết khấu tối đa 50%, vượt cần quyền override_price.",
            "published",
        ),
    )
    for who, title, body, target in arts:
        made = api(
            who, KB + "save_article", title=title, answer=body, category="GJ", tags="gj"
        )
        if not made or target == "draft":
            continue
        api(who, KB + "submit_article", name=made["name"])
        if target == "published":
            api(
                CEO,
                KB + "review_article",
                name=made["name"],
                decision="approve",
                make_public=0,
            )


def _seed_calendar() -> None:
    if frappe.db.count("Vita Calendar Event", {"title": "GJ Giao ban đầu tháng"}):
        return
    st = dt.datetime.combine(TODAY + dt.timedelta(days=2), dt.time(14, 0))
    api(
        CEO,
        CA + "create_event",
        title="GJ Giao ban đầu tháng",
        starts_at=st.isoformat(sep=" "),
        ends_at=(st + dt.timedelta(hours=1)).isoformat(sep=" "),
        attendees=json.dumps([SMGR, SALES]),
        room="Phòng họp B",
        remind_minutes=30,
        force=1,
    )


def run_gapJ() -> None:
    frappe.set_user("Administrator")
    _fix_legacy_values()
    _seed_inbox()
    _seed_marketing()
    _seed_kb()
    _seed_calendar()
