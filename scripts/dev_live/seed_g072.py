"""Seed G072: Control Tower, Hợp đồng thầu, Đơn gọi hàng, Bổ sung hàng, Gom hàng MOQ.

Dữ liệu dựng bằng API whitelisted thật dưới đúng người dùng (RBAC thật); danh mục/lịch sử chèn trực tiếp.
Idempotent: đã có hợp đồng mã `G072-` thì bỏ qua.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

from .seed import REPORT, api
from .seed_modules import CEO, KEEPER, SMGR, TODAY, M, _iso
from .shim import frappe

TQ = M + "tender_moq.api.tower."
TM = M + "tender_moq.api.tender_moq."
CT = M + "tender_moq.api.control."
RP = M + "tender_moq.api.replenish."
HB = M + "tender_moq.api.hub."
MARK = "G072-"


def _ins(doctype: str, **f: Any) -> Any:
    doc = frappe.get_doc({"doctype": doctype, **f})
    doc.insert(ignore_permissions=True)
    return doc


def _d(days: int) -> str:
    return _iso(TODAY + dt.timedelta(days=days)) or ""


def _dt(hours: int) -> str:
    return (dt.datetime.now() + dt.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")


CONTRACTS = (
    # (mã, tên, bệnh viện, số HĐ, bắt đầu, kết thúc, giá trị, dung sai %, tháng tối thiểu, tỷ lệ, đủ CO/CQ, SLA ngày, [(item, SL, đơn giá)])
    (
        "A", "Gói thầu VTYT 2026 - BV Chợ Rẫy", "Bệnh viện Chợ Rẫy", "215/2026/HĐ-BVCR", -150, 95, 4_800_000_000, 10, 6, 0.4, False, 5,
        [("NVM-GT-NIT", 15000, 4200), ("NVM-KT-4L", 4000, 38000), ("NVM-QT-GLU", 6000, 52000)],
    ),
    (
        "B", "Gói thầu thiết bị tiêu hao - BV Nhi Đồng 1", "Bệnh viện Nhi Đồng 1", "087/2026/HĐ-NĐ1", -60, 40, 1_950_000_000, 5, 9, 0, True, 7,
        [("NVM-KL-22G", 8000, 21000), ("NVM-BG-VT", 3000, 9500)],
    ),
    (
        "C", "Gói thầu XN - BV Hoàn Mỹ", "Bệnh viện Hoàn Mỹ", "331/2025/HĐ-HM", -220, 200, 1_120_000_000, 8, 8, 0.5, False, 7,
        [("NVM-SK-500", 3000, 61000), ("NVM-NK-DT", 600, 250000)],
    ),
)  # fmt: skip

# lịch sử gọi hàng theo tuần (tuần trước, SL) để màn Bổ sung có dữ liệu thống kê gợi ý Min/Max
HISTORY = {
    "NVM-GT-NIT": ("A", [620, 540, 710, 480, 650, 590, 760, 520, 600, 680, 560]),
    "NVM-KT-4L": ("A", [150, 90, 210, 130, 170, 60, 190, 140]),
    "NVM-QT-GLU": ("A", [200, 0, 350, 150, 280, 90, 330, 210]),
    "NVM-KL-22G": ("B", [500, 650, 420, 580, 530]),
}


def seed_contracts() -> None:
    if frappe.db.exists("Vita Tender", {"bid_decision_no": ["like", f"{MARK}%"]}):
        return
    for (
        code,
        name,
        hospital,
        no,
        start,
        end,
        value,
        tol,
        months,
        ratio,
        full,
        sla,
        items,
    ) in CONTRACTS:
        won = sum(q for _, q, _ in items)
        t = _ins("Vita Tender", tender_name=name, customer=hospital, contract_no=no, bid_decision_no=f"{MARK}QĐ-{code}", tender_type="FRAMEWORK",
                 start_date=TODAY + dt.timedelta(days=start), end_date=TODAY + dt.timedelta(days=end), contract_value=value, won_qty=won, amended_delta=0,
                 tolerance_percent=tol, called_qty=0, status="Active", min_shelf_life_months=months, min_shelf_life_ratio=ratio,
                 require_full_compliance=1 if full else 0, delivery_sla_days=sla, department="Kinh doanh", branch="HCM")  # fmt: skip
        for item, qty, price in items:
            _ins(
                "Vita Tender Item",
                tender=t.name,
                item=item,
                qty=qty,
                unit_price=price,
                category="CONSUMABLE",
                department="Kinh doanh",
                branch="HCM",
            )
        docs = (
            ("BID_DECISION", f"Quyết định phê duyệt kết quả lựa chọn nhà thầu - {hospital}", f"{MARK}QĐ-{code}", start - 10, None, "VERIFIED"),
            ("CONTRACT", f"Hợp đồng {no}", no, start, end, "VERIFIED"),
            ("AUTHORIZATION", "Giấy uỷ quyền của nhà sản xuất (LOA)", f"LOA-{code}-2026", start - 30, end + 30, "VERIFIED" if code != "B" else "PENDING"),
            ("REGISTRATION", "Số đăng ký lưu hành thiết bị y tế", f"SĐK-{code}-0{random.Random(code).randint(10, 99)}", start - 365, 20 if code == "A" else end + 200, "VERIFIED"),
            ("GUARANTEE", "Bảo lãnh thực hiện hợp đồng - Vietcombank", f"BL-{code}-{abs(start)}", start, 25 if code == "B" else end + 30, "VERIFIED"),
        )  # fmt: skip
        for typ, title, ref, issued, expires, st in docs:
            _ins("Vita Tender Document", tender=t.name, doc_type=typ, title=title, ref_no=ref, issued_on=TODAY + dt.timedelta(days=issued),
                 expires_on=(TODAY + dt.timedelta(days=expires)) if expires is not None else None, status=st, department="Kinh doanh", branch="HCM")  # fmt: skip


def seed_stock_balance() -> None:
    """Dữ liệu nền cũ có lô bị giữ chỗ vượt tồn (chuyến đã xuất nhưng giữ chỗ chưa tất toán): bù nhập kho để bất biến reserved <= on_hand đúng."""
    from vita_erp.modules.tender_moq.services import stock_service as st

    if not frappe.db.exists(
        "Batch", "GT-2611"
    ):  # lô nhập bổ sung để còn tồn đạt chuẩn sau khi giữ chỗ cho các đơn gọi
        _ins("Batch", batch_id="GT-2611", item="NVM-GT-NIT", expiry_date=TODAY + dt.timedelta(days=640), manufacturing_date=TODAY - dt.timedelta(days=60),
             custom_co_status="VERIFIED", custom_cq_status="VERIFIED", custom_registration_number="REG-GT-2611")  # fmt: skip
        _ins("Stock Ledger Entry", item_code="NVM-GT-NIT", warehouse="Kho Tổng HCM", batch_no="GT-2611", actual_qty=2500, is_cancelled=0,
             posting_date=TODAY - dt.timedelta(days=5), voucher_type="Stock Entry", voucher_no="STE-GT-2611", docstatus=1)  # fmt: skip
    items = sorted(
        {c[-1][i][0] for c in CONTRACTS for i in range(len(c[-1]))} | {"NVM-BT-5ML"}
    )
    for item in items:
        on_hand, held = st._on_hand(item), st._reserved(item, lock=False)  # pyright: ignore[reportPrivateUsage]
        for key, qty in held.items():
            gap = qty - on_hand.get(key, 0)
            if gap <= 0 or "|" not in key:
                continue
            batch, wh = key.split("|", 1)
            if frappe.db.exists(
                "Stock Ledger Entry", {"voucher_no": f"STE-G072-FIX-{batch}"}
            ):
                continue
            _ins("Stock Ledger Entry", item_code=item, warehouse=wh, batch_no=batch, actual_qty=float(gap), is_cancelled=0,
                 posting_date=TODAY - dt.timedelta(days=2), voucher_type="Stock Entry", voucher_no=f"STE-G072-FIX-{batch}", docstatus=1)  # fmt: skip


def _tender(code: str) -> str:
    return str(
        frappe.db.get_value(
            "Vita Tender", {"bid_decision_no": f"{MARK}QĐ-{code}"}, "name"
        )
    )


def seed_history() -> None:
    if frappe.db.exists(
        "Vita Tender Call Off", {"hospital_doc_ref": ["like", f"{MARK}LS%"]}
    ):
        return
    for item, (code, series) in HISTORY.items():
        tender = _tender(code)
        for i, qty in enumerate(series, 1):
            if qty <= 0:
                continue
            delivered = TODAY - dt.timedelta(days=7 * i - 2)
            co = _ins("Vita Tender Call Off", tender=tender, qty=qty, delivery_date=delivered, status="Closed", allocation_status="COMPLETED",
                      hospital_doc_ref=f"{MARK}LS-{item[-4:]}-{i:02d}", received_on=delivered - dt.timedelta(days=9), department="Kinh doanh", branch="HCM")  # fmt: skip
            _ins(
                "Vita Call Off Line",
                call_off=co.name,
                item=item,
                qty=qty,
                allocated_qty=qty,
                shortage_qty=0,
                branch_color="GREEN",
                department="Kinh doanh",
                branch="HCM",
            )
            called = float(
                frappe.db.get_value("Vita Tender", tender, "called_qty") or 0
            )
            frappe.db.set_value("Vita Tender", tender, "called_qty", called + qty)


def seed_rules() -> None:
    rules = (
        # item, kho, chiến lược, min, max, SX, biển, bay, QC, đệm, ngày cần, MOQ, NCC
        ("NVM-GT-NIT", "Kho Tổng HCM", "MTS_MIN_MAX", 6500, 12000, 20, 28, 6, 4, 5, 70, 5000, "Hynozen Manufacturing"),
        ("NVM-KT-4L", "Kho Tổng HCM", "MTS_MIN_MAX", 800, 3000, 15, 25, 5, 3, 4, 90, 2000, "Hynozen Manufacturing"),
        ("NVM-QT-GLU", "Kho Tổng HCM", "MTS_MIN_MAX", 2500, 6000, 25, 30, 7, 4, 5, 45, 3000, "Medi Supply Co., Ltd"),
        ("NVM-KL-22G", "Kho Hà Nội", "MTS_MIN_MAX", 2500, 8000, 18, 26, 6, 4, 4, 35, 4000, "Novamed Import"),
        ("NVM-NK-DT", "Kho Hà Nội", "MTO_TENDER", 0, 0, 30, 35, 8, 5, 5, 20, 100, "Medi Supply Co., Ltd"),
    )  # fmt: skip
    for item, wh, st, lv, mx, prod, sea, air, qc, buf, days, moq, sup in rules:
        api(SMGR, TQ + "save_rule", item=item, warehouse=wh, strategy=st, reorder_level=lv, max_qty=mx, lead_production=prod, lead_transit_sea=sea,
            lead_transit_air=air, lead_customs_qc=qc, lead_buffer=buf, required_date=_d(days), moq_qty=moq, supplier=sup, service_level_z=1.65)  # fmt: skip


LINES_A = (
    ("A", 9, "CV-1204/BVCR-VT", [("NVM-GT-NIT", 3000), ("NVM-KT-4L", 1500)], "Công văn số 1204/BVCR-VT: đề nghị công ty cung cấp 3.000 găng tay nitrile và 1.500 kim 4L đợt 3 theo hợp đồng 215/2026/HĐ-BVCR."),
    ("A", 14, "CV-1233/BVCR-VT", [("NVM-GT-NIT", 4000), ("NVM-QT-GLU", 1500)], "Công văn số 1233/BVCR-VT: bổ sung 4.000 găng tay nitrile và 1.500 que thử đường huyết, giao trước ngày yêu cầu."),
    ("B", 20, "CV-0456/NĐ1-KD", [("NVM-KL-22G", 2000), ("NVM-BG-VT", 1000)], "Công văn số 0456/NĐ1-KD: cung cấp 2.000 kim luồn 22G và 1.000 bông gạc."),
    ("C", 30, "CV-0098/HM-DT", [("NVM-SK-500", 400), ("NVM-NK-DT", 100)], "Công văn 0098/HM-DT: gọi hàng định kỳ tháng tới."),
    ("A", 3, "CV-1250/BVCR-VT", [("NVM-KT-4L", 500)], "Công văn 1250/BVCR-VT: giao gấp 500 kim 4L."),
)  # fmt: skip


def seed_call_offs() -> None:
    if frappe.db.exists(
        "Vita Tender Call Off", {"hospital_doc_ref": ["like", f"{MARK}CV%"]}
    ):
        return
    made: list[str] = []
    for code, days, ref, lines, text in LINES_A:
        r = api(SMGR, TM + "create_call_off", tender=_tender(code), delivery_date=_d(days), hospital_doc_ref=f"{MARK}{ref}", dispatch_text=text,
                lines=json.dumps([{"item": i, "qty": q} for i, q in lines]))  # fmt: skip
        made.append(str(r["name"]) if r else "")
    for name in made[:3]:  # 3 đơn đầu giữ chỗ; 2 đơn cuối để chờ xử lý
        if name:
            api(SMGR, CT + "confirm_allocation", call_off=name)


def seed_legacy_lines() -> None:
    """Hợp đồng/đơn gọi từ seed cũ (không có số HĐ, danh mục, dòng hàng): bổ sung để đủ dữ liệu cho các màn mới."""
    plan = (
        ("NVM-KT-4L", "118/2026/HĐ-BVTA", 38000),
        ("NVM-BT-5ML", "044/2026/HĐ-NĐ2", 3200),
    )
    names = [
        n
        for n in frappe.get_all("Vita Tender", pluck="name", order_by="creation asc")
        if not frappe.db.get_value("Vita Tender", n, "bid_decision_no")
    ]
    for (item, no, price), tender in zip(plan, names[:2], strict=False):
        t = frappe.get_doc("Vita Tender", tender)
        if not t.contract_no:
            frappe.db.set_value("Vita Tender", tender, {"contract_no": no, "tender_type": "FRAMEWORK", "start_date": TODAY - dt.timedelta(days=90), "end_date": TODAY + dt.timedelta(days=270), "contract_value": float(t.won_qty) * price, "min_shelf_life_months": 6, "delivery_sla_days": 7})  # fmt: skip
        if not frappe.db.count("Vita Tender Item", {"tender": tender}):
            _ins(
                "Vita Tender Item",
                tender=tender,
                item=item,
                qty=t.won_qty,
                unit_price=price,
                category="CONSUMABLE",
                department=t.department,
                branch=t.branch,
            )
        for co in frappe.get_all(
            "Vita Tender Call Off",
            filters={"tender": tender, "status": "Open"},
            fields=["name", "qty"],
        ):
            if not frappe.db.count("Vita Call Off Line", {"call_off": co.name}):
                api(
                    SMGR,
                    CT + "replace_lines",
                    call_off=co.name,
                    lines=json.dumps([{"item": item, "qty": co.qty}]),
                )


def seed_legacy_pools() -> None:
    """Rổ từ seed cũ chưa có tên/mặt hàng/hạn: bổ sung để thẻ rổ hiển thị đầy đủ."""
    for n, p in enumerate(
        frappe.get_all(
            "Vita Purchase Pool",
            fields=["name", "title", "pool_type", "importer_entity_name"],
            order_by="creation asc",
        )
    ):
        if p.title:
            continue
        first = frappe.get_all(
            "Vita Pool Line",
            filters={"pool": p.name},
            fields=["item", "qty", "fob_value"],
            limit_page_length=1,
        )
        item = first[0].item if first and first[0].item else ""
        label = "mua chung" if p.pool_type == "CO_PURCHASE" else "nội bộ"
        frappe.db.set_value("Vita Purchase Pool", p.name, {"title": f"Rổ {label} {item}".strip(), "supplier": p.importer_entity_name, "item": item, "shipping_mode": "SEA", "deadline_to_order": dt.datetime.now() + dt.timedelta(days=11 + 5 * n), "monthly_demand_qty": 2500, "shelf_life_months": 24})  # fmt: skip


def seed_demands() -> None:
    if frappe.db.exists("Vita Demand Request", {"source": "MIN_MAX_TRIGGER"}):
        return
    api(SMGR, RP + "run_auto_reorder")
    for d in frappe.get_all(
        "Vita Demand Request",
        fields=["name"],
        filters={"status": "OPEN"},
        order_by="creation asc",
    ):
        api(
            KEEPER, RP + "verify_stock", demand=d.name, quiet=True
        )  # nhu cầu ngoài kho của Thủ kho: giữ nguyên chờ xác nhận
    queue = api(SMGR, RP + "demand_queue") or {"rows": []}
    done: set[str] = set()
    methods = {
        "SUBMIT_AIR": "submit_air",
        "CREATE_PO": "create_po",
        "ADD_TO_POOL": "add_to_pool",
    }
    for row in queue["rows"]:
        pick = next(
            (
                a["key"]
                for a in row["actions"]
                if a["allowed"] and a["key"] in methods and a["key"] not in done
            ),
            None,
        )
        if pick and row["status"] == "VERIFIED":
            api(SMGR, RP + methods[pick], demand=row["name"])
            done.add(pick)


def _pool(**kw: Any) -> str:
    r = api(SMGR, HB + "create_pool", **kw)
    return str(r["name"]) if r else ""


def _lines(
    pool: str, rows: list[tuple[str, str, str, str, int, int, float, float]]
) -> None:
    api(SMGR, TQ + "save_pool_lines", pool=pool, lines=json.dumps([{"participant": p, "participant_type": t, "commitment_status": s, "item": i, "qty": q, "fob_value": v, "weight_kg": w, "volume_cbm": cb} for p, t, s, i, q, v, w, cb in rows]))  # fmt: skip


def seed_pools() -> None:
    if frappe.db.exists("Vita Purchase Pool", {"title": ["like", "Rổ G072%"]}):
        return
    p1 = _pool(title="Rổ G072 - Găng tay nitrile Q1/2027", pool_type="INTERNAL", supplier="Hynozen Manufacturing", item="NVM-GT-NIT", shipping_mode="SEA",
               importer_entity_name="Novamed Import", deadline=_dt(40), moq_qty=5000, mov_amount=200_000_000, monthly_demand_qty=2600, shelf_life_months=24, unit_fob_price=4200)  # fmt: skip
    _lines(p1, [("Kho Tổng HCM", "INTERNAL_DEMAND", "CONFIRMED", "NVM-GT-NIT", 2500, 105_000_000, 900, 4.2), ("Kho Hà Nội", "INTERNAL_DEMAND", "CONFIRMED", "NVM-GT-NIT", 1500, 63_000_000, 540, 2.6), ("Dự phòng Q1/2027", "INTERNAL_PROACTIVE", "PROPOSED", "NVM-GT-NIT", 800, 33_600_000, 300, 1.4)])  # fmt: skip
    p2 = _pool(title="Rổ G072 - Kim luồn 22G mua chung", pool_type="CO_PURCHASE", supplier="Novamed Import", item="NVM-KL-22G", shipping_mode="SEA",
               importer_entity_name="Medi Supply Co., Ltd", loa_holder_ref="LOA-MS-2026-018", deadline=_dt(150), moq_qty=20000, mov_amount=420_000_000, monthly_demand_qty=3500, shelf_life_months=18, unit_fob_price=21000)  # fmt: skip
    _lines(p2, [("Novamed (nội bộ)", "INTERNAL_DEMAND", "CONFIRMED", "NVM-KL-22G", 9000, 189_000_000, 700, 6.1), ("Nhà thuốc Long Châu", "EXTERNAL_PARTNER", "DEPOSITED", "NVM-KL-22G", 6000, 126_000_000, 450, 4.0), ("Phòng khám An Sinh", "EXTERNAL_PARTNER", "PROPOSED", "NVM-KL-22G", 3000, 63_000_000, 220, 2.1)])  # fmt: skip
    p3 = _pool(title="Rổ G072 - Bơm tiêm 5ml đủ MOQ", pool_type="INTERNAL", supplier="Novamed Import", item="NVM-BT-5ML", shipping_mode="SEA",
               importer_entity_name="Novamed Import", deadline=_dt(9 * 24), moq_qty=30000, mov_amount=150_000_000, monthly_demand_qty=9000, shelf_life_months=36, unit_fob_price=3200)  # fmt: skip
    _lines(p3, [("Kho Tổng HCM", "INTERNAL_DEMAND", "CONFIRMED", "NVM-BT-5ML", 20000, 64_000_000, 800, 5.0), ("Kho Hà Nội", "INTERNAL_DEMAND", "CONFIRMED", "NVM-BT-5ML", 14000, 44_800_000, 560, 3.6)])  # fmt: skip
    p4 = _pool(title="Rổ G072 - Nhiệt kế điện tử (đã phát PO)", pool_type="INTERNAL", supplier="Medi Supply Co., Ltd", item="NVM-NK-DT", shipping_mode="AIR",
               importer_entity_name="Medi Supply Co., Ltd", deadline=_dt(-30), moq_qty=400, mov_amount=90_000_000, monthly_demand_qty=120, shelf_life_months=48, unit_fob_price=250000)  # fmt: skip
    _lines(p4, [("Kho Hà Nội", "INTERNAL_DEMAND", "CONFIRMED", "NVM-NK-DT", 250, 62_500_000, 40, 0.6), ("Kho Tổng HCM", "INTERNAL_DEMAND", "CONFIRMED", "NVM-NK-DT", 200, 50_000_000, 32, 0.5)])  # fmt: skip
    api(
        SMGR,
        TQ + "post_landed_cost",
        pool=p4,
        cost_type="Cước hàng không",
        amount=18_500_000,
        method="WEIGHT",
    )
    api(
        SMGR,
        TQ + "post_landed_cost",
        pool=p4,
        cost_type="Thuế nhập khẩu",
        amount=6_400_001,
        method="FOB_VALUE",
    )
    api(SMGR, HB + "lock_and_create_po", pool=p4)
    p5 = _pool(title="Rổ G072 - Que thử (chờ duyệt ngoại lệ)", pool_type="INTERNAL", supplier="Medi Supply Co., Ltd", item="NVM-QT-GLU", shipping_mode="SEA",
               importer_entity_name="Medi Supply Co., Ltd", deadline=_dt(26 * 24), moq_qty=10000, mov_amount=100_000_000, monthly_demand_qty=1400, shelf_life_months=20, unit_fob_price=52000)  # fmt: skip
    _lines(
        p5,
        [
            (
                "Kho Tổng HCM",
                "INTERNAL_DEMAND",
                "CONFIRMED",
                "NVM-QT-GLU",
                6500,
                338_000_000,
                300,
                2.0,
            )
        ],
    )
    api(SMGR, HB + "request_exception", pool=p5)
    _ = CEO  # CEO duyệt ngoại lệ trong kiểm thử trực tiếp


def seed_delivery_debt() -> None:
    if frappe.db.exists("Vita Tender Delivery", {"invoice_no": ["like", f"{MARK}%"]}):
        return
    cos = frappe.get_all(
        "Vita Tender Call Off",
        filters={"hospital_doc_ref": ["like", f"{MARK}CV%"], "status": "Open"},
        fields=["name", "tender", "qty"],
        order_by="creation asc",
    )
    if not cos:
        return
    first = cos[0]
    tender = first["tender"]
    api(
        SMGR,
        TQ + "add_annex",
        tender=tender,
        annex_no=f"{MARK}PL-01/2026",
        delta_qty=1500,
        note="Bổ sung 1.500 theo nhu cầu quý IV",
        signed_on=_d(-20),
    )
    for ref, q, amt, inv, due, paid in (
        ("a", 1500, 6_300_000, f"{MARK}HD-0101", -35, 6_300_000),
        ("b", 1200, 5_040_000, f"{MARK}HD-0102", -8, 2_000_000),
        ("c", 900, 3_780_000, f"{MARK}HD-0103", 21, 0),
    ):
        r = api(
            SMGR,
            CT + "record_delivery",
            tender=tender,
            call_off=first["name"],
            qty=q,
            amount=amt,
            invoice_no=inv,
            due_date=_d(due),
            delivered_on=_d(due - 30),
        )
        if r and paid:
            api(SMGR, CT + "record_payment", delivery=r["name"], amount=paid)
        _ = ref


def run_g072() -> None:
    random.seed(72)
    for fn in (
        seed_stock_balance,
        seed_contracts,
        seed_history,
        seed_rules,
        seed_call_offs,
        seed_legacy_lines,
        seed_legacy_pools,
        seed_demands,
        seed_pools,
        seed_delivery_debt,
    ):
        frappe.set_user("Administrator")
        try:
            fn()
            frappe.db.commit()
        except Exception as e:  # noqa: BLE001
            frappe.db.rollback()
            REPORT["failed"].append(
                {
                    "step": f"g072.{fn.__name__}",
                    "error": f"{type(e).__name__}: {e}"[:300],
                }
            )
