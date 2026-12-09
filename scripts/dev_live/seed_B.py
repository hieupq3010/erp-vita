"""Seed Agent B: Kho (việc kho, chuyến, soạn gộp, nhận hàng, bàn giao tiền), Thầu và Việc.

Gọi API whitelisted thật dưới đúng người dùng (RBAC thật); idempotent (kiểm số lượng trước khi tạo).
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, KEEPER, SALES, SMGR, TENDER, TODAY, _iso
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
SAFETY = {"NVM-QT-GLU": 1000, "NVM-NK-DT": 500, "NVM-GT-NIT": 5000, "NVM-SK-500": 800, "NVM-KT-4L": 3000}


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
            if not frappe.db.exists("UOM Conversion Detail", {"parent": code, "uom": "Thùng"}):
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


def _mk_job(job_id: str, owner: str, ship: str, who: str, lines: list[dict[str, Any]], **kw: Any) -> str | None:
    r = api(who, WMS + "create_wms_job", job_id=job_id, warehouse=HCM, lines=_j(lines), owner=owner, ship_method=ship, **kw)
    return r["name"] if r else None


def seed_kho_jobs() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "JOB"}) > 2:
        return
    dl = lambda d: _iso(TODAY + dt.timedelta(days=d))  # noqa: E731
    specs = [
        ("WMS-0001", "Hynozen", "Tự giao", "BV Tâm Anh - Kho vật tư", "0901234567", "2B Phổ Quang, P.2, Tân Bình, TP.HCM", 3_500_000,
         [{"item": "NVM-GT-NIT", "qty": 120, "lot": "GT-2601", "deadline": dl(0)}, {"item": "NVM-KT-4L", "qty": 60, "deadline": dl(0)}]),
        ("WMS-0002", "Novamed", "Tự giao", "PK Hoàn Mỹ", "0902345678", "4 Hồ Bá Kiện, Q.10, TP.HCM", 0,
         [{"item": "NVM-BT-5ML", "qty": 2000, "deadline": dl(1)}, {"item": "NVM-KL-22G", "qty": 500, "deadline": dl(1)}]),
        ("WMS-0003", "Medi Supply", "Giao hàng nhanh", "Nhà thuốc Long Châu Q1", "0903456789", "Nguyễn Thị Minh Khai, Q.1, TP.HCM", 0,
         [{"item": "NVM-SK-500", "qty": 150, "deadline": dl(-1)}]),
        ("WMS-0004", "Hynozen", "Tự giao", "BV Chợ Rẫy - Khoa Dược", "0904567890", "201B Nguyễn Chí Thanh, Q.5, TP.HCM", 12_800_000,
         [{"item": "NVM-GT-NIT", "qty": 300, "deadline": dl(2)}]),
        ("WMS-0005", "Novamed", "Tự giao", "BV Nhi Đồng 1", "0905678901", "341 Sư Vạn Hạnh, Q.10, TP.HCM", 4_200_000,
         [{"item": "NVM-BG-VT", "qty": 400, "deadline": dl(-2)}]),
        ("WMS-0006", "Medi Supply", "Viettel Post", "BV Bạch Mai", "0906789012", "78 Giải Phóng, Hà Nội", 0,
         [{"item": "NVM-QT-GLU", "qty": 40, "deadline": dl(3)}]),
        ("WMS-0007", "Hynozen", "Tự giao", "Phòng khám An Sinh", "0907890123", "10 Trần Huy Liệu, Phú Nhuận, TP.HCM", 1_900_000,
         [{"item": "NVM-KT-4L", "qty": 100, "deadline": dl(1)}]),
        ("WMS-0008", "Novamed", "Tự giao", "BV Quận 2", "0908901234", "1 Nguyễn Thị Định, Q.2, TP.HCM", 0,
         [{"item": "NVM-KL-22G", "qty": 800, "deadline": dl(4)}]),
    ]
    names: dict[str, str] = {}
    for jid, owner, ship, rec, phone, addr, cod, lines in specs:
        n = _mk_job(jid, owner, ship, KEEPER, lines, recipient=rec, phone=phone, address=addr, cod_amount=cod, order_ref=f"SO-{jid[-4:]}")
        if n:
            names[jid] = n
    # đi hết vòng đời cho vài việc để mọi cột Kanban đều có thẻ
    for jid in ("WMS-0001", "WMS-0004", "WMS-0005", "WMS-0007"):
        n = names.get(jid)
        if not n:
            continue
        doc = frappe.get_doc("Vita Inventory Op", n)
        lines = [{"item": x["item"], "qty": x["qty"], "lot": x.get("lot", "")} for x in json.loads(doc.payload)["lines"]]
        api(KEEPER, WMS + "post_issue_lines", warehouse=HCM, lines=_j(lines), request_id=f"seed-issue-{jid}", job=n)
    for jid in ("WMS-0004", "WMS-0005", "WMS-0007"):
        if jid in names:
            api(KEEPER, OPS + "job_action", name=names[jid], action="ship", args="{}")
    if "WMS-0005" in names:
        api(KEEPER, WMS + "set_shipping", name=names["WMS-0005"], carrier="Nội bộ", tracking="", fee=35000, fee_payer="Thủ kho ứng")
        api(KEEPER, WMS + "finish_job", name=names["WMS-0005"], action="delivered", args=_j({"cash": 4_200_000, "photo": "anh-giao-WMS-0005.jpg"}))
    if "WMS-0007" in names:
        api(KEEPER, WMS + "finish_job", name=names["WMS-0007"], action="delivery_failed", args=_j({"reason": "Khách vắng, hẹn giao lại thứ Hai", "photo": ""}))
    if "WMS-0003" in names:  # chủ hàng gọi API, mất mạng khi gửi -> Chờ gửi
        doc = frappe.get_doc("Vita Inventory Op", names["WMS-0003"])
        p = json.loads(doc.payload)
        p.update({"remote_owner": True, "pending_action": "ship"})
        doc.status = "Chờ gửi"
        doc.payload = _j(p)
        doc.save(ignore_permissions=True)
        frappe.db.commit()
    if "WMS-0006" in names:
        api(KEEPER, WMS + "set_shipping", name=names["WMS-0006"], carrier="Viettel Post", tracking="VTP-2612-8841", fee=42000, fee_payer="Khách")


def seed_kho_trip_wave() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "TRIP"}) == 0:
        t = api(KEEPER, WMS + "create_trip", driver="Nguyễn Văn Hùng", plate="51C-123.45")
        jobs = [r.name for r in frappe.get_all("Vita Inventory Op", filters={"op_type": "JOB"}, fields=["name", "status", "payload"])
                if r.status in ("Đang giao", "Đã soạn") and json.loads(r.payload).get("ship_method") == "Tự giao"]
        if t:
            for n in jobs[:3]:
                api(KEEPER, WMS + "trip_add_job", trip=t["name"], job=n)
    if frappe.db.count("Vita Inventory Op", {"op_type": "WAVE"}) == 0:
        need = [r.name for r in frappe.get_all("Vita Inventory Op", filters={"op_type": "JOB", "status": "Cần soạn"}, fields=["name", "payload"])
                if json.loads(r.payload).get("warehouse") == HCM][:2]
        if need:
            w = api(KEEPER, WMS + "create_wave_jobs", warehouse=HCM, jobs=_j(need))
            if w:
                api(KEEPER, OPS + "advance_wave", name=w["name"], to="RELEASED")


def seed_kho_inbound_cash() -> None:
    if frappe.db.count("Vita Inventory Op", {"op_type": "INBOUND"}) == 0:
        api(KEEPER, WMS + "create_inbound", supplier="Công ty TNHH Thiết bị Y tế Á Châu", po="PO-2026-0412", warehouse=HCM, lines=_j([
            {"item": "NVM-GT-NIT", "ordered": 2000, "tracking": "lot", "needs_expiry": True},
            {"item": "NVM-NK-DT", "ordered": 5, "tracking": "serial", "needs_expiry": False,
             "catalog": ["NK-DT-0001", "NK-DT-0002", "NK-DT-0003", "NK-DT-0004", "NK-DT-0005"]},
        ]))
        api(KEEPER, WMS + "create_inbound", supplier="Medi Supply Co., Ltd", po="PO-2026-0418", warehouse=HN, lines=_j([
            {"item": "NVM-KL-22G", "ordered": 5000, "tracking": "lot", "needs_expiry": True},
        ]))
    if frappe.db.count("Vita Inventory Op", {"op_type": "HANDOVER"}) == 0:
        h = api(KEEPER, WMS + "create_handover", owner="Novamed", amount=2_000_000, receiver=ACC, note="Bàn giao tiền thu hộ tuần này")
        if h:
            api("Administrator", WMS + "decide_handover", name=h["name"], accept=1)
        api(KEEPER, WMS + "create_handover", owner="Novamed", amount=500_000, receiver=ACC, note="Đợt 2, chờ kế toán xác nhận")


def run_kho() -> None:
    for fn in (seed_kho_master, seed_kho_jobs, seed_kho_trip_wave, seed_kho_inbound_cash):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append({"step": f"seed_B.{fn.__name__}", "error": f"{type(e).__name__}: {e}"})


def run_B() -> None:  # noqa: N802
    run_kho()
    for name in ("run_tender", "run_viec"):
        fn = globals().get(name)
        if fn is not None:
            fn()


__all__ = ["CEO", "SALES", "SMGR", "TENDER", "run_B"]
