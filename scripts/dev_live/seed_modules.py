"""Seed nghiệp vụ từng module: ưu tiên gọi API/service thật dưới đúng người dùng (RBAC thật)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

from .seed import ITEMS, REPORT, api, email, step
from .shim import frappe

TODAY = dt.date.today()
M = "vita_erp.modules."
CEO, HR, SMGR, SALES, KEEPER, ACC, INTERN, TENDER = (
    email(t)
    for t in ("ceo", "hr", "sales.mgr", "sales", "keeper", "acc", "intern", "tender")
)
LOT_PLAN = [  # (item, lô, kho, SL, hạn dùng còn bao nhiêu ngày, CO, CQ)
    ("NVM-GT-NIT", "GT-2601", "Kho Tổng HCM", 4000, 420, "VERIFIED", "VERIFIED"),
    ("NVM-GT-NIT", "GT-2605", "Kho Tổng HCM", 2500, 760, "VERIFIED", "VERIFIED"),
    ("NVM-GT-NIT", "GT-2507", "Kho Tổng HCM", 800, 45, "VERIFIED", "VERIFIED"),
    ("NVM-KT-4L", "KT-2603", "Kho Tổng HCM", 6000, 540, "VERIFIED", "VERIFIED"),
    ("NVM-KT-4L", "KT-2604", "Kho Hà Nội", 1500, 600, "PENDING", "VERIFIED"),
    ("NVM-BT-5ML", "BT-2602", "Kho Tổng HCM", 50000, 900, "VERIFIED", "VERIFIED"),
    ("NVM-SK-500", "SK-2606", "Kho Tổng HCM", 1200, 300, "VERIFIED", "VERIFIED"),
    ("NVM-KL-22G", "KL-2601", "Kho Hà Nội", 9000, 700, "VERIFIED", "PENDING"),
    ("NVM-QT-GLU", "QT-2605", "Kho Tổng HCM", 700, 120, "VERIFIED", "VERIFIED"),
    ("NVM-BG-VT", "BG-2604", "Kho Hà Nội", 2200, 650, "VERIFIED", "VERIFIED"),
    ("NVM-NK-DT", "NK-2603", "Kho Tổng HCM", 300, 1000, "VERIFIED", "VERIFIED"),
]


def _lines(*rows: tuple[str, int, int]) -> list[dict[str, Any]]:
    return [
        {
            "item": i,
            "qty": q,
            "unit_price": p,
            "tax_rate": 8,
            "warehouse": "Kho Tổng HCM",
        }
        for i, q, p in rows
    ]


def _iso(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None


# ---------------------------------------------------------------- kho / lô (phía ERPNext)
@step("stock: batches + ledger")
def seed_stock() -> None:
    for item, batch, wh, qty, days, co, cq in LOT_PLAN:
        if not frappe.db.exists("Batch", batch):
            frappe.get_doc(
                {
                    "doctype": "Batch",
                    "batch_id": batch,
                    "item": item,
                    "expiry_date": TODAY + dt.timedelta(days=days),
                    "manufacturing_date": TODAY - dt.timedelta(days=200),
                    "custom_co_status": co,
                    "custom_cq_status": cq,
                    "custom_registration_number": f"REG-{batch}",
                }
            ).insert(ignore_permissions=True)
        if not frappe.db.exists(
            "Stock Ledger Entry", {"batch_no": batch, "warehouse": wh}
        ):
            frappe.get_doc(
                {
                    "doctype": "Stock Ledger Entry",
                    "item_code": item,
                    "warehouse": wh,
                    "batch_no": batch,
                    "actual_qty": qty,
                    "is_cancelled": 0,
                    "posting_date": TODAY - dt.timedelta(days=30),
                    "voucher_type": "Stock Entry",
                    "voucher_no": f"STE-{batch}",
                    "docstatus": 1,
                }
            ).insert(ignore_permissions=True)
    for item, *_rest in ITEMS:
        for wh in ("Kho Tổng HCM", "Kho Hà Nội"):
            total = sum(q for i, _b, w, q, *_ in LOT_PLAN if i == item and w == wh)
            if total and not frappe.db.exists(
                "Bin", {"item_code": item, "warehouse": wh}
            ):
                frappe.get_doc(
                    {
                        "doctype": "Bin",
                        "item_code": item,
                        "warehouse": wh,
                        "actual_qty": total,
                    }
                ).insert(ignore_permissions=True)


# ---------------------------------------------------------------- HRM
@step("hrm: checkins history")
def seed_checkins() -> None:
    if frappe.db.count("Vita Checkin") > 200:
        return
    rng = random.Random(42)
    fences = {
        f.branch: f
        for f in frappe.get_all(
            "Vita Geofence", fields=["name", "geofence_name", "lat", "lng", "branch"]
        )
    }
    holidays = {str(h) for h in frappe.get_all("Holiday", pluck="holiday_date")}
    emps = frappe.get_all(
        "Employee",
        filters={"status": "Active"},
        fields=["name", "department", "branch", "designation"],
    )
    for emp in emps:
        if emp.designation in ("CEO", "IT Admin"):
            continue
        fence = fences.get(emp.branch)
        for back in range((TODAY - dt.date(TODAY.year, 1, 1)).days + 1):
            day = TODAY - dt.timedelta(days=back)
            if day.weekday() >= 5 or str(day) in holidays or rng.random() < 0.06:
                continue
            for hh, mm in ((8, rng.randint(0, 45)), (17, rng.randint(30, 59))):
                if back == 0 and hh == 17:
                    continue
                inside = rng.random() > 0.04
                jitter = 0.0003 if inside else 0.01
                frappe.get_doc(
                    {
                        "doctype": "Vita Checkin",
                        "employee": emp.name,
                        "time": dt.datetime.combine(
                            day, dt.time(hh, mm, rng.randint(0, 59))
                        ),
                        "lat": fence.lat + rng.uniform(-jitter, jitter),
                        "lng": fence.lng + rng.uniform(-jitter, jitter),
                        "accuracy_m": rng.randint(5, 30),
                        "inside_geofence": int(inside),
                        "geofence": fence.geofence_name,
                        "distance_m": rng.randint(5, 90)
                        if inside
                        else rng.randint(400, 1500),
                        "department": emp.department,
                        "branch": emp.branch,
                    }
                ).insert(ignore_permissions=True)


@step("hrm: leave balances")
def seed_balances() -> None:
    from vita_erp.modules.hrm.services import accrual_service

    accrual_service.recompute_leave_balances()


def _leave_span(offset: int, extra: int) -> tuple[dt.date, dt.date]:
    """Khoảng nghỉ bắt đầu ở ngày làm việc (T2-T6) gần TODAY+offset, dài tối đa `extra`+1 ngày làm việc, không vắt qua năm (leave_year)."""
    start = TODAY + dt.timedelta(days=offset)
    step = -1 if offset < 0 else 1
    while start.weekday() >= 5:
        start += dt.timedelta(days=step)
    end = start
    for _ in range(extra):
        nxt = end + dt.timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += dt.timedelta(days=1)
        if nxt.year != start.year:
            break
        end = nxt
    return start, end


def seed_hrm_api() -> None:
    api(SALES, M + "hrm.api.hrm.checkin", lat=10.77695, lng=106.70095, accuracy=12)
    api(KEEPER, M + "hrm.api.hrm.checkin", lat=10.7770, lng=106.7010, accuracy=8)
    api(INTERN, M + "hrm.api.hrm.checkin", lat=21.0286, lng=105.8541, accuracy=15)
    plan = [
        (SALES, "Phép năm", *_leave_span(14, 2)),
        (TENDER, "Phép năm", *_leave_span(21, 1)),
        (KEEPER, "Ốm đau", *_leave_span(-12, 1)),
        (INTERN, "Việc riêng có lương", *_leave_span(7, 0)),
    ]
    made: dict[str, str] = {}
    for user, kind, a, b in plan:
        if frappe.db.exists("Vita Leave Request", {"owner": user, "leave_type": kind}):
            continue
        r = api(
            user,
            M + "hrm.api.hrm.request_leave",
            leave_type=kind,
            from_date=_iso(a),
            to_date=_iso(b),
        )
        if r:
            made[user] = r["name"]
    if SALES in made:
        api(SMGR, M + "hrm.api.hrm.decide_leave", name=made[SALES], approve=1)
    if KEEPER in made:
        api(CEO, M + "hrm.api.hrm.decide_leave", name=made[KEEPER], approve=1)
    api(
        HR,
        M + "approvals.api.endpoints.submit_business_trip",
        trip_from=_iso(TODAY + dt.timedelta(days=5)),
        trip_to=_iso(TODAY + dt.timedelta(days=7)),
    )


# ---------------------------------------------------------------- Approvals / Purchase / Sales / Contracts / Accounting
def _approve_all(ref_name: str, ref_doctype: str) -> None:
    """Duyệt hết các cấp của phiếu thuộc chứng từ (mỗi cấp do đúng người trong hàng đợi)."""
    for _ in range(6):
        rows = frappe.get_all(
            "Vita Approval Request",
            filters={
                "ref_doctype": ref_doctype,
                "ref_name": ref_name,
                "status": ["in", ["PENDING", "PENDING_CEO_T5"]],
            },
            fields=["name", "pending_approvers"],
        )
        if not rows:
            return
        approvers = [
            u.strip(" []\"'")
            for u in (rows[0].pending_approvers or "").replace("|", ",").split(",")
            if u.strip(" []\"'")
        ]
        api(
            approvers[0] if approvers else CEO,
            M + "approvals.api.endpoints.approve",
            name=rows[0].name,
            quiet=True,
        )


def seed_documents() -> None:
    if frappe.db.count("Vita Purchase Request") == 0:
        pr1 = api(
            SALES,
            M + "purchase.api.endpoints.create_request",
            title="Nhập găng tay nitrile Q1/2027",
            supplier="Công ty TNHH Thiết bị Y tế Á Châu",
            lines_json=json.dumps(
                [
                    {"qty": 200, "unit_price": 120000, "discount": 2},
                    {"qty": 100, "unit_price": 38000},
                ]
            ),
        )
        pr2 = api(
            SALES,
            M + "purchase.api.endpoints.create_request",
            title="Mua kim luồn 22G bổ sung",
            supplier="Medi Supply Co., Ltd",
            lines_json=json.dumps([{"qty": 500, "unit_price": 8800}]),
        )
        pr3 = api(
            SMGR,
            M + "purchase.api.endpoints.create_request",
            title="Que thử đường huyết lô tết",
            supplier="Medi Supply Co., Ltd",
            lines_json=json.dumps([{"qty": 150, "unit_price": 215000}]),
        )
        for pr, who in ((pr1, SALES), (pr2, SALES), (pr3, SMGR)):
            if pr:
                api(who, M + "purchase.api.endpoints.submit_request", name=pr["name"])
        if pr1:
            _approve_all(pr1["name"], "Vita Purchase Request")
            api(
                SALES,
                M + "purchase.api.endpoints.create_po",
                name=pr1["name"],
                po_reference="PO-2026-0412",
            )
    if frappe.db.count("Vita Sales Quotation") == 0:
        q1 = api(
            SALES,
            M + "sales.api.sales_api.create_quotation",
            customer="Bệnh viện Đa khoa Tâm Anh",
            lines=_lines(("NVM-GT-NIT", 300, 190000), ("NVM-SK-500", 120, 80000)),
        )
        api(
            SALES,
            M + "sales.api.sales_api.create_quotation",
            customer="Phòng khám Đa khoa Hoàn Mỹ",
            lines=_lines(("NVM-KT-4L", 200, 70000)),
        )
        q3 = api(
            SMGR,
            M + "sales.api.sales_api.create_quotation",
            customer="Bệnh viện Chợ Rẫy",
            lines=_lines(("NVM-BT-5ML", 5000, 2200), ("NVM-KL-22G", 1000, 16000)),
        )
        if q1:
            api(SALES, M + "sales.api.sales_api.submit_quotation", name=q1["name"])
            _approve_all(q1["name"], "Vita Sales Quotation")
            api(SALES, M + "sales.api.sales_api.confirm_quotation", name=q1["name"])
        if q3:
            api(SMGR, M + "sales.api.sales_api.submit_quotation", name=q3["name"])
    if frappe.db.count("Vita Contract") == 0:
        for title, party, value, start, end, activate in (
            (
                "Hợp đồng cung ứng vật tư y tế 2027 - BV Tâm Anh",
                "Bệnh viện Đa khoa Tâm Anh",
                "850000000",
                TODAY,
                TODAY + dt.timedelta(days=365),
                True,
            ),
            (
                "Hợp đồng khung - Phòng khám Hoàn Mỹ",
                "Phòng khám Đa khoa Hoàn Mỹ",
                "240000000",
                TODAY - dt.timedelta(days=100),
                TODAY + dt.timedelta(days=265),
                True,
            ),
            (
                "Hợp đồng đại lý Long Châu (dự thảo)",
                "Nhà thuốc Long Châu Q1",
                "120000000",
                TODAY + dt.timedelta(days=30),
                None,
                False,
            ),
        ):
            c = api(
                SMGR,
                M + "contracts.api.endpoints.create_contract",
                title=title,
                party=party,
                value=value,
                start_date=_iso(start),
                end_date=_iso(end),
            )
            if c and activate:
                api(
                    CEO, M + "contracts.api.endpoints.activate_contract", name=c["name"]
                )
    if frappe.db.count("Vita Invoice Draft") == 0:
        api(
            ACC,
            M + "accounting.api.invoice.create_invoice_draft",
            customer="Bệnh viện Đa khoa Tâm Anh",
            lines_json=json.dumps(
                [
                    {"qty": 300, "unit_price": 190000, "tax_percent": 8},
                    {"qty": 120, "unit_price": 80000, "tax_percent": 8},
                ]
            ),
        )
        api(
            ACC,
            M + "accounting.api.invoice.create_invoice_draft",
            customer="Nhà thuốc Long Châu Q1",
            tax_inclusive=1,
            lines_json=json.dumps([{"qty": 50, "unit_price": 78000, "tax_percent": 8}]),
        )
    if not frappe.db.exists("Vita Approval Delegation", {"delegator": CEO}):
        api(
            CEO,
            M + "approvals.api.endpoints.create_delegation",
            delegate=HR,
            valid_from=_iso(TODAY),
            valid_to=_iso(TODAY + dt.timedelta(days=10)),
            reason="CEO đi công tác nước ngoài",
        )


def run_all() -> None:
    seed_stock()
    seed_checkins()
    seed_balances()
    for fn in (seed_hrm_api, seed_documents):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append(
                {"step": fn.__name__, "error": f"{type(e).__name__}: {e}"}
            )
    from .seed_more import run_more

    run_more()
    __import__(f"{__package__}.seed_C", fromlist=["run_c"]).run_c()  # Agent C
    __import__(
        f"{__package__}.seed_g072", fromlist=["run_g072"]
    ).run_g072()  # G072 Thầu/MOQ

    __import__(f"{__package__}.seed_gapJ", fromlist=["run_gapJ"]).run_gapJ()  # gap J
    __import__(f"{__package__}.seed_gapL", fromlist=["run_gapL"]).run_gapL()  # gap L
    __import__(f"{__package__}.seed_gapM", fromlist=["run_gapM"]).run_gapM()  # gap M
