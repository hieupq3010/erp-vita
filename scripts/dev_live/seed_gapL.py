"""Seed gap L: bán lẻ/CTV (Partner, ví hoa hồng, lô chi), voucher/thẻ quà tặng/sinh nhật, đơn theo giai đoạn,
gói định kỳ, khuyến mại nháp. Dựng bằng API whitelisted thật dưới đúng người dùng. Idempotent theo dấu `GL-`.

CTV tự đăng ký qua OTP cần kênh SMS/Zalo thật: dev-live bật `vita_retail_otp_echo` (trả mã trong phản hồi) để thử.
"""

from __future__ import annotations

import datetime as dt
import json

from .seed import api
from .seed_modules import CEO, SMGR, TODAY, M

ADMIN = "Administrator"  # duyệt hồ sơ: người tạo (sales.mgr/ceo) không được tự duyệt
from .shim import frappe

R = M + "retail.api.retail_ops."
LINES = [{"item": "NVM-NK-DT", "qty_tui": "5"}]


def _rates() -> None:
    """Tỷ lệ hoa hồng (thiếu cấu hình thì mọi tỷ lệ = 0)."""
    cur = frappe.db.get_single_value("Vita ERP Settings", "vita_commission_rates")
    if cur:
        return
    frappe.db.set_single_value(
        "Vita ERP Settings",
        "vita_commission_rates",
        json.dumps(
            {
                "seller": "6",
                "referrer": "2",
                "sale_support": "0",
                "marketing": "0",
                "manager": "0",
                "fund": "0",
                "total_cap": "10",
                "seller_weekly_share": "50",
            }
        ),
    )
    frappe.db.commit()


def _partners() -> list[dict]:
    out = []
    for name, mobile in (
        ("Nguyễn Minh Anh (GL)", "0911000111"),
        ("Trần Quốc Bảo (GL)", "0911000222"),
        ("Lê Thu Hà (GL)", "0911000333"),
    ):
        have = frappe.db.get_value(
            "Vita Partner", {"mobile": mobile}, ["name", "referral_code"], as_dict=True
        )
        if not have:
            r = api(
                SMGR,
                R + "create_partner",
                full_name=name,
                mobile=mobile,
                partner_type="CTV",
            )
            have = (
                frappe.db.get_value(
                    "Vita Partner",
                    {"mobile": mobile},
                    ["name", "referral_code"],
                    as_dict=True,
                )
                if r
                else None
            )
        if have:
            out.append(have)
    for p in out[:2]:
        if frappe.db.get_value("Vita Partner", p.name, "status") == "PENDING":
            api(ADMIN, R + "partner_action", name=p.name, action="approve")
    if out:
        api(
            ADMIN,
            R + "update_partner",
            name=out[0].name,
            fields=json.dumps(
                {
                    "bank_name": "Vietcombank",
                    "bank_account_no": "0071000123456",
                    "bank_account_holder": "NGUYEN MINH ANH",
                    "payout_frequency": "WEEKLY",
                }
            ),
        )
    return out


def _vouchers() -> None:
    if frappe.db.count("Vita Voucher", {"batch_tag": "GL-TET"}):
        return
    api(
        CEO,
        R + "generate_vouchers",
        fields=json.dumps(
            {
                "prefix": "TET",
                "count": 5,
                "mode": "PERCENT",
                "value": 10,
                "max_discount": 50000,
                "min_order": 500000,
                "valid_to": str(TODAY + dt.timedelta(days=60)),
                "batch_tag": "GL-TET",
            }
        ),
    )
    api(
        CEO,
        R + "create_voucher",
        fields=json.dumps(
            {
                "kind": "GIFT_CARD",
                "initial_value": "500000",
                "batch_tag": "GL-GIFT",
                "note": "Thẻ quà tặng mẫu",
            }
        ),
    )
    custs = frappe.get_all("Customer", pluck="name", limit_page_length=3)
    for i, c in enumerate(custs[:2]):
        bd = TODAY + dt.timedelta(days=3 + i * 40)
        api(
            CEO,
            R + "set_customer_birthday",
            customer=c,
            birthday=str(bd.replace(year=1988)),
        )


def _orders(partners: list[dict]) -> None:
    if frappe.db.count("Vita Retail Order", {"history_json": ["like", "%GL-seed%"]}):
        return
    custs = frappe.get_all("Customer", pluck="name", limit_page_length=4)
    if not custs:
        return
    ref = partners[0].referral_code if partners else ""

    def mk(
        cust: str, mode: str = "COD", partner: str = "", ship: str = "30000"
    ) -> str | None:
        r = api(
            CEO,
            R + "create_order",
            customer=cust,
            lines=json.dumps(LINES),
            payment_mode=mode,
            shipping_fee=ship,
            partner_ref=partner,
        )
        if r:
            n = r["name"]
            frappe.db.set_value(
                "Vita Retail Order",
                n,
                "history_json",
                json.dumps([{"at": "seed", "by": "GL-seed", "what": "seed"}]),
            )
            frappe.db.commit()
            return n
        return None

    done = mk(custs[0], "COD", ref)
    if done:
        for to in ("CONFIRMED", "PACKING", "SHIPPING"):
            api(CEO, R + "advance_order", name=done, to=to)
        api(CEO, R + "confirm_delivery", name=done, collected="")  # thu đủ COD
    debt = mk(custs[1 % len(custs)], "DEBT")
    if debt:
        for to in ("CONFIRMED", "PACKING", "SHIPPING"):
            api(CEO, R + "advance_order", name=debt, to=to)
        api(CEO, R + "confirm_delivery", name=debt)
    mid = mk(custs[2 % len(custs)], "COD")
    if mid:
        api(CEO, R + "advance_order", name=mid, to="CONFIRMED")
    mk(custs[3 % len(custs)], "PREPAID")
    gone = mk(custs[0], "COD")
    if gone:
        api(CEO, R + "cancel_order", name=gone, reason="WRONG_ORDER", note="")


def _partner_order(partners: list[dict]) -> None:
    """Một đơn đã giao có CTV (sinh dòng hoa hồng tuần + giữ lại tháng); idempotent theo cột partner."""
    if not partners or frappe.db.count("Vita Retail Order", {"partner": ["is", "set"]}):
        return
    cust = frappe.get_all("Customer", pluck="name", limit_page_length=1)
    if not cust:
        return
    r = api(
        CEO,
        R + "create_order",
        customer=cust[0],
        lines=json.dumps(LINES),
        payment_mode="COD",
        shipping_fee="30000",
        partner_ref=partners[0].referral_code,
    )
    if r:
        for to in ("CONFIRMED", "PACKING", "SHIPPING"):
            api(CEO, R + "advance_order", name=r["name"], to=to)
        api(CEO, R + "confirm_delivery", name=r["name"])


def _subscription() -> None:
    if frappe.db.count("Vita Subscription Plan", {"title": "GL-Gói hàng tháng"}):
        return
    c = frappe.get_all("Customer", pluck="name", limit_page_length=1)
    if c:
        api(
            CEO,
            R + "create_subscription",
            customer=c[0],
            title="GL-Gói hàng tháng",
            items=json.dumps(LINES),
            frequency="MONTHLY",
            start_date=str(TODAY + dt.timedelta(days=5)),
            payment_mode="COD",
        )


def _promotion() -> None:
    if frappe.db.count("Vita Promotion", {"title": "GL-Khuyến mại tích luỹ quý"}):
        return
    api(
        CEO,
        R + "save_promotion",
        fields=json.dumps(
            {
                "title": "GL-Khuyến mại tích luỹ quý",
                "percent": "3",
                "stacking_mode": "COMPOUNDING",
                "max_discount_cap": "30",
                "priority": 50,
                "valid_from": str(TODAY),
                "valid_to": str(TODAY + dt.timedelta(days=90)),
                "tiers": [
                    {"name": "Bạc", "min_bags": 50},
                    {"name": "Vàng", "min_bags": 120},
                ],
            }
        ),
    )


def run_gapL() -> None:
    frappe.set_user("Administrator")
    _rates()
    parts = _partners()
    _vouchers()
    _orders(parts)
    _partner_order(parts)
    _subscription()
    _promotion()
    frappe.db.commit()
