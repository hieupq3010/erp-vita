"""Seed Agent C: CRM phong phú (lead, deal, liên hệ, thùng rác), đã-xem, ghim, menu theo vị trí.

Gọi API/service thật dưới đúng người dùng; idempotent (chỉ thêm khi còn thiếu).
"""

from __future__ import annotations

import json
from typing import Any

from .seed import REPORT, api, email, step
from .shim import frappe

M = "vita_erp.modules."
SALES, SMGR, CEO = email("sales"), email("sales.mgr"), email("ceo")

LEADS = (
    (
        "Võ Minh Tuấn",
        "Bệnh viện Nhi Đồng 1",
        "0908111222",
        "tuan@nhidong1.vn",
        "Hồ Chí Minh",
        "Hội thảo",
    ),
    (
        "Đặng Thu Hà",
        "Phòng khám Y Đức",
        "0912333444",
        "ha@yduc.vn",
        "Hồ Chí Minh",
        "Giới thiệu",
    ),
    (
        "Bùi Quang Huy",
        "Nhà thuốc Phước An",
        "0933555666",
        "",
        "Cần Thơ",
        "Facebook Ads",
    ),
    (
        "Ngô Thanh Vân",
        "Bệnh viện Đa khoa Cần Thơ",
        "0944777888",
        "van@bvct.vn",
        "Cần Thơ",
        "Cold call",
    ),
    (
        "Hoàng Gia Bảo",
        "Công ty Dược Phẩm Hưng Thịnh",
        "0955999000",
        "bao@hungthinh.vn",
        "Hà Nội",
        "Website",
    ),
    (
        "Lý Kim Ngân",
        "Phòng khám Đa khoa Hòa Hảo",
        "0966121212",
        "ngan@hoahao.vn",
        "Hồ Chí Minh",
        "Giới thiệu",
    ),
    ("Trương Văn Phát", "Nhà thuốc Minh Châu", "0977343434", "", "Đà Nẵng", "Zalo OA"),
    (
        "Phan Thị Lan",
        "Bệnh viện Phụ sản Hà Nội",
        "0988565656",
        "lan@bvps.vn",
        "Hà Nội",
        "Hội thảo",
    ),
)
EXTRA_DEALS = (
    (
        "Nitrile - Nhi Đồng 1",
        "Bệnh viện Nhi Đồng 1",
        "Bệnh viện - Vật tư tiêu hao",
        "Báo giá & Hồ sơ",
    ),
    (
        "Kim tiêm 4L - Y Đức",
        "Phòng khám Y Đức",
        "Doanh nghiệp - OxyLife B2B",
        "Gặp gỡ & Demo",
    ),
    (
        "OxyLife Home - Phước An",
        "Nhà thuốc Phước An",
        "Khách lẻ - OxyLife Home",
        "Tư vấn",
    ),
    (
        "Thiết bị oxy - Cần Thơ",
        "Bệnh viện Đa khoa Cần Thơ",
        "Bệnh viện - Thiết bị",
        None,
    ),
)


def _path(pipeline: str, target: str | None) -> list[str]:
    from vita_erp.modules.crm.domain import deal as dl  # noqa: PLC0415

    stages = [s.name for s in dl.stages_of(pipeline)]
    if target is None:
        return stages[1:3]
    return stages[1 : stages.index(target) + 1] if target in stages else []


def _customer(name: str) -> str | None:
    rows = frappe.get_all(
        "Customer", filters={"customer_name": name}, pluck="name", limit=1
    )
    return rows[0] if rows else None


def _grant_trash_to_sales_manager() -> None:
    """Quản lý KD được xoá mềm/khôi phục CRM (action delete, toàn bộ CRM); đi qua API ma trận thật."""
    pos = frappe.db.get_value("Employee", {"user_id": SMGR}, "designation")
    if not pos:
        return
    rows = frappe.get_all(
        "Vita Position Role Matrix",
        filters={"position": pos},
        fields=["module_id", "action", "scopes"],
        limit_page_length=5000,
    )
    grants = [
        {
            "module": r["module_id"],
            "action": r["action"],
            "scopes": [x for x in (r["scopes"] or "").split(",") if x],
        }
        for r in rows
    ]
    if any(g["module"] == "mod_crm" and g["action"] == "delete" for g in grants):
        return
    grants.append({"module": "mod_crm", "action": "delete", "scopes": ["COMPANY_ALL"]})
    api(
        "Administrator",
        "vita_erp.vita_core.frappe_api.upsert_position_role_matrix",
        position=pos,
        grants_json=json.dumps(grants),
    )


@step("agent C: crm leads/deals/contacts")
def seed_crm_rich() -> None:
    _grant_trash_to_sales_manager()
    have = {
        r["lead_name"]
        for r in frappe.get_all(
            "Vita Lead", fields=["lead_name"], limit_page_length=1000
        )
    }
    for name, company, phone, mail, city, source in LEADS:
        if name in have:
            continue
        api(
            SALES,
            M + "crm.api.crm.create_lead",
            fields=json.dumps(
                {
                    "lead_name": name,
                    "company_name": company,
                    "mobile_no": phone,
                    "email_id": mail,
                    "city": city,
                    "source": source,
                }
            ),
        )
    names = frappe.get_all(
        "Vita Lead", filters={"status": "Open"}, pluck="name", limit=8
    )
    for i, n in enumerate(names[:4]):
        api(
            SALES,
            M + "crm.api.crm.set_lead_status",
            name=n,
            status=("Replied", "Opportunity", "Quotation", "Interested")[i],
            quiet=True,
        )
    for title, cust, pipe, target in EXTRA_DEALS:
        if frappe.db.exists("Vita Deal", {"title": title}):
            continue
        cid = _customer(cust)
        if cid is None:
            cid = (
                frappe.get_doc(
                    {
                        "doctype": "Customer",
                        "customer_name": cust,
                        "customer_type": "Company",
                    }
                )
                .insert(ignore_permissions=True)
                .name
            )
        r = api(
            SALES,
            M + "crm.api.crm.create_deal",
            title=title,
            customer=cid,
            pipeline=pipe,
            lines=json.dumps([{"item": "NVM-GT-NIT", "qty": 200, "rate": 185000}]),
        )
        for stage in _path(pipe, target) if r else []:
            api(
                SALES,
                M + "crm.api.crm.move_deal",
                name=r["name"],
                stage=stage,
                quiet=True,
            )
    cust_ids = frappe.get_all("Customer", pluck="name", limit=12)
    have_c = {
        r["first_name"]
        for r in frappe.get_all(
            "Vita CRM Contact", fields=["first_name"], limit_page_length=1000
        )
    }
    people = (
        "Nguyễn Văn An",
        "Trần Thị Bích",
        "Lê Hoàng Cường",
        "Phạm Minh Đức",
        "Võ Thị Em",
        "Đỗ Quốc Phong",
    )
    for i, p in enumerate(people):
        if p in have_c or not cust_ids:
            continue
        frappe.get_doc(
            {
                "doctype": "Vita CRM Contact",
                "customer": cust_ids[i % len(cust_ids)],
                "first_name": p,
                "phone": f"09010{i}{i}{i}{i}{i}",
                "email": f"lienhe{i}@example.vn",
            }
        ).insert(ignore_permissions=True)
    # thùng rác: một lead và một deal đã xoá mềm (quản lý KD, có lý do)
    trash_lead = frappe.get_all(
        "Vita Lead", filters={"lead_name": "Phạm Văn Long"}, pluck="name", limit=1
    )
    if trash_lead:
        api(
            SMGR,
            M + "crm.api.workspace.soft_delete",
            kind="lead",
            name=trash_lead[0],
            reason="Số điện thoại sai, lead trùng",
            quiet=True,
        )
    lost = frappe.get_all(
        "Vita Deal",
        filters={"status": "Open"},
        pluck="name",
        limit=1,
        order_by="creation desc",
    )
    if lost and not frappe.db.exists("Vita Deal", {"is_deleted": 1}):
        api(
            SMGR,
            M + "crm.api.workspace.soft_delete",
            kind="deal",
            name=lost[0],
            reason="Nhập nhầm khách hàng",
            quiet=True,
        )


@step("agent C: shell seen/menu/pins")
def seed_shell() -> None:
    for kind, doctype in (("lead", "Vita Lead"), ("deal", "Vita Deal")):
        names = frappe.get_all(doctype, pluck="name", limit=3)
        for n in names:
            for user in (SALES, SMGR, CEO):
                if not frappe.db.exists(
                    "Vita Seen Record",
                    {"seen_user": user, "ref_doctype": doctype, "ref_name": n},
                ):
                    frappe.get_doc(
                        {
                            "doctype": "Vita Seen Record",
                            "seen_user": user,
                            "ref_doctype": doctype,
                            "ref_name": n,
                            "seen_at": frappe.utils.now(),
                        }
                    ).insert(ignore_permissions=True)
        REPORT["ok"].append(f"seen {kind}")
    for user, pins in (
        (SALES, ["sales", "hrm", "approvals"]),
        (SMGR, ["sales", "approvals"]),
    ):
        if not frappe.db.exists(
            "Vita User Pref", {"pref_user": user, "pref_key": "pinned_apps"}
        ):
            frappe.get_doc(
                {
                    "doctype": "Vita User Pref",
                    "pref_user": user,
                    "pref_key": "pinned_apps",
                    "pref_value": json.dumps(pins),
                }
            ).insert(ignore_permissions=True)
    designations: list[Any] = frappe.get_all("Designation", pluck="name", limit=40)
    for pos in designations:
        if "Kinh doanh" in pos and not frappe.db.exists(
            "Vita Menu Config", {"position": pos}
        ):
            items = [
                {"route": "/vita/crm", "hidden": False},
                {"route": "/vita/crm/leads", "hidden": False},
                {"route": "/vita/crm/trash", "hidden": True},
            ]
            frappe.get_doc(
                {
                    "doctype": "Vita Menu Config",
                    "position": pos,
                    "items_json": json.dumps(items),
                    "mobile_pins_json": json.dumps(["/vita/crm", "/vita/crm/leads"]),
                }
            ).insert(ignore_permissions=True)


@step("agent C: notes, handovers, overdue deal")
def seed_more_c() -> None:
    acc, ceo = email("acc"), email("ceo")
    deal = frappe.get_all(
        "Vita Deal",
        filters={"status": "Open"},
        pluck="name",
        limit=1,
        order_by="creation asc",
    )
    if deal and not frappe.db.exists(
        "Comment", {"reference_name": deal[0], "comment_type": "Comment"}
    ):
        note = "vita_erp.vita_core.shell_api.post_note"
        api(
            SALES,
            note,
            ref_doctype="Vita Deal",
            ref_name=deal[0],
            content="Khách yêu cầu báo giá lại theo số lượng 300 hộp.",
        )
        api(
            SMGR,
            note,
            ref_doctype="Vita Deal",
            ref_name=deal[0],
            content="Đã duyệt mức chiết khấu 5%, gửi báo giá trong tuần.",
        )
    if not frappe.db.count("Vita Cash Handover"):
        base = M + "treasury.api.handover."
        for owner, job, amount, adv in (
            ("Bệnh viện Chợ Rẫy", "JOB-0101", "12500000", "250000"),
            ("Nhà thuốc Long Châu Q1", "JOB-0102", "4800000", "0"),
        ):
            r = api(
                acc,
                base + "handover_create",
                warehouse="Kho HCM",
                owner_party=owner,
                ship_advance=adv,
                receiver=ceo,
                items=json.dumps([{"job": job, "amount": amount}]),
                note="Bàn giao cuối ngày",
            )
            if r and owner == "Bệnh viện Chợ Rẫy":
                api(
                    ceo,
                    base + "handover_confirm",
                    name=r["name"],
                    photo_ref="/private/files/phieu-ky-0101.jpg",
                )
    stale = frappe.get_all(
        "Vita Deal",
        filters={"status": "Open", "is_deleted": 0},
        pluck="name",
        limit=1,
        order_by="creation desc",
    )
    if stale:
        frappe.db.set_value(
            "Vita Deal", stale[0], "stage_since", "2026-08-01"
        )  # quá SLA: để job SLA có việc
        frappe.db.commit()


def run_c() -> None:
    seed_crm_rich()
    seed_shell()
    seed_more_c()
