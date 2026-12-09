"""Tích luỹ khách hàng theo đơn vị cơ sở "Túi" (ORM Frappe + domain.accumulation)."""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain.accumulation import (
    AccLine,
    Tier,
    accumulated_bags,
    pick_tier,
)

logger = logging.getLogger(__name__)
BASE_UOM = "Túi"


def _bag_factor(item: str) -> Decimal | None:
    """Số Túi trên 1 đơn vị tồn kho; None nếu SKU chưa khai báo quy đổi Túi."""
    cf = frappe.db.get_value(
        "UOM Conversion Detail", {"parent": item, "uom": BASE_UOM}, "conversion_factor"
    )
    if not cf or Decimal(str(cf)) <= 0:
        return None
    return Decimal(1) / Decimal(str(cf))


def _parse_program(program: str) -> tuple[list[Tier], frozenset[str] | None]:
    raw = frappe.db.get_value("Vita Promotion", program, "accumulation_tiers_json")
    data = json.loads(raw or "[]")
    items = None
    if isinstance(data, dict):
        items = frozenset(data.get("items") or []) or None
        data = data.get("tiers", [])
    return [Tier(str(t["name"]), Decimal(str(t["min_bags"]))) for t in data], items


def _load_lines(customer: str, period: tuple[str, str]) -> list[AccLine]:
    lines: list[AccLine] = []
    for doctype, is_return in (("Sales Invoice", False), ("Credit Note", True)):
        heads = frappe.get_all(
            doctype,
            filters={
                "customer": customer,
                "docstatus": 1,
                "posting_date": ["between", list(period)],
            },
            pluck="name",
        )
        if not heads:
            continue
        rows = frappe.get_all(
            f"{doctype} Item",
            filters={"parent": ["in", heads]},
            fields=["item_code", "stock_qty"],
        )
        lines += [AccLine(r.item_code, Decimal(str(r.stock_qty)), is_return) for r in rows]
    return lines


def customer_accumulation(customer: str, program: str, period: tuple[str, str]) -> dict[str, Any]:
    tiers, items = _parse_program(program)
    lines = _load_lines(customer, period)
    skus = {ln.sku for ln in lines}
    factors = {s: _bag_factor(s) for s in skus}
    acc = accumulated_bags(lines, factors, items if items is not None else frozenset(skus))
    for sku in acc.skipped_skus:
        msg = f"accumulation: SKU {sku} has no '{BASE_UOM}' UOM conversion; skipped"
        logger.warning(msg)
        frappe.log_error(message=msg, title="Vita accumulation config")
    tier = pick_tier(acc.bags, tiers)
    return {
        "customer": customer,
        "program": program,
        "bags": str(acc.bags),
        "tier": tier.name if tier else None,
        "skipped_skus": list(acc.skipped_skus),
    }
