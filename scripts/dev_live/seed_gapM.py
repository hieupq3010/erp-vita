"""Seed gap M: trực lead, mục tiêu quý, nhãn + kết quả liên hệ, lead chờ lâu, nhóm khách, sở hữu, đề nghị sửa dữ liệu, phiếu kỹ thuật, deal đứng yên.

Dựng bằng API whitelisted thật dưới đúng người dùng (RBAC thật). Idempotent theo dấu `GM-`.
"""

from __future__ import annotations

import datetime as dt
import json

from .seed import api
from .seed_modules import SALES, SMGR, TODAY, M
from .shim import frappe

OPS = M + "crm.api.crm_ops."
CRM = M + "crm.api.crm."


def _quarter() -> tuple[int, int]:
    return TODAY.year, (TODAY.month - 1) // 3 + 1


def _grant_manager() -> None:
    """Quản lý KD: duyệt (giao lead/khách, đặt mục tiêu, duyệt đề nghị, đóng phiếu) + xem toàn CRM; qua API ma trận thật."""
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
    have = {(g["module"], g["action"], tuple(g["scopes"])) for g in grants}
    for action in ("approve", "read"):
        if ("mod_crm", action, ("COMPANY_ALL",)) not in have:
            grants = [
                g
                for g in grants
                if not (g["module"] == "mod_crm" and g["action"] == action)
            ]
            grants.append(
                {"module": "mod_crm", "action": action, "scopes": ["COMPANY_ALL"]}
            )
    api(
        "Administrator",
        "vita_erp.vita_core.frappe_api.upsert_position_role_matrix",
        position=pos,
        grants_json=json.dumps(grants),
    )


def _sales_customers(limit: int) -> list[str]:
    """Khách do chính nhân viên KD tạo (đúng Data Scope; chạy luôn đường tạo khách nhanh trong form deal)."""
    out: list[str] = []
    for nm in (
        "GM Bệnh viện Nhi Đồng",
        "GM Phòng khám Đa khoa Tân Bình",
        "GM Nhà thuốc Long Châu Q7",
    ):
        found = frappe.db.get_value(
            "Customer", {"customer_name": nm, "owner": SALES}, "name"
        )
        if not found:
            r = api(
                SALES,
                OPS + "create_customer_inline",
                fields=json.dumps({"customer_name": nm, "customer_type": "Company"}),
                force=1,
            )
            found = r["name"] if r and r.get("status") == "CREATED" else None
        if found:
            out.append(found)
    return out[:limit]


def _duty_and_targets() -> None:
    for u in (SALES, SMGR):
        api(u, OPS + "set_duty", on_duty=1)
    year, q = _quarter()
    api(
        SMGR,
        OPS + "set_sales_target",
        sales_person=SALES,
        period_type="QUARTER",
        year=year,
        index=q,
        amount="900000000",
    )
    api(
        SMGR,
        OPS + "set_sales_target",
        sales_person=SMGR,
        period_type="YEAR",
        year=year,
        index=0,
        amount="6000000000",
    )


def _leads() -> None:
    if frappe.db.exists("Vita Lead", {"lead_name": "GM Bệnh viện Chợ Rẫy"}):
        return
    made = []
    for nm, company, phone in (
        ("GM Bệnh viện Chợ Rẫy", "BV Chợ Rẫy", "0912000111"),
        ("GM Phòng khám Minh Anh", "PK Minh Anh", "0912000222"),
        ("GM Nhà thuốc An Khang", "NT An Khang", "0912000333"),
    ):
        r = api(
            SALES,
            CRM + "create_lead",
            fields=json.dumps(
                {
                    "lead_name": nm,
                    "company_name": company,
                    "mobile_no": phone,
                    "source": "Website",
                }
            ),
        )
        if r:
            made.append(r["name"])
    if not made:
        return
    api(
        SALES,
        OPS + "set_lead_tags",
        name=made[0],
        tags=json.dumps(["VIP", "Bệnh viện"]),
    )
    api(
        SALES,
        OPS + "log_lead_outcome",
        name=made[0],
        channel="CALL",
        result="INTERESTED",
        note="Quan tâm găng tay nitrile",
        next_action_date="",
    )
    api(
        SALES,
        OPS + "log_lead_outcome",
        name=made[1],
        channel="ZALO",
        result="CALL_BACK",
        note="Hẹn gọi lại",
        next_action_date=(TODAY + dt.timedelta(days=2)).isoformat(),
    )
    if len(made) > 2:  # chờ phản hồi 10 giờ: job leo thang sẽ nhắc/chuyển
        old = (dt.datetime.now() - dt.timedelta(hours=10)).strftime("%Y-%m-%d %H:%M:%S")
        frappe.db.set_value("Vita Lead", made[2], "waiting_since", old)
        frappe.db.commit()


def _customers() -> None:
    names = _sales_customers(3)
    if names and not frappe.db.exists(
        "Vita Data Change Request", {"reason": "GM-seed đổi số điện thoại"}
    ):
        api(SALES, OPS + "assign_customer_owner", customer=names[0])
        api(
            SALES,
            OPS + "request_customer_change",
            customer=names[0],
            field="mobile_no",
            new_value="0909 888 777",
            reason="GM-seed đổi số điện thoại",
        )
    for nm, rule in (
        (
            "GM Khách có deal đang mở",
            {"field": "open_deals", "op": "gte", "value": "1"},
        ),
        ("GM Khách lâu chưa chăm", {"field": "idle_days", "op": "gte", "value": "30"}),
    ):
        same = frappe.get_all(
            "Vita Customer Segment",
            filters={"segment_name": nm},
            pluck="name",
            order_by="creation asc",
        )
        for extra in same[1:]:  # dọn bản trùng do các lần seed trước
            frappe.delete_doc(
                "Vita Customer Segment", extra, ignore_permissions=True, force=True
            )
        if not same:
            api(
                SMGR,
                OPS + "save_segment",
                segment_name=nm,
                rules=json.dumps([rule]),
                description="Nhóm động mẫu",
                is_shared=1,
            )
    frappe.db.commit()


def _tickets() -> None:
    if frappe.db.exists("Vita Service Ticket", {"subject": "GM Máy tạo oxy kêu to"}):
        return
    cust = _sales_customers(2)
    if not cust:
        return
    a = api(
        SALES,
        OPS + "create_ticket",
        fields=json.dumps(
            {
                "customer": cust[0],
                "subject": "GM Máy tạo oxy kêu to",
                "ticket_type": "REPAIR",
                "priority": "HIGH",
                "device": "OXY-5L",
            }
        ),
    )
    b = api(
        SALES,
        OPS + "create_ticket",
        fields=json.dumps(
            {
                "customer": cust[-1],
                "subject": "GM Lắp đặt máy hút dịch",
                "ticket_type": "INSTALL",
                "priority": "NORMAL",
            }
        ),
    )
    if b:
        api(
            SMGR,
            OPS + "set_ticket_status",
            name=b["name"],
            status="ASSIGNED",
            technician=SALES,
        )
    if a:
        api(
            SMGR,
            OPS + "set_ticket_status",
            name=a["name"],
            status="ASSIGNED",
            technician=SALES,
        )
        api(SALES, OPS + "set_ticket_status", name=a["name"], status="IN_PROGRESS")


def _stalled_deals() -> None:
    old = (TODAY - dt.timedelta(days=21)).isoformat()
    for name in frappe.get_all(
        "Vita Deal",
        filters={"status": "Open"},
        pluck="name",
        order_by="creation asc",
        limit=2,
    ):
        frappe.db.set_value("Vita Deal", name, "stage_since", old)
    frappe.db.commit()


def run_gapM() -> None:
    frappe.set_user("Administrator")
    _grant_manager()
    _duty_and_targets()
    _leads()
    _customers()
    _tickets()
    _stalled_deals()
