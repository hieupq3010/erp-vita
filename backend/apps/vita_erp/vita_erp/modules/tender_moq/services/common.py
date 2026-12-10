"""Tiện ích dùng chung cho các màn Thầu/MOQ (G072): tên DocType, quyền, thời gian, tồn kho theo mặt hàng."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.frappe_api import action_predicate, can, requested_modules

from ..domain.lead_time_sla import LeadTimes, SlaResult, evaluate_sla
from ..domain.minmax_suggest import HISTORY_WEEKS, weekly_buckets
from ..domain.shelf_life_fefo import Batch, Requirement, evaluate_batch
from . import stock_service as stock
from .logic import build_batches

MODULE = "mod_tender_moq"
PURCHASE_MODULE = "mod_purchase"
AI_MODULE = "mod_ai_copilot"

TENDER = "Vita Tender"
TENDER_ITEM = "Vita Tender Item"
TENDER_DOC = "Vita Tender Document"
TENDER_DELIVERY = "Vita Tender Delivery"
CALL_OFF = "Vita Tender Call Off"
CALL_OFF_LINE = "Vita Call Off Line"
ANNEX = "Vita Tender Annex"
RULE = "Vita Replenish Rule"
DEMAND = "Vita Demand Request"
PO = "Vita Tender PO"
POOL = "Vita Purchase Pool"
POOL_LINE = "Vita Pool Line"
LEDGER = "Vita Landed Cost Entry"
RESERVATION = "Vita Stock Reservation"

# Lead time mặc định khi mặt hàng chưa có quy tắc Min/Max (theo vita_tender_moq.md mục 3).
DEFAULT_LEAD = LeadTimes(
    production=7, transit_sea=25, transit_air=5, customs_qc=5, internal_buffer=2
)


def today() -> date:
    return frappe.utils.getdate()


def now() -> datetime:
    return frappe.utils.now_datetime()


def s(d: Decimal) -> str:
    """Decimal -> chuỗi gọn (50 chứ không 50.0000)."""
    return format(d.normalize(), "f") if d == d.to_integral_value() else str(d)


def rec_of(row: Any) -> rbac.Record:
    return rbac.Record(
        owner=getattr(row, "owner", None) or frappe.session.user,
        department=getattr(row, "department", None),
        branch=getattr(row, "branch", None),
    )


def visible_rows(rows: Iterable[Any], action: str = "read") -> list[Any]:
    """Lọc danh sách theo phạm vi dữ liệu của người gọi (không ném lỗi)."""
    ok: Callable[[rbac.Record | None], bool] = action_predicate(MODULE, action)
    return [r for r in rows if ok(rec_of(r))]


def module_on(module: str) -> bool:
    return bool(registry.effective_state(requested_modules()).get(module, False))


def allowed(module: str, action: str, row: Any = None) -> bool:
    return can(module, action, rec_of(row) if row is not None else None)


def item_names(items: Iterable[str]) -> dict[str, str]:
    wanted = sorted({i for i in items if i})
    if not wanted:
        return {}
    rows = frappe.get_all(
        "Item",
        filters={"name": ["in", wanted]},
        fields=["name", "item_name"],
        limit_page_length=len(wanted),
    )
    return {r.name: (r.item_name or r.name) for r in rows}


def rule_for(item: str) -> Any | None:
    """Quy tắc Min/Max của mặt hàng (ưu tiên quy tắc có lead time)."""
    rows = frappe.get_all(
        RULE,
        filters={"item": item},
        fields=[
            "name",
            "item",
            "warehouse",
            "strategy",
            "reorder_level",
            "max_qty",
            "lead_production",
            "lead_transit_sea",
            "lead_transit_air",
            "lead_customs_qc",
            "lead_buffer",
            "moq_qty",
            "supplier",
            "service_level_z",
            "ai_suggested_min",
            "ai_suggested_max",
            "department",
            "branch",
            "owner",
        ],
        order_by="creation asc",
        limit_page_length=20,
    )
    if not rows:
        return None
    return sorted(rows, key=lambda r: -int(r.lead_production or 0))[0]


def lead_times_of(rule: Any | None) -> tuple[LeadTimes, bool]:
    """(lead time, là mặc định?)."""
    if rule is None or not any(
        int(getattr(rule, k) or 0)
        for k in (
            "lead_production",
            "lead_transit_sea",
            "lead_transit_air",
            "lead_customs_qc",
            "lead_buffer",
        )
    ):
        return DEFAULT_LEAD, True
    return LeadTimes(
        int(rule.lead_production or 0),
        int(rule.lead_transit_sea or 0),
        int(rule.lead_transit_air or 0),
        int(rule.lead_customs_qc or 0),
        int(rule.lead_buffer or 0),
    ), False


def sla_for(item: str, required: date, on: date) -> tuple[SlaResult, bool]:
    lt, default = lead_times_of(rule_for(item))
    return evaluate_sla(required, on, lt), default


@dataclass(frozen=True)
class ItemStock:
    physical: Decimal  # mọi lô còn tồn (chưa trừ giữ chỗ)
    held: Decimal  # đã giữ cho đơn khác
    eligible: Decimal  # đạt chuẩn Date + CO/CQ tại ngày giao, đã trừ giữ chỗ
    batches: list[Batch]


def item_stock(item: str, req: Requirement) -> ItemStock:
    """Tồn một mặt hàng tại ngày giao theo chuẩn của thầu (đọc không khoá)."""
    rows = stock._batch_rows(item, lock=False)
    reserved = stock._reserved(item, lock=False)
    batches = build_batches(rows, reserved)
    physical = sum((Decimal(str(r["on_hand"])) for r in rows), Decimal(0))
    eligible = sum((b.available for b in batches if not evaluate_batch(b, req)), Decimal(0))
    return ItemStock(physical, sum(reserved.values(), Decimal(0)), eligible, batches)


def weekly_history(item: str, on: date | None = None) -> list[Decimal]:
    """Nhu cầu theo tuần của mặt hàng (12 tuần gần nhất) từ các dòng đơn gọi hàng đã đến ngày giao, không tính đơn huỷ."""
    on = on or today()
    since = on - timedelta(days=HISTORY_WEEKS * 7)
    cos = frappe.get_all(
        CALL_OFF,
        filters={"status": ["!=", "Cancelled"], "delivery_date": ["between", [since, on]]},
        fields=["name", "delivery_date"],
        limit_page_length=5000,
    )
    when = {r.name: r.delivery_date for r in cos}
    if not when:
        return weekly_buckets([], on)
    lines = frappe.get_all(
        CALL_OFF_LINE, filters={"item": item}, fields=["call_off", "qty"], limit_page_length=5000
    )
    events = [
        (_as_date(when[ln.call_off]), Decimal(str(ln.qty or 0)))
        for ln in lines
        if ln.call_off in when
    ]
    return weekly_buckets(events, on)


def _as_date(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
