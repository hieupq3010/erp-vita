"""Seed Agent K: 4 báo cáo kế toán (hóa đơn mua/bán + dòng kho), phiếu chi, đối chiếu phiếu thu, sự kiện webhook.

Idempotent theo khóa chống trùng/điều kiện tồn tại; chi tiết nghiệp vụ đi qua API whitelisted thật (RBAC + guard).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .seed import REPORT, api
from .seed_modules import ACC, CEO, TODAY, M
from .shim import frappe

TR = M + "treasury.api.payments."
CO = "Công ty CP Novamed"


def _ins(doctype: str, **f: Any) -> Any:
    doc = frappe.get_doc({"doctype": doctype, **f}).insert(ignore_permissions=True)
    frappe.db.commit()
    return doc


def _purchase_invoices() -> None:
    if frappe.db.count("Purchase Invoice"):
        return
    for sup, total, out, ago in (
        ("Công ty TNHH Á Châu", 75000000, 0, 50),
        ("Công ty TNHH Á Châu", 42000000, 42000000, 12),
        ("Công ty CP Dược phẩm Tín Nghĩa", 128500000, 60000000, 30),
        ("Công ty CP Dược phẩm Tín Nghĩa", 9600000, 9600000, 6),
    ):
        _ins(
            "Purchase Invoice", supplier=sup, supplier_name=sup, company=CO,
            posting_date=TODAY - dt.timedelta(days=ago), grand_total=total,
            outstanding_amount=out, status="Unpaid" if out else "Paid", docstatus=1,
        )  # fmt: skip


def _sales_invoices() -> None:
    if frappe.db.count("Sales Invoice Item"):
        return
    plan = (  # (khách, nguồn, ngày trước, trả hàng, [(item, tên, SL, chưa thuế)])
        ("Bệnh viện Đa khoa Tâm Anh", "Zalo", 20, 0, [("NVM-GT-NIT", "Găng tay nitrile", 200, 18000000), ("NVM-KT-4L", "Kim tiêm 4L", 500, 4000000)]),
        ("Bệnh viện Chợ Rẫy", "Website", 14, 0, [("NVM-GT-NIT", "Găng tay nitrile", 120, 10800000), ("NVM-SK-500", "Dung dịch sát khuẩn 500ml", 80, 6400000)]),
        ("Nhà thuốc Long Châu Q1", "Cửa hàng", 9, 0, [("NVM-BT-5ML", "Bơm tiêm 5ml", 1000, 2500000)]),
        ("Bệnh viện Chợ Rẫy", "Website", 5, 1, [("NVM-GT-NIT", "Găng tay nitrile", -20, -1800000)]),
    )  # fmt: skip
    for cust, src, ago, ret, items in plan:
        net = sum(i[3] for i in items)
        vat = round(net * 0.08)
        _ins(
            "Sales Invoice", customer=cust, customer_name=cust, company=CO, source=src,
            posting_date=TODAY - dt.timedelta(days=ago), due_date=TODAY + dt.timedelta(days=15),
            net_total=net, total_taxes_and_charges=vat, grand_total=net + vat,
            outstanding_amount=0 if ret else net + vat, is_return=ret,
            status="Return" if ret else "Unpaid", docstatus=1,
            items=[
                {"item_code": c, "item_name": f"{c} – {n}", "qty": q, "net_amount": a, "amount": round(a * 1.08)}
                for c, n, q, a in items
            ],
        )  # fmt: skip


def _stock_ledger() -> None:
    if frappe.db.exists("Stock Ledger Entry", {"voucher_no": "STE-K-001"}):
        return
    for i, (item, wh, qty, val, ago) in enumerate(
        (
            ("NVM-GT-NIT", "Kho Tổng HCM", 5000, 50000000, 70),
            ("NVM-GT-NIT", "Kho Tổng HCM", -800, -8000000, 20),
            ("NVM-GT-NIT", "Kho Tổng HCM", 2000, 20000000, 8),
            ("NVM-KT-4L", "Kho Hà Nội", 3000, 12000000, 45),
            ("NVM-KT-4L", "Kho Hà Nội", -500, -2000000, 10),
            ("NVM-SK-500", "Kho Tổng HCM", 400, 16000000, 3),
        ),
        start=1,
    ):
        _ins(
            "Stock Ledger Entry", item_code=item, warehouse=wh, actual_qty=qty, stock_value_difference=val,
            company=CO, is_cancelled=0, posting_date=TODAY - dt.timedelta(days=ago),
            voucher_type="Stock Entry", voucher_no=f"STE-K-{i:03d}", docstatus=1,
        )  # fmt: skip


def _vouchers() -> None:
    if frappe.db.count("Vita Payment Voucher"):
        return
    # Kế toán lập; dưới ngưỡng 5 triệu chi ngay, từ ngưỡng chờ CEO duyệt.
    specs = (
        ("QT-HCM", "Công ty Điện lực Q1", "1850000", "Tiền điện tháng", "Điện nước", "seedK-v1", "submit"),
        ("QT-HCM", "Nhà cung cấp VPP Hồng Hà", "2400000", "Văn phòng phẩm quý", "Văn phòng", "seedK-v2", "draft"),
        ("NH-VCB", "Công ty TNHH Á Châu", "42000000", "Thanh toán hóa đơn mua", "Mua hàng", "seedK-v3", "pending"),
        ("NH-VCB", "Công ty vận chuyển Nhanh", "6800000", "Cước vận chuyển tháng", "Vận chuyển", "seedK-v4", "approve"),
        ("NH-VCB", "Đơn vị quảng cáo X", "9000000", "Chạy quảng cáo", "Marketing", "seedK-v5", "reject"),
    )  # fmt: skip
    for book, payee, amount, purpose, cat, key, mode in specs:
        r = api(
            ACC,
            TR + "voucher_create",
            book=book,
            payee=payee,
            amount=amount,
            purpose=purpose,
            category=cat,
            idempotency_key=key,
        )
        if not r or mode == "draft":
            continue
        api(ACC, TR + "voucher_submit", name=r["name"])
        if mode == "approve":
            api(
                CEO,
                TR + "voucher_decide",
                name=r["name"],
                approve=True,
                note="Đã đối chiếu hợp đồng",
            )
        elif mode == "reject":
            api(
                CEO,
                TR + "voucher_decide",
                name=r["name"],
                approve=False,
                note="Chưa có báo giá",
            )


def _receipts() -> None:
    if frappe.db.count("Vita Receipt Allocation"):
        return
    rows = api(ACC, TR + "receipt_list", book="NH-VCB")
    if not rows:
        return
    items = rows["items"]
    invs = frappe.get_all(
        "Sales Invoice",
        filters={"docstatus": 1, "outstanding_amount": [">", 0]},
        pluck="name",
        order_by="posting_date asc",
        limit_page_length=3,
    )
    if items and invs:
        first = items[0]
        part = str(int(float(first["amount"]) * 0.6))
        api(
            ACC,
            TR + "receipt_allocate",
            entry=first["name"],
            ref_doctype="Sales Invoice",
            ref_name=invs[0],
            amount=part,
        )
    if len(items) > 1:
        second = items[1]
        api(
            ACC,
            TR + "receipt_allocate",
            entry=second["name"],
            ref_doctype="Sales Invoice",
            ref_name=invs[-1],
            amount=str(int(float(second["amount"]) * 0.3)),
        )
        api(
            ACC,
            TR + "receipt_hold_remainder",
            entry=second["name"],
            residual_status="DEPOSIT",
            note="Khách đặt cọc đơn kế tiếp",
        )


def _bank_events() -> None:
    if frappe.db.count("Vita Bank Webhook Event"):
        return
    from vita_erp.modules.treasury.domain import bank_providers as bp
    from vita_erp.modules.treasury.services import bank_hooks_service as bhs

    frappe.set_user("Administrator")
    for raw, parse, prov in (
        (b'{"id": 90001, "gateway": "Vietcombank", "transactionDate": "2026-12-09 08:30:00", "accountNumber": "0071000123456", "content": "BV TAM ANH HYZK7M2PQ thanh toan", "transferType": "in", "transferAmount": 8600000}', bp.parse_sepay, bp.SEPAY),
        (b'{"error": 0, "data": {"id": 70001, "description": "Long Chau Q1 chuyen khoan", "amount": 4212000, "accountNumber": "0071000123456", "bankAbbreviation": "VCB", "transactionDateTime": "2026-12-09 15:10:00"}}', bp.parse_casso, bp.CASSO),
    ):  # fmt: skip
        bhs._ingest(prov, parse(raw))
        frappe.db.commit()


def run_K() -> None:
    for fn in (
        _purchase_invoices,
        _sales_invoices,
        _stock_ledger,
        _vouchers,
        _receipts,
        _bank_events,
    ):
        frappe.set_user("Administrator")
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            REPORT["failed"].append(
                {
                    "step": f"seed_K.{fn.__name__}",
                    "error": f"{type(e).__name__}: {e}"[:300],
                }
            )
        try:
            frappe.db.commit()
        except Exception:  # noqa: BLE001
            pass
