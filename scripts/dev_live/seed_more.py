"""Seed các module còn lại (đấu thầu, bán lẻ, CRM, quỹ, HĐĐT, dự án, cộng tác, lương thưởng...)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, HR, KEEPER, SALES, SMGR, TENDER, TODAY, M, _iso
from .shim import frappe


def _ins(doctype: str, **f: Any) -> None:
    frappe.get_doc({"doctype": doctype, **f}).insert(ignore_permissions=True)
    frappe.db.commit()


def seed_tender() -> None:
    if frappe.db.count("Vita Tender") == 0:
        for name, cust, won, tol in (
            ("Gói thầu VTYT 2026 - BV Chợ Rẫy", "Bệnh viện Chợ Rẫy", 20000, 10),
            ("Gói thầu găng tay - BV Tâm Anh", "Bệnh viện Đa khoa Tâm Anh", 8000, 5),
        ):
            _ins("Vita Tender", tender_name=name, customer=cust, won_qty=won, amended_delta=0, tolerance_percent=tol,
                 called_qty=0, status="Active", department="Kinh doanh", branch="HCM")
        for tender in frappe.get_all("Vita Tender", pluck="name"):
            for qty, days in ((2000, 10), (3500, 25)):
                api(SMGR, M + "tender_moq.api.tender_moq.create_call_off", tender=tender, qty=qty,
                    delivery_date=_iso(TODAY + dt.timedelta(days=days)))
        api(SMGR, M + "tender_moq.api.tender_moq.reserve_stock", item="NVM-GT-NIT", qty=1200,
            delivery_date=_iso(TODAY + dt.timedelta(days=10)))
    if frappe.db.count("Vita Purchase Pool") == 0:
        _ins("Vita Purchase Pool", pool_type="INTERNAL", importer_entity_name="Novamed Import", moq_qty=5000,
             mov_amount=200000000, department="Kinh doanh", branch="HCM")
        _ins("Vita Purchase Pool", pool_type="CO_PURCHASE", importer_entity_name="Medi Supply Co., Ltd", moq_qty=20000,
             mov_amount=500000000, department="Kinh doanh", branch="HCM")
    if frappe.db.count("Vita Tender Package") == 0:
        for name, cust, st, gd, days, val in (
            ("Gói 12: Vật tư tiêu hao 2027", "Bệnh viện Chợ Rẫy", "Chuẩn bị hồ sơ", "Hồ sơ dự thầu", 12, 4200000000),
            ("Gói 05: Găng tay y tế", "Bệnh viện Đa khoa Tâm Anh", "Đã nộp", "Chờ mở thầu", 3, 1800000000),
            ("Gói 08: Kim luồn", "Bệnh viện Nhi Đồng 1", "Mời thầu", "Theo dõi", 30, 950000000),
            ("Gói 02: Que thử đường huyết", "Bệnh viện Hoàn Mỹ", "Trúng toàn bộ", "Hoàn tất", -20, 620000000),
        ):
            _ins("Vita Tender Package", tender_name=name, customer=cust, status=st, giai_doan=gd,
                 bid_close=TODAY + dt.timedelta(days=days), handler=TENDER, phu_trach=SMGR, sales_person=SALES,
                 notice_no=f"TB-{random.randint(1000, 9999)}", bid_value=val, guarantee_amount=val // 100,
                 guarantee_bank="Vietcombank", guarantee_expiry=TODAY + dt.timedelta(days=days + 90),
                 department="Đấu thầu", branch="HCM")
        for pk in frappe.get_all("Vita Tender Package", pluck="name"):
            for title, d in (("Chuẩn bị hồ sơ năng lực", 5), ("Xin bảo lãnh dự thầu", 7), ("Báo giá chi tiết", 9)):
                _ins("Vita Tender Package Task", package=pk, title=title, assignee=TENDER,
                     due_date=TODAY + dt.timedelta(days=d), department="Đấu thầu", branch="HCM")


def seed_retail() -> None:
    if frappe.db.count("Vita Price Rule") == 0:
        for item, title, mode, price, disc, minq, to, tgt in (
            ("NVM-GT-NIT", "Giá sỉ thùng 10+", "percent", 0, 6, 10, "all", ""),
            ("NVM-GT-NIT", "Giá nhà thuốc Long Châu", "fixed", 185000, 0, 0, "customer", "Nhà thuốc Long Châu Q1"),
            ("NVM-KT-4L", "Giá bệnh viện", "percent", 0, 4, 5, "group", "Bệnh viện"),
        ):
            _ins("Vita Price Rule", title=title, item=item, priority=10, price_mode=mode, price=price,
                 discount_percent=disc, min_qty_thung=minq, applies_to=to, target=tgt,
                 valid_from=TODAY - dt.timedelta(days=30), valid_to=TODAY + dt.timedelta(days=300), enabled=1,
                 allow_promotions=1, department="Kinh doanh", branch="HCM")
    if frappe.db.count("Vita Promotion") == 0:
        tiers = json.dumps({"items": ["NVM-GT-NIT", "NVM-KT-4L"], "tiers": [
            {"name": "Bạc", "min_bags": 100}, {"name": "Vàng", "min_bags": 500}, {"name": "Kim cương", "min_bags": 2000}]})
        for title, pr, pc, tj in (("Khuyến mại Tết 2027", 1, 5, ""), ("Tri ân khách hàng", 2, 3, ""),
                                  ("Chương trình tích luỹ 2026", 3, 0, tiers)):
            _ins("Vita Promotion", title=title, priority=pr, percent=pc, stacking_mode="COMPOUNDING", max_discount_cap=50,
                 valid_from=TODAY - dt.timedelta(days=10), valid_to=TODAY + dt.timedelta(days=90), enabled=1,
                 accumulation_tiers_json=tj, department="Kinh doanh", branch="HCM")


def _path(pipe: str, target: str) -> list[str]:
    from vita_erp.modules.crm.domain import deal as dl  # noqa: PLC0415

    names = [s.name for s in dl.stages_of(pipe)]
    return names[1 : names.index(target) + 1] if target in names else []


def seed_crm() -> None:
    if frappe.db.count("Vita Lead") == 0:
        for f in (
            {"lead_name": "Nguyễn Hải Yến", "company_name": "Phòng khám Sài Gòn Care", "mobile_no": "0903123456",
             "email_id": "yen@saigoncare.vn", "city": "Hồ Chí Minh", "source": "Giới thiệu"},
            {"lead_name": "Trần Quốc Bảo", "company_name": "Bệnh viện Quận 7", "mobile_no": "0912345678",
             "email_id": "bao@bvq7.vn", "city": "Hồ Chí Minh", "source": "Hội thảo"},
            {"lead_name": "Lê Thị Hoa", "company_name": "Nhà thuốc An Khang", "mobile_no": "0987654321",
             "city": "Hà Nội", "source": "Facebook Ads"},
            {"lead_name": "Phạm Văn Long", "mobile_no": "0976112233", "city": "Đà Nẵng", "source": "Cold call"},
        ):
            api(SALES, M + "crm.api.crm.create_lead", fields=json.dumps(f))
        first = frappe.get_all("Vita Lead", pluck="name", limit=1)
        if first:
            api(SALES, M + "crm.api.crm.set_lead_status", name=first[0], new_status="Replied")
    if frappe.db.count("Vita Deal") == 0:
        for title, cust, pipe, target in (
            ("Cung ứng VTTH 2027 - Chợ Rẫy", "Bệnh viện Chợ Rẫy", "Bệnh viện - Vật tư tiêu hao", "Đấu thầu / Chào giá"),
            ("Găng tay nitrile - Tâm Anh", "Bệnh viện Đa khoa Tâm Anh", "Bệnh viện - Vật tư tiêu hao", "Báo giá & Hồ sơ"),
            ("Đại lý Long Châu", "Nhà thuốc Long Châu Q1", "Khách lẻ - OxyLife Home", "Báo giá & Đàm phán"),
            ("Hợp đồng Hoàn Mỹ", "Phòng khám Đa khoa Hoàn Mỹ", "Bệnh viện - Vật tư tiêu hao", "Thắng"),
        ):
            r = api(SALES, M + "crm.api.crm.create_deal", title=title, customer=cust, pipeline=pipe,
                    lines=json.dumps([{"item": "NVM-GT-NIT", "qty": 500, "rate": 190000},
                                      {"item": "NVM-KT-4L", "qty": 300, "rate": 70000}]))
            if r:
                for stage in _path(pipe, target):
                    api(SALES, M + "crm.api.crm.move_deal", name=r["name"], stage=stage)


def seed_treasury() -> None:
    if frappe.db.count("Vita Cashbook") == 0:
        _ins("Vita Cashbook", code="QT-HCM", kind="CASH", opening_balance=50000000, allow_negative=0,
             department="Kế toán", branch="HCM")
        _ins("Vita Cashbook", code="NH-VCB", kind="BANK", opening_balance=1200000000, allow_negative=0,
             receiving_account="0071000123456", department="Kế toán", branch="HCM")
        rows = (("QT-HCM", "IN", "12500000", "CASH_RECEIPT", "Thu tiền bán hàng"),
                ("QT-HCM", "OUT", "3200000", "PAYMENT", "Chi văn phòng phẩm"),
                ("NH-VCB", "IN", "184000000", "BANK_CREDIT", "BV Tam Anh thanh toan HD"),
                ("NH-VCB", "OUT", "75000000", "PAYMENT", "Thanh toan NCC A Chau"))
        for i, (book, d, amt, kind, ref) in enumerate(rows):
            api(ACC, M + "treasury.api.treasury.record_entry", book=book, direction=d, amount=amt, kind=kind,
                ref=ref, idempotency_key=f"seed-{i}")
    if frappe.db.count("Vita Warehouse Cash Shift") == 0:
        api(KEEPER, M + "treasury.api.treasury.shift_open", warehouse="Kho Tổng HCM", opening_cash="5000000")
        _ins("Vita Warehouse Cash Shift", warehouse="Kho Hà Nội", keeper=KEEPER, opening_cash=3000000,
             keeper_ship_advance=0, status="CLOSED", counted_cash=3000000, variance=0, department="Kho vận", branch="HN")


def seed_einvoice() -> None:
    if frappe.db.count("Vita E-Invoice") == 0:
        payload = json.dumps({"customer": "Bệnh viện Đa khoa Tâm Anh",
                              "lines": [{"name": "Găng tay nitrile", "qty": 300, "net_rate": 190000, "vat_rate": 8}]})
        for i, src in enumerate(("HDDT-DRAFT-001", "HDDT-DRAFT-002", "HDDT-DRAFT-003")):
            r = api(ACC, M + "einvoice.api.einvoice.create_draft", source_doc=src, payload_json=payload,
                    idempotency_key=f"seed-ei-{i}")
            if r and i < 2:
                api(ACC, M + "einvoice.api.einvoice.issue", name=r["name"])


def seed_projects_collab() -> None:
    if frappe.db.count("Vita Project") == 0:
        for title, due in (("Triển khai ERP VITA", 60), ("Mở rộng kho Hà Nội", 90)):
            p = api(SMGR, M + "projects.api.projects.create_project", title=title, manager=SMGR,
                    due_date=_iso(TODAY + dt.timedelta(days=due)))
            if p:
                for t, a, d in (("Khảo sát yêu cầu", SALES, 7), ("Chuẩn hoá danh mục sản phẩm", KEEPER, 14),
                                ("Đào tạo người dùng", HR, 30)):
                    api(SMGR, M + "projects.api.projects.create_item", project=p["name"], title=t, assignee=a,
                        due_date=_iso(TODAY + dt.timedelta(days=d)))
    if frappe.db.count("Vita Chat Channel") == 0:
        ch = api(CEO, M + "collab.api.collab.create_channel", title="Toàn công ty", kind="CHANNEL",
                 members=json.dumps([CEO, HR, SMGR, SALES, KEEPER, ACC, TENDER]))
        if ch:
            for who, text in ((CEO, "Chào cả nhà, ERP VITA chạy thử từ tuần này."),
                              (HR, "Ai chưa chấm công qua app báo em nhé."),
                              (SALES, "Em đã nhập báo giá Tâm Anh.")):
                api(who, M + "collab.api.collab.post_message", channel=ch["name"], body=text)
    if frappe.db.count("Vita Meeting") == 0:
        st = dt.datetime.combine(TODAY + dt.timedelta(days=1), dt.time(9, 0))
        api(CEO, M + "collab.api.collab.create_meeting", title="Họp giao ban tuần", starts_at=st.isoformat(sep=" "),
            ends_at=(st + dt.timedelta(hours=1)).isoformat(sep=" "),
            participants=json.dumps({SMGR: "ATTENDEE", HR: "SECRETARY", ACC: "ATTENDEE"}),
            agenda=json.dumps([{"title": "Doanh số tuần", "presenter": SMGR, "minutes": 20}, {"title": "Tồn kho cận date", "presenter": KEEPER, "minutes": 15}]), room="Phòng họp A")
        api(CEO, M + "collab.api.collab.create_event", title="Làm việc với Chợ Rẫy",
            starts_at=(st + dt.timedelta(hours=5)).isoformat(sep=" "),
            ends_at=(st + dt.timedelta(hours=6)).isoformat(sep=" "), attendees=json.dumps([SMGR]))


def seed_misc() -> None:
    if frappe.db.count("Vita KB Article") == 0:
        for t, a, cat in (
            ("Quy trình đổi trả hàng", "Đổi trả trong 7 ngày kể từ ngày giao, hàng còn nguyên tem niêm phong.", "Chính sách"),
            ("Bảo quản găng tay nitrile", "Nơi khô ráo, nhiệt độ dưới 30 độ C, tránh ánh nắng trực tiếp.", "Sản phẩm"),
            ("Cách tra cứu CO/CQ", "Vào Kho > Lô hàng, mở lô cần tra để xem trạng thái CO và CQ.", "Hướng dẫn"),
        ):
            _ins("Vita KB Article", title=t, answer=a, status="Published", is_public=1, audience="all", tags=cat,
                 category=cat, department="Kinh doanh", branch="HCM")
    if frappe.db.count("Vita Omni Conversation") == 0:
        for ch, name, phone, txts in (
            ("zalo", "Chị Mai", "0905111222", ["Cho mình hỏi giá găng tay nitrile thùng 10 hộp", "Có giao trong ngày không?"]),
            ("facebook", "Anh Tuấn", "0933444555", ["Bên mình có hoá đơn VAT không?"]),
        ):
            _ins("Vita Omni Conversation", channel=ch, account_id=f"{ch}-oa-1", external_user_id=f"{ch}-{phone}",
                 contact_name=name, phone=phone, assigned_to=SALES, status="open", unread=len(txts),
                 department="Kinh doanh", branch="HCM")
            cv = frappe.get_all("Vita Omni Conversation", filters={"phone": phone}, pluck="name")[0]
            for i, tx in enumerate(txts):
                _ins("Vita Omni Message", conversation=cv, direction="in", channel=ch, external_id=f"{cv}-{i}",
                     text=tx, department="Kinh doanh", branch="HCM")
    if frappe.db.count("Vita AI Usage Log") == 0:
        for i in range(12):
            _ins("Vita AI Usage Log", period=(TODAY - dt.timedelta(days=i * 3)).strftime("%Y-%m"), provider="mock",
                 purpose=random.choice(["tóm tắt hợp đồng", "trả lời khách", "phân loại lead"]),
                 input_tokens=random.randint(300, 2500), output_tokens=random.randint(80, 900),
                 cost=random.randint(200, 3000), prompt_sent="(đã ẩn thông tin cá nhân)",
                 department="Ban giám đốc", branch="HCM")
    if frappe.db.count("Vita Inventory Op") == 0:
        for op, st in (("RECEIPT", "DONE"), ("TRANSFER", "DONE"), ("STOCKTAKE", "OPEN"), ("ISSUE", "OPEN")):
            _ins("Vita Inventory Op", op_type=op, status=st, idempotency_key=f"seed-op-{op}",
                 payload=json.dumps({"warehouse": "Kho Tổng HCM"}), department="Kho vận", branch="HCM")


def seed_comp() -> None:
    y = TODAY.year
    if frappe.db.count("Vita Comp Rule") == 0:
        api(HR, M + "hrm_comp.api.hrm_comp.comp_rule_save", definition=json.dumps(
            {"code": "HOA_HONG", "kind": "PERCENT", "effective_from": f"{y}-01-01", "metric": "doanh_so",
             "positions": ["Nhân viên kinh doanh"], "rate": "1.5"}))
        api(HR, M + "hrm_comp.api.hrm_comp.comp_rule_save", definition=json.dumps(
            {"code": "THUONG_CO_DINH", "kind": "FIXED", "effective_from": f"{y}-01-01", "rate": "500000"}))
    last = (TODAY.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    if frappe.db.count("Vita Comp Run") == 0:
        emp = frappe.get_all("Employee", filters={"user_id": SALES}, pluck="name")
        if emp:
            api(HR, M + "hrm_comp.api.hrm_comp.comp_run", period=last, rows=json.dumps(
                [{"employee": emp[0], "base_salary": "12000000", "metrics": {"doanh_so": "480000000"}}]))
    if frappe.db.count("Vita Policy") == 0:
        r = api(HR, M + "hrm_comp.api.hrm_comp.policy_create_draft", policy_code="NOI-QUY-2027",
                title="Nội quy lao động 2027",
                body="Giờ làm việc 08:00-17:00, nghỉ trưa 60 phút. Chấm công bằng app trong bán kính văn phòng.",
                required_positions=json.dumps(["Nhân viên", "Nhân viên kinh doanh"]))
        if r:
            api(HR, M + "hrm_comp.api.hrm_comp.policy_publish", policy_code="NOI-QUY-2027", version=r.get("version", 1))
    if frappe.db.count("Vita Timesheet Month") == 0:
        api(HR, M + "hrm_comp.api.hrm_comp.timesheet_close", period=last)


def run_more() -> None:
    for fn in (seed_tender, seed_retail, seed_crm, seed_treasury, seed_einvoice, seed_projects_collab, seed_misc, seed_comp):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append({"step": fn.__name__, "error": f"{type(e).__name__}: {e}"})
        try:
            frappe.db.commit()
        except Exception:  # noqa: BLE001
            pass
