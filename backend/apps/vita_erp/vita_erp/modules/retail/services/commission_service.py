"""Hoa hồng cho đơn bán (ORM Frappe + domain.commission)."""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import commission
from vita_erp.vita_core.errors import VitaError
from vita_erp.vita_core.frappe_api import get_setting


class CommissionConfigError(VitaError):
    code = "ERR_COMMISSION_CONFIG"
    http_status = 422


def _d(v: Any) -> Decimal:
    return Decimal(str(v or 0))


def _rates() -> commission.Rates:
    cfg = get_setting("vita_commission_rates")
    if not isinstance(cfg, dict):  # thiếu/sai kiểu: mọi tỷ lệ = 0, không crash
        cfg = {}
    share = cfg.get("seller_weekly_share")
    return commission.Rates(
        seller=_d(cfg.get("seller")),
        referrer=_d(cfg.get("referrer")),
        sale_support=_d(cfg.get("sale_support")),
        marketing=_d(cfg.get("marketing")),
        manager=_d(cfg.get("manager")),
        fund=_d(cfg.get("fund")),
        total_cap=_d(cfg.get("total_cap")),
        seller_weekly_share=None if share is None else _d(share),
    )


def simulate_commission_for(order_name: str) -> dict[str, Any]:
    o = frappe.db.get_value(
        "Sales Order",
        order_name,
        ["grand_total", "shipping_fee", "voucher_amount", "company_promo_addback"],
        as_dict=True,
    )
    if not o:
        raise CommissionConfigError(f"order not found: {order_name}")
    base = commission.commission_base(
        _d(o.grand_total), _d(o.shipping_fee), _d(o.voucher_amount), _d(o.company_promo_addback)
    )
    res = commission.compute(base, _rates())
    return {k: str(v) for k, v in asdict(res).items()}


def compute_commission_for(order_name: str) -> dict[str, Any]:
    """Tính và lưu vào Sales Order.vita_commission_json (ghi DB)."""
    out = simulate_commission_for(order_name)
    frappe.db.set_value("Sales Order", order_name, "vita_commission_json", json.dumps(out))
    return out
