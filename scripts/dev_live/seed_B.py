# ruff: noqa: E501
"""Seed Agent B: Kho (việc kho, chuyến, soạn gộp, nhận hàng, bàn giao tiền), Thầu và Việc.

Gọi API whitelisted thật dưới đúng người dùng (RBAC thật); idempotent (kiểm số lượng trước khi tạo).
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, HR, KEEPER, SALES, SMGR, TENDER, TODAY, _iso
from .shim import frappe

M = "vita_erp.modules."
WMS = M + "inventory_ops.api.wms."
OPS = M + "inventory_ops.api.inventory_ops."
HCM = "Kho Tổng HCM"
HN = "Kho Hà Nội"
BRAND = {
    "NVM-GT-NIT": "Hynozen", "NVM-KT-4L": "Hynozen", "NVM-BT-5ML": "Novamed",
    "NVM-KL-22G": "Novamed", "NVM-SK-500": "Medi Supply", "NVM-QT-GLU": "Medi Supply",
    "NVM-BG-VT": "Novamed", "NVM-NK-DT": "Medi Supply",
}  # fmt: skip
SAFETY = {
    "NVM-QT-GLU": 1000,
    "NVM-NK-DT": 500,
    "NVM-GT-NIT": 5000,
    "NVM-SK-500": 800,
    "NVM-KT-4L": 3000,
}


def _j(v: Any) -> str:
    return json.dumps(v, default=str)


def _ins(doctype: str, **f: Any) -> Any:
    doc = frappe.get_doc({"doctype": doctype, **f})
    doc.insert(ignore_permissions=True)
    frappe.db.commit()
    return doc


# ---------------------------------------------------------------- Kho
def seed_kho_master() -> None:
    for code, brand in BRAND.items():
        if frappe.db.exists("Item", code):
            frappe.db.set_value("Item", code, "brand", brand)
            frappe.db.set_value("Item", code, "safety_stock", SAFETY.get(code, 0))
            if not frappe.db.exists(
                "UOM Conversion Detail", {"parent": code, "uom": "Thùng"}
            ):
                doc = frappe.get_doc("Item", code)
                doc.append("uoms", {"uom": "Thùng", "conversion_factor": 12})
                doc.save(ignore_permissions=True)
    extra = (  # lô sắp hết hạn / đã quá hạn để màn Cảnh báo có dữ liệu
        ("NVM-BG-VT", "BG-2503", HCM, 900, 95, "VERIFIED", "VERIFIED"),
        ("NVM-KT-4L", "KT-2511", HCM, 400, -6, "VERIFIED", "VERIFIED"),
        ("NVM-SK-500", "SK-2509", HN, 300, 230, "VERIFIED", "PENDING"),
    )
    for item, batch, wh, qty, days, co, cq in extra:
        if frappe.db.exists("Batch", batch):
            continue
        _ins("Batch", batch_id=batch, item=item, expiry_date=TODAY + dt.timedelta(days=days),
             manufacturing_date=TODAY - dt.timedelta(days=300), custom_co_status=co, custom_cq_status=cq,
             custom_registration_number=f"REG-{batch}")  # fmt: skip
        _ins("Stock Ledger Entry", item_code=item, warehouse=wh, batch_no=batch, actual_qty=qty, is_cancelled=0,
             posting_date=TODAY - dt.timedelta(days=40), voucher_type="Stock Entry", voucher_no=f"STE-{batch}", docstatus=1)  # fmt: skip


def _mk_job(
    job_id: str, owner: str, ship: str, who: str, lines: list[dict[str, Any]], **kw: Any
) -> str | None:
    r = api(
        who,
        WMS + "create_wms_job",
        job_id=job_id,
        warehouse=HCM,
        lines=_j(lines),
        owner=owner,
        ship_method=ship,
        **kw,
    )
    return r["name"] if r else None


def seed_kho_jobs() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "JOB"}) > 2:
        return
    dl = lambda d: _iso(TODAY + dt.timedelta(days=d))  # noqa: E731
    specs = [
        (
            "WMS-0001",
            "Hynozen",
            "Tự giao",
            "BV Tâm Anh - Kho vật tư",
            "0901234567",
            "2B Phổ Quang, P.2, Tân Bình, TP.HCM",
            3_500_000,
            [
                {"item": "NVM-GT-NIT", "qty": 120, "lot": "GT-2601", "deadline": dl(0)},
                {"item": "NVM-KT-4L", "qty": 60, "deadline": dl(0)},
            ],
        ),
        (
            "WMS-0002",
            "Novamed",
            "Tự giao",
            "PK Hoàn Mỹ",
            "0902345678",
            "4 Hồ Bá Kiện, Q.10, TP.HCM",
            0,
            [
                {"item": "NVM-BT-5ML", "qty": 2000, "deadline": dl(1)},
                {"item": "NVM-KL-22G", "qty": 500, "deadline": dl(1)},
            ],
        ),
        (
            "WMS-0003",
            "Medi Supply",
            "Giao hàng nhanh",
            "Nhà thuốc Long Châu Q1",
            "0903456789",
            "Nguyễn Thị Minh Khai, Q.1, TP.HCM",
            0,
            [{"item": "NVM-SK-500", "qty": 150, "deadline": dl(-1)}],
        ),
        (
            "WMS-0004",
            "Hynozen",
            "Tự giao",
            "BV Chợ Rẫy - Khoa Dược",
            "0904567890",
            "201B Nguyễn Chí Thanh, Q.5, TP.HCM",
            12_800_000,
            [{"item": "NVM-GT-NIT", "qty": 300, "deadline": dl(2)}],
        ),
        (
            "WMS-0005",
            "Novamed",
            "Tự giao",
            "BV Nhi Đồng 1",
            "0905678901",
            "341 Sư Vạn Hạnh, Q.10, TP.HCM",
            4_200_000,
            [{"item": "NVM-BG-VT", "qty": 400, "deadline": dl(-2)}],
        ),
        (
            "WMS-0006",
            "Medi Supply",
            "Viettel Post",
            "BV Bạch Mai",
            "0906789012",
            "78 Giải Phóng, Hà Nội",
            0,
            [{"item": "NVM-QT-GLU", "qty": 40, "deadline": dl(3)}],
        ),
        (
            "WMS-0007",
            "Hynozen",
            "Tự giao",
            "Phòng khám An Sinh",
            "0907890123",
            "10 Trần Huy Liệu, Phú Nhuận, TP.HCM",
            1_900_000,
            [{"item": "NVM-KT-4L", "qty": 100, "deadline": dl(1)}],
        ),
        (
            "WMS-0008",
            "Novamed",
            "Tự giao",
            "BV Quận 2",
            "0908901234",
            "1 Nguyễn Thị Định, Q.2, TP.HCM",
            0,
            [{"item": "NVM-KL-22G", "qty": 800, "deadline": dl(4)}],
        ),
    ]
    names: dict[str, str] = {}
    for jid, owner, ship, rec, phone, addr, cod, lines in specs:
        n = _mk_job(
            jid,
            owner,
            ship,
            KEEPER,
            lines,
            recipient=rec,
            phone=phone,
            address=addr,
            cod_amount=cod,
            order_ref=f"SO-{jid[-4:]}",
        )
        if n:
            names[jid] = n
    # đi hết vòng đời cho vài việc để mọi cột Kanban đều có thẻ
    for jid in ("WMS-0001", "WMS-0004", "WMS-0005", "WMS-0007"):
        n = names.get(jid)
        if not n:
            continue
        doc = frappe.get_doc("Vita Inventory Op", n)
        lines = [
            {"item": x["item"], "qty": x["qty"], "lot": x.get("lot", "")}
            for x in json.loads(doc.payload)["lines"]
        ]
        api(
            KEEPER,
            WMS + "post_issue_lines",
            warehouse=HCM,
            lines=_j(lines),
            request_id=f"seed-issue-{jid}",
            job=n,
        )
    for jid in ("WMS-0004", "WMS-0005", "WMS-0007"):
        if jid in names:
            api(KEEPER, OPS + "job_action", name=names[jid], action="ship", args="{}")
    if "WMS-0005" in names:
        api(
            KEEPER,
            WMS + "set_shipping",
            name=names["WMS-0005"],
            carrier="Nội bộ",
            tracking="",
            fee=35000,
            fee_payer="Thủ kho ứng",
        )
        api(
            KEEPER,
            WMS + "finish_job",
            name=names["WMS-0005"],
            action="delivered",
            args=_j({"cash": 4_200_000, "photo": "anh-giao-WMS-0005.jpg"}),
        )
    if "WMS-0007" in names:
        api(
            KEEPER,
            WMS + "finish_job",
            name=names["WMS-0007"],
            action="delivery_failed",
            args=_j({"reason": "Khách vắng, hẹn giao lại thứ Hai", "photo": ""}),
        )
    if "WMS-0003" in names:  # chủ hàng gọi API, mất mạng khi gửi -> Chờ gửi
        doc = frappe.get_doc("Vita Inventory Op", names["WMS-0003"])
        p = json.loads(doc.payload)
        p.update({"remote_owner": True, "pending_action": "ship"})
        doc.status = "Chờ gửi"
        doc.payload = _j(p)
        doc.save(ignore_permissions=True)
        frappe.db.commit()
    if "WMS-0006" in names:
        api(
            KEEPER,
            WMS + "set_shipping",
            name=names["WMS-0006"],
            carrier="Viettel Post",
            tracking="VTP-2612-8841",
            fee=42000,
            fee_payer="Khách",
        )


def seed_kho_trip_wave() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "TRIP"}) == 0:
        t = api(
            KEEPER, WMS + "create_trip", driver="Nguyễn Văn Hùng", plate="51C-123.45"
        )
        jobs = [
            r.name
            for r in frappe.get_all(
                "Vita Inventory Op",
                filters={"op_type": "JOB"},
                fields=["name", "status", "payload"],
            )
            if r.status in ("Đang giao", "Đã soạn")
            and json.loads(r.payload).get("ship_method") == "Tự giao"
        ]
        if t:
            for n in jobs[:3]:
                api(KEEPER, WMS + "trip_add_job", trip=t["name"], job=n)
    if frappe.db.count("Vita Inventory Op", {"op_type": "WAVE"}) == 0:
        need = [
            r.name
            for r in frappe.get_all(
                "Vita Inventory Op",
                filters={"op_type": "JOB", "status": "Cần soạn"},
                fields=["name", "payload"],
            )
            if json.loads(r.payload).get("warehouse") == HCM
        ][:2]
        if need:
            w = api(KEEPER, WMS + "create_wave_jobs", warehouse=HCM, jobs=_j(need))
            if w:
                api(KEEPER, OPS + "advance_wave", name=w["name"], to="RELEASED")


def seed_kho_inbound_cash() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "INBOUND"}) == 0:
        api(
            KEEPER,
            WMS + "create_inbound",
            supplier="Công ty TNHH Thiết bị Y tế Á Châu",
            po="PO-2026-0412",
            warehouse=HCM,
            lines=_j(
                [
                    {
                        "item": "NVM-GT-NIT",
                        "ordered": 2000,
                        "tracking": "lot",
                        "needs_expiry": True,
                    },
                    {
                        "item": "NVM-NK-DT",
                        "ordered": 5,
                        "tracking": "serial",
                        "needs_expiry": False,
                        "catalog": [
                            "NK-DT-0001",
                            "NK-DT-0002",
                            "NK-DT-0003",
                            "NK-DT-0004",
                            "NK-DT-0005",
                        ],
                    },
                ]
            ),
        )
        api(
            "Administrator",  # Thủ kho HCM không thao tác kho Hà Nội (BRANCH_WAREHOUSE): quản trị lập phiếu cho kho HN
            WMS + "create_inbound",
            supplier="Medi Supply Co., Ltd",
            po="PO-2026-0418",
            warehouse=HN,
            lines=_j(
                [
                    {
                        "item": "NVM-KL-22G",
                        "ordered": 5000,
                        "tracking": "lot",
                        "needs_expiry": True,
                    },
                ]
            ),
        )
    if frappe.db.count("Vita Inventory Op", {"op_type": "HANDOVER"}) == 0:
        h = api(
            KEEPER,
            WMS + "create_handover",
            owner="Novamed",
            amount=2_000_000,
            receiver=ACC,
            note="Bàn giao tiền thu hộ tuần này",
        )
        if h:
            api("Administrator", WMS + "decide_handover", name=h["name"], accept=1)
        api(
            KEEPER,
            WMS + "create_handover",
            owner="Novamed",
            amount=500_000,
            receiver=ACC,
            note="Đợt 2, chờ kế toán xác nhận",
        )


def run_kho() -> None:
    for fn in (
        seed_kho_master,
        seed_kho_jobs,
        seed_kho_trip_wave,
        seed_kho_inbound_cash,
    ):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:
            REPORT["failed"].append(
                {"step": f"seed_B.{fn.__name__}", "error": f"{type(e).__name__}: {e}"}
            )


# ---------------------------------------------------------------- Thầu
TQ = M + "tender_moq.api.tower."
TK = M + "tender_kanban.api.package."


def seed_tender_contracts() -> None:
    if frappe.db.count("Vita Tender Annex") > 0:
        return
    names = frappe.get_all("Vita Tender", pluck="name", order_by="creation asc")
    if names:
        api(
            SMGR,
            TQ + "add_annex",
            tender=names[0],
            annex_no="PL-01/2026",
            delta_qty=2000,
            note="Bổ sung 2.000 sản phẩm theo nhu cầu quý IV",
            signed_on=_iso(TODAY - dt.timedelta(days=12)),
        )
        api(
            SMGR,
            TQ + "add_annex",
            tender=names[0],
            annex_no="PL-02/2026",
            delta_qty=-500,
            note="Giảm 500 do bệnh viện điều chỉnh kế hoạch",
            signed_on=_iso(TODAY - dt.timedelta(days=3)),
        )
    if len(names) > 1:
        api(
            SMGR,
            TQ + "add_annex",
            tender=names[1],
            annex_no="PL-01/2026",
            delta_qty=1000,
            note="Gia hạn số lượng thêm 1.000",
        )
    for n in names:  # gọi thêm để thanh dung sai có màu khác nhau
        api(
            SMGR,
            M + "tender_moq.api.tender_moq.create_call_off",
            tender=n,
            qty=1500,
            delivery_date=_iso(TODAY + dt.timedelta(days=6)),
        )


def seed_tender_minmax() -> None:
    if frappe.db.count("Vita Replenish Rule") > 0:
        return
    rules = (
        ("NVM-QT-GLU", HCM, "MTS_MIN_MAX", 1500, 6000, 25, 30, 7, 4, 5, 45),
        ("NVM-GT-NIT", HCM, "MTS_MIN_MAX", 3000, 9000, 20, 28, 6, 4, 5, 70),
        ("NVM-KT-4L", HCM, "MTS_MIN_MAX", 800, 3000, 15, 25, 5, 3, 4, 90),
        ("NVM-NK-DT", HN, "MTS_MIN_MAX", 50, 300, 30, 35, 8, 5, 5, 20),
        ("NVM-SK-500", HN, "MTO_TENDER", 0, 0, 20, 30, 7, 4, 5, 40),
    )
    for item, wh, st, lv, mx, prod, sea, air, qc, buf, days in rules:
        api(
            SMGR,
            TQ + "save_rule",
            item=item,
            warehouse=wh,
            strategy=st,
            reorder_level=lv,
            max_qty=mx,
            lead_production=prod,
            lead_transit_sea=sea,
            lead_transit_air=air,
            lead_customs_qc=qc,
            lead_buffer=buf,
            required_date=_iso(TODAY + dt.timedelta(days=days)),
        )


def seed_tender_pools() -> None:
    if frappe.db.count("Vita Pool Line") > 0:
        return
    pools = frappe.get_all(
        "Vita Purchase Pool", fields=["name", "pool_type"], order_by="creation asc"
    )
    plan = {
        "INTERNAL": [
            (
                "Kho Tổng HCM",
                "INTERNAL_DEMAND",
                "CONFIRMED",
                "NVM-GT-NIT",
                2500,
                120_000_000,
                900,
                4.2,
            ),
            (
                "Kho Hà Nội",
                "INTERNAL_DEMAND",
                "CONFIRMED",
                "NVM-GT-NIT",
                1500,
                70_000_000,
                540,
                2.6,
            ),
            (
                "Dự phòng Q1/2027",
                "INTERNAL_PROACTIVE",
                "PROPOSED",
                "NVM-KT-4L",
                800,
                40_000_000,
                300,
                1.4,
            ),
        ],
        "CO_PURCHASE": [
            (
                "Novamed (nội bộ)",
                "INTERNAL_DEMAND",
                "CONFIRMED",
                "NVM-KL-22G",
                9000,
                210_000_000,
                700,
                6.1,
            ),
            (
                "Nhà thuốc Long Châu",
                "EXTERNAL_PARTNER",
                "DEPOSITED",
                "NVM-KL-22G",
                6000,
                140_000_000,
                450,
                4.0,
            ),
            (
                "Phòng khám An Sinh",
                "EXTERNAL_PARTNER",
                "CONFIRMED",
                "NVM-KL-22G",
                3000,
                70_000_000,
                230,
                2.1,
            ),
            (
                "BV Quận 2",
                "EXTERNAL_PARTNER",
                "PROPOSED",
                "NVM-KL-22G",
                2500,
                60_000_000,
                190,
                1.7,
            ),
        ],
    }
    for p in pools:
        lines = [
            {
                "participant": w,
                "participant_type": t,
                "commitment_status": c,
                "item": i,
                "qty": q,
                "fob_value": v,
                "weight_kg": kg,
                "volume_cbm": cb,
            }
            for w, t, c, i, q, v, kg, cb in plan.get(p.pool_type, [])
        ]
        if lines:
            api(SMGR, TQ + "save_pool_lines", pool=p.name, lines=_j(lines))
    co = [p.name for p in pools if p.pool_type == "CO_PURCHASE"]
    if co:
        for typ, amt, method in (
            ("Cước vận chuyển quốc tế", 48_500_001, "WEIGHT"),
            ("Thuế nhập khẩu", 31_333_333, "FOB_VALUE"),
            ("Phí lưu kho cảng", 9_999_999, "CBM"),
        ):
            api(
                SMGR,
                TQ + "post_landed_cost",
                pool=co[0],
                cost_type=typ,
                amount=amt,
                method=method,
            )


def seed_tender_packages() -> None:
    pk = frappe.get_all("Vita Tender Package", pluck="name", order_by="creation asc")
    if not pk or frappe.db.count("Vita Tender Package Watcher") > 0:
        return
    api(
        SMGR,
        TK + "create_package",
        fields=_j(
            {
                "tender_name": "Gói 21: Bông băng gạc 2027",
                "customer": "Bệnh viện Từ Dũ",
                "bid_value": "2300000000",
                "guarantee_amount": "23000000",
                "bid_close": _iso(TODAY + dt.timedelta(days=18)),
                "guarantee_bank": "BIDV",
                "notice_no": "TB-7731",
            }
        ),
    )
    api(
        SMGR,
        TK + "set_people",
        name=pk[0],
        phu_trach=SMGR,
        handler=TENDER,
        watchers=_j([CEO, SALES, HR]),
    )
    api(
        SMGR,
        TK + "set_people",
        name=pk[1],
        phu_trach=SMGR,
        handler=TENDER,
        watchers=_j([CEO, SALES]),
    )
    tpl = api(SMGR, TK + "task_templates", name=pk[0]) or []
    if tpl:
        rows = [
            {
                "title": t["title"],
                "assignee": [SALES, HR, TENDER][i % 3],
                "due_date": t["due_date"],
            }
            for i, t in enumerate(tpl[:3])
        ]
        api(SMGR, TK + "create_tasks", name=pk[0], rows=_j(rows))


def run_tender() -> None:
    for fn in (
        seed_tender_contracts,
        seed_tender_minmax,
        seed_tender_pools,
        seed_tender_packages,
    ):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:
            REPORT["failed"].append(
                {"step": f"seed_B.{fn.__name__}", "error": f"{type(e).__name__}: {e}"}
            )


# ---------------------------------------------------------------- Việc
PJ = M + "projects.api.tasks."
PR = M + "projects.api.projects."
_PDF = "JVBERi0xLjQKJSBWSVRBIHNlZWQKJSVFT0YK"  # tệp PDF mẫu nhỏ (base64)


def _comment_thread(n: str, who: str, assignee: str) -> None:
    api(
        assignee,
        PJ + "add_comment",
        name=n,
        text="Đã có giá sơ bộ từ Á Châu, em gửi anh duyệt biên.",
    )
    c = api(who, PJ + "add_comment", name=n, text="Ok, nhớ kèm điều kiện thanh toán.")
    if c:
        api(
            who,
            PJ + "edit_comment",
            comment=c["name"],
            text="Ok, nhớ kèm điều kiện thanh toán 30 ngày.",
        )
    api(assignee, PJ + "move_task", name=n, target="dang_lam")
    api(
        assignee,
        PJ + "need_support",
        name=n,
        needed=1,
        note="Cần kế toán xác nhận giá vốn",
    )


def seed_viec_tasks() -> None:
    if frappe.db.count("Vita Work Item", {"title": "Chốt báo giá gói thầu Từ Dũ"}) > 0:
        return
    specs = (
        (
            SMGR,
            "Chốt báo giá gói thầu Từ Dũ",
            SALES,
            [HR],
            [CEO],
            2,
            ["Lấy giá nhà cung cấp", "Duyệt biên lợi nhuận", "Gửi báo giá"],
        ),
        (
            SMGR,
            "Đối chiếu công nợ khách Tâm Anh",
            HR,
            [],
            [SMGR],
            -3,
            ["Xuất sao kê", "Gọi khách xác nhận"],
        ),
        (CEO, "Duyệt kế hoạch mua hàng Q1/2027", SMGR, [TENDER], [], 6, []),
        (
            SALES,
            "Chuẩn bị mẫu thử cho Long Châu",
            TENDER,
            [],
            [SMGR],
            0,
            ["Chọn lô", "Đóng gói mẫu"],
        ),
        (SMGR, "Cập nhật hợp đồng khung Chợ Rẫy", TENDER, [SALES], [], 12, []),
        (SMGR, "Họp nhà cung cấp Á Châu", SMGR, [], [], 1, ["Chuẩn bị tài liệu"]),
        (SALES, "Gọi lại khách Nhi Đồng 1", SALES, [], [], None, []),
    )
    for who, title, assignee, co, watch, days, cl in specs:
        files = (
            [
                {
                    "file_name": "ke-hoach.pdf",
                    "content_type": "application/pdf",
                    "content_b64": _PDF,
                }
            ]
            if days == 2
            else []
        )
        r = api(
            who,
            PJ + "create_task",
            title=title,
            assignee=assignee,
            co_workers=_j(co),
            watchers=_j(watch),
            due_date=_iso(TODAY + dt.timedelta(days=days)) if days is not None else "",
            start_date=_iso(TODAY - dt.timedelta(days=4)),
            description="Việc mẫu: có người làm chính, người hỗ trợ và người theo dõi.",
            checklist=_j(cl),
            attachments=_j(files),
        )
        if not r:
            continue
        n = r["name"]
        if title.startswith("Chốt báo giá"):
            _comment_thread(n, who, assignee)
        elif title.startswith("Đối chiếu"):
            api(assignee, PJ + "move_task", name=n, target="dang_lam")
            api(
                assignee,
                PJ + "set_late_reason",
                name=n,
                reason="Chờ khách gửi sao kê đối chiếu",
            )
            api(
                assignee,
                PJ + "request_extension",
                name=n,
                new_due=_iso(TODAY + dt.timedelta(days=2)),
                reason="Khách hẹn gửi sao kê chiều mai",
            )
        elif title.startswith("Chuẩn bị mẫu"):
            api(assignee, PJ + "move_task", name=n, target="dang_lam")
            api(
                assignee,
                PJ + "record_result",
                name=n,
                result="Đã chọn lô GT-2601, đóng gói 20 mẫu",
            )
            api(assignee, PJ + "move_task", name=n, target="xong")
        elif title.startswith("Họp nhà cung cấp"):
            api(who, PJ + "move_task", name=n, target="dang_lam")
            api(who, PJ + "move_task", name=n, target="xong")
    api(
        TENDER,
        PJ + "create_task",
        title="Soát hồ sơ năng lực gói thầu mới",
        assignee=TENDER,
        co_workers=_j([SALES]),
        due_date=_iso(TODAY + dt.timedelta(days=4)),
    )


def seed_viec_recurring() -> None:
    if frappe.db.count("Vita Recurring Task") > 0:
        return
    for who, title, freq, wd, md, cl in (
        (
            SMGR,
            "Báo cáo doanh số tuần",
            "WEEKLY",
            "0",
            0,
            ["Chốt số liệu", "Gửi ban giám đốc"],
        ),
        (SALES, "Kiểm tồn cuối ngày", "DAILY", "", 0, ["Đếm lô cận date", "Ghi sổ"]),
        (HR, "Chốt sổ quỹ đầu tháng", "MONTHLY", "", 1, ["Đối chiếu ngân hàng"]),
    ):
        api(
            who,
            PJ + "save_recurring",
            title=title,
            frequency=freq,
            assignee=who,
            weekdays=wd,
            month_day=md,
            checklist=_j(cl),
        )
    from vita_erp.modules.projects.services import task_service

    frappe.set_user("Administrator")
    task_service.run_recurring(TODAY)
    task_service.send_daily_digest(TODAY)
    frappe.db.commit()


def run_viec() -> None:
    for fn in (seed_viec_tasks, seed_viec_recurring):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:
            REPORT["failed"].append(
                {"step": f"seed_B.{fn.__name__}", "error": f"{type(e).__name__}: {e}"}
            )


def run_B() -> None:
    for fn in (run_kho, run_tender, run_viec):
        fn()
