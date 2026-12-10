"""API mỏng bán lẻ mở rộng: CTV/Partner, lô chi, voucher, đơn theo giai đoạn, gói định kỳ, trình soạn KM, bảng giá.

Mỗi hàm: `module_guard` (403 ERR_MODULE_DISABLED khi tắt) rồi `map_errors`; quyền kiểm ở service (server là nguồn chân lý).
"""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.services import (
    catalog_service as cat,
)
from vita_erp.modules.retail.services import (
    order_service as ords,
)
from vita_erp.modules.retail.services import (
    partner_service as ptn,
)
from vita_erp.modules.retail.services import (
    payout_service as pay,
)
from vita_erp.modules.retail.services import (
    subscription_service as sub,
)
from vita_erp.modules.retail.services import (
    voucher_service as vch,
)
from vita_erp.vita_core.frappe_api import map_errors, module_guard

M = "mod_retail"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


# ------------------------------------------------------------------ CTV / Partner
@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def partner_request_otp(mobile: str) -> dict[str, Any]:
    return ptn.request_otp(mobile)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def partner_register(
    full_name: str, mobile: str, otp: str, ref: str = "", agreed: int = 0
) -> dict[str, Any]:
    return ptn.register(full_name, mobile, otp, ref, bool(int(agreed)))


@frappe.whitelist(allow_guest=True)
@module_guard(M)
@map_errors
def partner_lookup_ref(code: str) -> dict[str, Any]:
    return ptn.lookup_ref(code)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_partners(status: str = "", search: str = "") -> list[dict[str, Any]]:
    return ptn.list_partners(status, search)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_partner(name: str) -> dict[str, Any]:
    return ptn.get_partner(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_partner(full_name: str, mobile: str, partner_type: str = "CTV") -> dict[str, Any]:
    return ptn.create_partner(full_name, mobile, partner_type)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def partner_action(name: str, action: str, reason: str = "") -> dict[str, Any]:
    return ptn.partner_action(name, action, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_partner(name: str, fields: Any) -> dict[str, Any]:
    return ptn.update_partner(name, _json(fields, {}))


# ------------------------------------------------------------------ lô chi hoa hồng
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_payout_batches(status: str = "") -> list[dict[str, Any]]:
    return pay.list_batches(status)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_payout_batch(name: str) -> dict[str, Any]:
    return pay.get_batch(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_payout_batch(batch_type: str, period_to: str = "") -> dict[str, Any]:
    return pay.create_batch(batch_type, period_to or None)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def payout_batch_action(name: str, action: str) -> dict[str, Any]:
    return pay.batch_action(name, action)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def evaluate_month(month_end: str) -> list[dict[str, Any]]:
    return pay.evaluate_month(month_end)


# ------------------------------------------------------------------ voucher, thẻ quà tặng, sinh nhật
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_vouchers(
    kind: str = "", status: str = "", search: str = "", tag: str = ""
) -> list[dict[str, Any]]:
    return vch.list_vouchers(kind, status, search, tag)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_voucher(fields: Any) -> dict[str, Any]:
    return vch.create_voucher(_json(fields, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def generate_vouchers(fields: Any) -> dict[str, Any]:
    return vch.generate_batch(_json(fields, {}))


@frappe.whitelist()
@module_guard(M)
@map_errors
def export_vouchers(tag: str = "", status: str = "") -> list[dict[str, Any]]:
    return vch.export_vouchers(tag, status)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def voucher_action(name: str, action: str, customer: str = "") -> dict[str, Any]:
    return vch.voucher_action(name, action, customer)


@frappe.whitelist()
@module_guard(M)
@map_errors
def preview_voucher(code: str, customer: str, order_total: str) -> dict[str, Any]:
    return vch.preview(code, customer, order_total)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_customer_birthday(customer: str, birthday: str) -> dict[str, Any]:
    return vch.set_birthday(customer, birthday)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_birthdays() -> list[dict[str, Any]]:
    return vch.list_birthdays()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def issue_birthday_vouchers() -> dict[str, Any]:
    return vch.issue_birthday_vouchers()


# ------------------------------------------------------------------ đơn bán lẻ theo giai đoạn
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_orders(
    stage: str = "", search: str = "", partner: str = "", debt_only: int = 0
) -> list[dict[str, Any]]:
    return ords.list_orders(stage, search, partner, int(debt_only))


@frappe.whitelist()
@module_guard(M)
@map_errors
def order_stage_counts() -> dict[str, int]:
    return ords.stage_counts()


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_order(name: str) -> dict[str, Any]:
    return ords.get_order(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_order(
    customer: str,
    lines: Any,
    payment_mode: str = "COD",
    shipping_fee: str = "0",
    voucher_code: str = "",
    partner_ref: str = "",
) -> dict[str, Any]:
    return ords.create_order(
        customer, _json(lines, []), payment_mode, shipping_fee, voucher_code, partner_ref
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_retail_order(
    customer: str, lines: Any, shipping_fee: str = "0", voucher_code: str = ""
) -> dict[str, Any]:
    return ords.simulate(customer, _json(lines, []), shipping_fee, voucher_code)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def advance_order(name: str, to: str) -> dict[str, Any]:
    return ords.advance(name, to)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def mark_order_paid(name: str) -> dict[str, Any]:
    return ords.mark_paid(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def confirm_delivery(name: str, collected: str = "") -> dict[str, Any]:
    return ords.confirm_delivery(name, collected)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel_order(name: str, reason: str, note: str = "", reorder: int = 0) -> dict[str, Any]:
    return ords.cancel_order(name, reason, note, int(reorder))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def return_order(name: str, note: str = "") -> dict[str, Any]:
    return ords.return_order(name, note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_order_edit(
    name: str, lines: Any, shipping_fee: str = "", reason: str = ""
) -> dict[str, Any]:
    return ords.request_edit(name, _json(lines, []), shipping_fee, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_order_edit(name: str, approve: int, note: str = "") -> dict[str, Any]:
    return ords.decide_edit(name, int(approve), note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def record_debt_payment(name: str, amount: str) -> dict[str, Any]:
    return ords.record_debt_payment(name, amount)


@frappe.whitelist()
@module_guard(M)
@map_errors
def debt_summary() -> list[dict[str, Any]]:
    return ords.debt_summary()


# ------------------------------------------------------------------ gói định kỳ
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_subscriptions(status: str = "", search: str = "") -> list[dict[str, Any]]:
    return sub.list_plans(status, search)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_subscription(
    customer: str,
    title: str,
    items: Any,
    frequency: str,
    start_date: str,
    every_n_days: int = 7,
    end_date: str = "",
    payment_mode: str = "COD",
) -> dict[str, Any]:
    return sub.create_plan(
        customer,
        title,
        _json(items, []),
        frequency,
        start_date,
        int(every_n_days),
        end_date,
        payment_mode,
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def subscription_action(name: str, action: str) -> dict[str, Any]:
    return sub.plan_action(name, action)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def run_subscriptions() -> dict[str, Any]:
    return sub.run_due()


# ------------------------------------------------------------------ trình soạn khuyến mại, bảng giá niêm yết
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_promotions(phase: str = "", search: str = "") -> dict[str, Any]:
    return cat.list_promotions(phase, search)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_promotion(name: str) -> dict[str, Any]:
    return cat.get_promotion(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_promotion(fields: Any, name: str = "") -> dict[str, Any]:
    return cat.save_promotion(name, _json(fields, {}))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def promotion_action(name: str, action: str) -> dict[str, Any]:
    return cat.promotion_action(name, action)


@frappe.whitelist()
@module_guard(M)
@map_errors
def preview_stack(
    price: str, percents: Any, mode: str = "COMPOUNDING", cap: str = "50"
) -> dict[str, Any]:
    return cat.preview_stack(price, _json(percents, []), mode, cap)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_products(search: str = "") -> list[dict[str, Any]]:
    return cat.list_products(search)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_price(item: str, price: str, reason: str = "") -> dict[str, Any]:
    return cat.save_price(item, price, reason)


@frappe.whitelist()
@module_guard(M)
@map_errors
def price_history(item: str) -> list[dict[str, Any]]:
    return cat.price_history(item)
