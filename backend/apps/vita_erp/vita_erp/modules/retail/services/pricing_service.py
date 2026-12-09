"""Dịch vụ giá bán lẻ (ORM Frappe). Quyết định nằm ở retail.domain; file này chỉ nạp dữ liệu."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import promo_stack
from vita_erp.modules.retail.domain.pricing import Buyer, PriceRule, select_price
from vita_erp.vita_core.errors import VitaError

LIST_PRICE_LIST = "Standard Selling"


class OrderInputError(VitaError):
    code = "ERR_ORDER_INPUT"
    http_status = 400


def _dec(v: Any, default: str = "0") -> Decimal:
    return Decimal(str(v)) if v not in (None, "") else Decimal(default)


def _load_rules(item: str) -> list[PriceRule]:
    rows = frappe.get_all(
        "Vita Price Rule",
        filters={"item": item, "enabled": 1},
        fields=[
            "title", "priority", "price_mode", "price", "discount_percent", "min_qty_thung",
            "applies_to", "target", "valid_from", "valid_to", "enabled", "allow_promotions",
        ],
    )  # fmt: skip
    return [
        PriceRule(
            priority=int(r.priority or 0),
            price_mode=r.price_mode,
            price=_dec(r.price),
            discount_percent=_dec(r.discount_percent),
            min_qty_thung=_dec(r.min_qty_thung),
            applies_to=r.applies_to or "all",
            target=r.target or "",
            valid_from=r.valid_from,
            valid_to=r.valid_to,
            enabled=bool(r.enabled),
            allow_promotions=bool(r.allow_promotions),
            title=r.title or "",
        )
        for r in rows
    ]


def _load_promos(today: date) -> list[Any]:
    rows = frappe.get_all(
        "Vita Promotion",
        filters={"enabled": 1},
        fields=[
            "name", "title", "priority", "percent", "stacking_mode", "max_discount_cap",
            "valid_from", "valid_to",
        ],
        order_by="priority asc, name asc",
    )  # fmt: skip
    return [
        r
        for r in rows
        if not (r.valid_from and today < r.valid_from) and not (r.valid_to and today > r.valid_to)
    ]


def _buyer(customer: str) -> Buyer:
    c = frappe.db.get_value(
        "Customer", customer, ["customer_group", "market_segment"], as_dict=True
    )
    if not c:
        raise OrderInputError(f"customer not found: {customer}")
    return Buyer(group=c.customer_group or "", segment=c.market_segment or "", customer=customer)


def _list_price(item: str) -> Decimal:
    p = frappe.db.get_value(
        "Item Price", {"item_code": item, "price_list": LIST_PRICE_LIST}, "price_list_rate"
    )
    if p is None:
        raise OrderInputError(f"no list price for {item}")
    return _dec(p)


def _cost(item: str) -> Decimal | None:
    v = frappe.db.get_value("Item", item, "valuation_rate")
    return _dec(v) if v else None


def price_lines(
    customer: str,
    lines: Sequence[dict[str, Any]],
    *,
    can_override_price: bool,
    can_view_cost: bool,
    today: date | None = None,
) -> dict[str, Any]:
    """Tính giá từng dòng. Không ghi DB (dùng chung cho price_for_order / simulate_order)."""
    today = today or date.today()
    buyer = _buyer(customer)
    promos = _load_promos(today)
    out: list[dict[str, Any]] = []
    total = Decimal(0)
    for ln in lines:
        item = str(ln["item"])
        qty = _dec(ln["qty_tui"])
        if qty <= 0:
            raise OrderInputError(f"qty must be positive for {item}")
        base = select_price(_list_price(item), _load_rules(item), qty, buyer, today)
        final = base.unit_price
        applied: tuple[str, ...] = ()
        capped = floored = False
        cost = _cost(item)
        if promos and (base.rule is None or base.rule.allow_promotions):
            res = promo_stack.stack_percent(
                base.unit_price,
                [
                    promo_stack.PercentPromo(p.name, int(p.priority or 0), _dec(p.percent))
                    for p in promos
                ],
                mode=promos[0].stacking_mode or promo_stack.COMPOUNDING,
                max_discount_cap=min(_dec(p.max_discount_cap, "50") for p in promos),
                cost=cost,
                can_override_price=can_override_price,
            )
            final, applied = res.final_price, res.applied
            capped, floored = res.capped, res.floored
        amount = final * qty
        total += amount
        row: dict[str, Any] = {
            "item": item,
            "qty_tui": str(qty),
            "unit_price": str(final),
            "amount": str(amount),
            "rule": base.rule.title if base.rule else None,
            "promotions": list(applied),
            "capped": capped,
            "floored": floored,
        }
        if can_view_cost:
            row["cost"] = str(cost) if cost is not None else None
        out.append(row)
    return {"lines": out, "total": str(total)}
