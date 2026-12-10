"""Gói định kỳ: kế hoạch giao theo kỳ, bỏ qua kỳ, job tạo đơn nháp mỗi ngày (ORM Frappe)."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import order_stage as os_
from vita_erp.modules.retail.domain import subscription as sb
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, record_of, write_audit

from . import order_service, payout_service
from ._base import MODULE, get_doc, j, need, record_of_doc, scope_of, today, visible

PLAN = "Vita Subscription Plan"
FIELDS = ["name", "customer", "title", "items_json", "frequency", "every_n_days", "start_date", "end_date", "next_run", "anchor_day", "status", "last_order", "skip_next", "payment_mode", "owner", "department", "branch", "modified"]  # fmt: skip


def _items(raw: Any) -> list[dict[str, str]]:
    items = j(raw, [])
    if not isinstance(items, list) or not items:
        raise InvalidArgumentError("plan needs at least one item")
    out = []
    for it in items:
        item, qty = (
            str((it or {}).get("item", "")).strip(),
            str((it or {}).get("qty_tui", "")).strip(),
        )
        try:
            ok = Decimal(qty) > 0
        except InvalidOperation:
            ok = False
        if not item or not ok:
            raise InvalidArgumentError("each item needs a name and a positive qty_tui")
        out.append({"item": item, "qty_tui": qty})
    return out


def create_plan(
    customer: str,
    title: str,
    items: Any,
    frequency: str,
    start_date: str,
    every_n_days: int = 7,
    end_date: str = "",
    payment_mode: str = os_.COD,
) -> dict[str, Any]:
    check(MODULE, "create")
    check(MODULE, "read", record_of("Customer", customer, scope_fields=()))
    start = frappe.utils.getdate(start_date)
    end = frappe.utils.getdate(end_date) if end_date else None
    sb.validate(frequency, int(every_n_days), start, end)
    if payment_mode not in os_.PAYMENT_MODES:
        raise InvalidArgumentError("unknown payment_mode")
    doc = frappe.get_doc({
        "doctype": PLAN, "customer": customer, "title": need(title, "title")[:140], "items_json": json.dumps(_items(items), ensure_ascii=False),
        "frequency": frequency, "every_n_days": int(every_n_days), "start_date": start, "end_date": end, "next_run": start,
        "anchor_day": start.day, "status": sb.ACTIVE, "payment_mode": payment_mode, **scope_of(),
    }).insert(ignore_permissions=True)  # fmt: skip
    write_audit(PLAN, doc.name, "create", {"customer": customer})
    return {"name": doc.name, "next_run": str(start)}


def list_plans(status: str = "", search: str = "", limit: int = 300) -> list[dict[str, Any]]:
    check(MODULE, "read")
    flt = {"status": status} if status else {}
    rows = visible(
        frappe.get_all(
            PLAN,
            filters=flt,
            fields=FIELDS,
            order_by="next_run asc",
            limit_page_length=min(int(limit), 1000),
        )
    )
    needle = search.strip().lower()[:80]
    return [
        {**r, "items": j(r.items_json, [])}
        for r in rows
        if not needle or needle in f"{r.name} {r.customer} {r.title}".lower()
    ]


def plan_action(name: str, action: str) -> dict[str, Any]:
    doc = get_doc(PLAN, name, lock=True)
    check(MODULE, "write", record_of_doc(doc))
    if doc.status == sb.ENDED:
        raise InvalidArgumentError("plan already ended")
    if action == "pause":
        doc.status = sb.PAUSED
    elif action == "resume":
        doc.status = sb.ACTIVE
    elif action == "end":
        doc.status = sb.ENDED
    elif action == "skip":
        doc.skip_next = 1
    elif action == "unskip":
        doc.skip_next = 0
    else:
        raise InvalidArgumentError("unknown action")
    doc.save(ignore_permissions=True)
    write_audit(PLAN, name, action, {})
    return {"name": name, "status": doc.status, "skip_next": int(doc.skip_next or 0)}


def run_due(*, system: bool = False) -> dict[str, Any]:
    """Tạo đơn nháp (NEW) cho kế hoạch đến hạn rồi dời `next_run`; idempotent theo (kế hoạch, kỳ)."""
    if not system:
        check(MODULE, "approve")
    elif not payout_service.module_enabled():
        return {"created": 0, "skipped": 0}
    t = today()
    created = skipped = 0
    for r in frappe.get_all(
        PLAN,
        filters={"status": sb.ACTIVE, "next_run": ["<=", t]},
        fields=["name"],
        limit_page_length=5000,
    ):
        doc = get_doc(PLAN, r.name, lock=True)
        end = frappe.utils.getdate(doc.end_date) if doc.end_date else None
        due = frappe.utils.getdate(doc.next_run)
        # catch-up: mọi kỳ đã đến hạn tới hôm nay, mỗi kỳ một đơn (idempotent)
        while sb.is_due(doc.status, due, end, t):
            if doc.skip_next:
                doc.skip_next, skipped = 0, skipped + 1
            else:
                key = f"sub:{doc.name}:{due.isoformat()}"
                try:
                    res = order_service.create_order(
                        doc.customer,
                        j(doc.items_json, []),
                        doc.payment_mode,
                        "0",
                        "",
                        "",
                        source_key=key,
                        system=True,
                    )
                    doc.last_order = res["name"]
                    created += 0 if res.get("existing") else 1
                except NotFoundError:
                    break
                except (
                    Exception
                ) as e:  # một kế hoạch lỗi (hết giá/khách) không chặn các kế hoạch khác
                    frappe.log_error(f"subscription {doc.name} {due}: {e}")
                    break
            due = sb.next_after(
                due, doc.frequency, int(doc.every_n_days or 1), int(doc.anchor_day or 0) or None
            )
            doc.next_run = due
        if end is not None and due > end:
            doc.status = sb.ENDED
        doc.save(ignore_permissions=True)
    return {"created": created, "skipped": skipped}
