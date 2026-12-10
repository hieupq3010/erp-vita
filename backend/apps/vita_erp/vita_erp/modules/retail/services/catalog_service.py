"""Trình soạn khuyến mại + bảng giá niêm yết, lịch sử giá (ORM Frappe; kiểm hợp lệ ở domain.catalog)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import catalog as cg
from vita_erp.modules.retail.domain import promo_stack as ps
from vita_erp.modules.retail.domain.promo_stack import PercentPromo
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ._base import MODULE, dec, get_doc, j, record_of_doc, scope_of, today, visible

PROMO = "Vita Promotion"
HISTORY = "Vita Price History"
LIST_PRICE_LIST = "Standard Selling"
PF = ["name", "title", "percent", "stacking_mode", "max_discount_cap", "priority", "valid_from", "valid_to", "enabled", "accumulation_tiers_json", "owner", "department", "branch", "modified"]  # fmt: skip


def _d(v: Any) -> Any:
    return frappe.utils.getdate(v) if v else None


def _promo_row(r: Any) -> dict[str, Any]:
    ph = cg.phase(bool(r.enabled), _d(r.valid_from), _d(r.valid_to), today())
    return {
        **{k: r.get(k) for k in PF},
        "phase": ph,
        "percent": str(dec(r.percent)),
        "max_discount_cap": str(dec(r.max_discount_cap, "50")),
    }


def list_promotions(phase: str = "", search: str = "") -> dict[str, Any]:
    check(MODULE, "read")
    rows = visible(
        frappe.get_all(
            PROMO, fields=PF, order_by="priority asc, modified desc", limit_page_length=500
        )
    )
    out = [_promo_row(r) for r in rows]
    counts = {p: sum(1 for x in out if x["phase"] == p) for p in cg.PHASES}
    needle = search.strip().lower()[:80]
    out = [
        x
        for x in out
        if (not phase or x["phase"] == phase)
        and (not needle or needle in f"{x['name']} {x['title']}".lower())
    ]
    return {"rows": out, "counts": counts}


def get_promotion(name: str) -> dict[str, Any]:
    doc = get_doc(PROMO, name)
    check(MODULE, "read", record_of_doc(doc))
    items, tiers = cg.validate_tiers(doc.accumulation_tiers_json or "")
    return {**_promo_row(doc), "items": items or [], "tiers": tiers}


def save_promotion(name: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Tạo (name rỗng) hoặc sửa khuyến mại. Khuyến mại mới ở trạng thái tắt (nháp) cho đến khi bật."""
    clean = cg.validate_promotion(fields)
    if name:
        doc = get_doc(PROMO, name, lock=True)
        check(MODULE, "write", record_of_doc(doc))
        for k, v in clean.items():
            doc.set(k, v)
        doc.save(ignore_permissions=True)
        write_audit(PROMO, name, "update", {"title": clean["title"]})
        return {"name": name}
    check(MODULE, "create")
    doc = frappe.get_doc({"doctype": PROMO, **clean, "enabled": 0, **scope_of()}).insert(
        ignore_permissions=True
    )
    write_audit(PROMO, doc.name, "create", {"title": clean["title"]})
    return {"name": doc.name}


def promotion_action(name: str, action: str) -> dict[str, Any]:
    doc = get_doc(PROMO, name, lock=True)
    if action not in ("enable", "disable"):
        raise InvalidArgumentError("unknown action")
    check(
        MODULE, "approve" if action == "enable" else "write", record_of_doc(doc)
    )  # bật khuyến mại = quyền duyệt
    doc.enabled = 1 if action == "enable" else 0
    doc.save(ignore_permissions=True)
    write_audit(PROMO, name, action, {})
    return {"name": name, "enabled": int(doc.enabled)}


def preview_stack(
    price: str, percents: Any, mode: str = ps.COMPOUNDING, cap: str = "50"
) -> dict[str, Any]:
    """Thử luật chồng khuyến mại (không ghi): danh sách [{id, priority, percent}]."""
    check(MODULE, "read")
    promos = [
        PercentPromo(str(p.get("id", i)), int(p.get("priority", 10)), dec(p.get("percent")))
        for i, p in enumerate(j(percents, []))
    ]
    try:
        r = ps.stack_percent(dec(price), promos, mode=mode, max_discount_cap=dec(cap, "50"))
    except ValueError as e:
        raise InvalidArgumentError(str(e)) from e
    return {
        "final_price": str(r.final_price),
        "total_discount": str(r.total_discount),
        "applied": list(r.applied),
        "capped": r.capped,
        "floored": r.floored,
    }


# ---------------------------------------------------------------- bảng giá niêm yết
def list_products(search: str = "", limit: int = 300) -> list[dict[str, Any]]:
    check(MODULE, "read")
    items = frappe.get_all(
        "Item",
        fields=["name", "item_name", "item_group", "stock_uom"],
        order_by="name asc",
        limit_page_length=min(int(limit), 1000),
    )
    prices = {
        p.item_code: p
        for p in frappe.get_all(
            "Item Price",
            filters={"price_list": LIST_PRICE_LIST},
            fields=["name", "item_code", "price_list_rate", "modified"],
            limit_page_length=100000,
        )
    }
    rules: dict[str, int] = {}
    for r in frappe.get_all(
        "Vita Price Rule", filters={"enabled": 1}, fields=["item"], limit_page_length=100000
    ):
        rules[r.item] = rules.get(r.item, 0) + 1
    needle = search.strip().lower()[:80]
    out = []
    for it in items:
        if needle and needle not in f"{it.name} {it.get('item_name') or ''}".lower():
            continue
        pr = prices.get(it.name)
        out.append(
            {
                "item": it.name,
                "item_name": it.get("item_name") or it.name,
                "item_group": it.get("item_group"),
                "uom": it.get("stock_uom"),
                "price": str(dec(pr.price_list_rate)) if pr else None,
                "price_modified": pr.modified if pr else None,
                "rules": rules.get(it.name, 0),
            }
        )
    return out


def save_price(item: str, price: str, reason: str = "") -> dict[str, Any]:
    """Đặt/sửa giá niêm yết (Standard Selling) và ghi lịch sử. Cần quyền `override_price`."""
    check(MODULE, "override_price")
    if not frappe.db.exists("Item", item):
        raise NotFoundError(f"Item {item} not found")
    new = cg.validate_price(price)
    cur = frappe.db.get_value(
        "Item Price",
        {"item_code": item, "price_list": LIST_PRICE_LIST},
        ["name", "price_list_rate"],
        as_dict=True,
    )
    old = dec(cur.price_list_rate) if cur else None
    if old == new:
        return {"item": item, "price": str(new), "changed": False}
    if cur:
        frappe.db.set_value("Item Price", cur.name, "price_list_rate", str(new))
    else:
        frappe.get_doc(
            {
                "doctype": "Item Price",
                "item_code": item,
                "price_list": LIST_PRICE_LIST,
                "price_list_rate": str(new),
            }
        ).insert(ignore_permissions=True)
    frappe.get_doc(
        {
            "doctype": HISTORY,
            "item": item,
            "old_price": str(old) if old is not None else "0",
            "new_price": str(new),
            "reason": reason.strip()[:300],
            "price_list": LIST_PRICE_LIST,
            **scope_of(),
        }
    ).insert(ignore_permissions=True)
    write_audit("Item", item, "price_change", {"old": str(old), "new": str(new)})
    return {
        "item": item,
        "price": str(new),
        "old": str(old) if old is not None else None,
        "changed": True,
    }


def price_history(item: str, limit: int = 100) -> list[dict[str, Any]]:
    check(MODULE, "read")
    rows = visible(
        frappe.get_all(
            HISTORY,
            filters={"item": item},
            fields=[
                "name",
                "old_price",
                "new_price",
                "reason",
                "owner",
                "creation",
                "department",
                "branch",
            ],
            order_by="creation desc",
            limit_page_length=min(int(limit), 500),
        )
    )
    return [
        {
            "name": r.name,
            "old_price": str(dec(r.old_price)),
            "new_price": str(dec(r.new_price)),
            "reason": r.reason,
            "by": r.owner,
            "at": r.creation,
        }
        for r in rows
    ]
