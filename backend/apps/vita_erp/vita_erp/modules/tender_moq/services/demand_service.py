"""Hàng đợi Nhu cầu Mua hợp nhất: Đơn gọi thiếu + Nối kho Min/Max, thao tác Thủ kho và Người mua.

Quyền: Thủ kho "Xác nhận tồn thực tế" = `lock_unlock` trên mod_tender_moq; Người mua (Sinh PO / Đưa vào rổ /
Trình duyệt Air) = `submit` trên mod_tender_moq + `create` trên mod_purchase; duyệt Air = `approve` (bốn mắt).
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import demand as dm
from ..domain.errors import DemandStateError
from ..domain.forecast_minmax import MTS, forecast_qty, reorder_qty
from ..domain.shelf_life_fefo import Requirement
from ..domain.tower import proactive_qty
from . import common as c
from . import pool_hub_service as hub
from .logic import to_dec

CLOSED = ("CANCELLED", "RECEIVED")


def _lock(name: str) -> Any:
    try:
        return frappe.get_doc(c.DEMAND, name, for_update=True)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"nhu cầu {name} không tồn tại") from e


def _warehouse_branch(warehouse: str) -> str | None:
    if not warehouse:
        return None
    v = frappe.db.get_value("Warehouse", warehouse, "branch")
    return str(v) if v else None


# ------------------------------------------------------------------ dự báo ròng chống đặt trùng
def forecast_parts(item: str, exclude: str | None = None) -> dict[str, Decimal]:
    """Các thành phần của Q_forecast (mọi số Decimal). `exclude` = dòng nhu cầu đang xét (không tự đếm chính nó)."""
    eligible = c.item_stock(
        item, Requirement(delivery_date=c.today(), require_full_compliance=False)
    ).eligible
    open_rows = frappe.get_all(
        c.DEMAND,
        filters={"item": item, "status": ["in", list(dm.OPEN_STATES)]},
        fields=["name", "qty"],
        limit_page_length=500,
    )
    open_qty = sum((to_dec(r.qty) for r in open_rows if r.name != exclude), Decimal(0))
    pos = frappe.get_all(
        c.PO, filters={"item": item, "status": "Submitted"}, fields=["qty"], limit_page_length=500
    )
    incoming = sum((to_dec(r.qty) for r in pos), Decimal(0))
    open_pools = {
        p.name
        for p in frappe.get_all(
            c.POOL, filters={"locked": 0}, fields=["name"], limit_page_length=500
        )
    }
    plines = frappe.get_all(
        c.POOL_LINE,
        filters={"item": item},
        fields=[
            "pool",
            "participant",
            "participant_type",
            "commitment_status",
            "qty",
            "fob_value",
            "weight_kg",
            "volume_cbm",
        ],
        limit_page_length=1000,
    )
    proactive = proactive_qty(hub.line_val(r) for r in plines if r.pool in open_pools)
    colines = frappe.get_all(
        c.CALL_OFF_LINE,
        filters={"item": item},
        fields=["call_off", "qty", "allocated_qty"],
        limit_page_length=2000,
    )
    pending = {
        x.name
        for x in frappe.get_all(
            c.CALL_OFF,
            filters={"status": "Open", "allocation_status": "RECEIVED"},
            fields=["name"],
            limit_page_length=2000,
        )
    }
    unreserved = sum((to_dec(r.qty) for r in colines if r.call_off in pending), Decimal(0))
    return {
        "eligible": eligible,
        "incoming": incoming,
        "open": open_qty,
        "proactive": proactive,
        "unreserved": unreserved,
    }


def forecast_of(parts: dict[str, Decimal]) -> Decimal:
    return forecast_qty(
        parts["eligible"], parts["incoming"], parts["open"], parts["proactive"], parts["unreserved"]
    )


def _snapshot(parts: dict[str, Decimal], extra: dict[str, Any]) -> str:
    return json.dumps(
        {**{k: c.s(v) for k, v in parts.items()}, "forecast": c.s(forecast_of(parts)), **extra}
    )


# ------------------------------------------------------------------ tạo nhu cầu
def _sla_fields(item: str, required: date | None) -> dict[str, Any]:
    if required is None:
        return {"sla_risk_level": "", "recommended_mode": ""}
    sla, default = c.sla_for(item, required, c.today())
    return {
        "sla_risk_level": sla.level,
        "slack_sea": sla.slack_sea,
        "slack_air": sla.slack_air,
        "latest_po_sea": sla.latest_po_sea,
        "latest_po_air": sla.latest_po_air,
        "recommended_mode": sla.recommended_mode,
        "_default_lead": default,
    }


def create_shortage_demand(
    *,
    item: str,
    qty: Decimal,
    call_off: str,
    tender: str,
    required: date,
    department: str | None,
    branch: str | None,
) -> str:
    """Sinh (hoặc cập nhật) nhu cầu mua cho phần thiếu của một dòng đơn gọi. Idempotent theo (đơn gọi, mặt hàng)."""
    if qty <= 0:
        raise InvalidArgumentError("Phần thiếu phải lớn hơn 0.")
    sla = _sla_fields(item, required)
    default_lead = sla.pop("_default_lead", True)
    rule = c.rule_for(item)
    wh = (rule.warehouse if rule else "") or ""
    vals = {
        "item": item, "warehouse": wh, "qty": float(qty), "source": dm.SOURCE_CALL_OFF, "call_off": call_off, "tender": tender,
        "required_date": required, "status": dm.OPEN, **sla,
        "department": department, "branch": _warehouse_branch(wh) or branch,
        "forecast_json": json.dumps({"default_lead_time": default_lead}),
    }  # fmt: skip
    old = frappe.get_all(
        c.DEMAND,
        filters={"call_off": call_off, "item": item, "status": ["in", list(dm.OPEN_STATES)]},
        pluck="name",
        limit_page_length=1,
    )
    if old:
        doc = frappe.get_doc(c.DEMAND, old[0])
        doc.update(vals)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": c.DEMAND, **vals})
        doc.insert(ignore_permissions=True)
    return str(doc.name)


# ------------------------------------------------------------------ hàng đợi
def _perm(act: str, d: Any) -> bool:
    if act == dm.ACT_VERIFY:
        return c.allowed(c.MODULE, "lock_unlock", d)
    if act == dm.ACT_APPROVE_AIR:
        return c.allowed(c.MODULE, "approve", d)
    return c.allowed(c.MODULE, "submit", d) and c.allowed(c.PURCHASE_MODULE, "create")


def _row(d: Any, moq: Decimal) -> dict[str, Any]:
    qty = to_dec(d.qty)
    acts = dm.next_actions(d.status, d.sla_risk_level or "", d.recommended_mode or "", qty, moq)
    return {
        "name": d.name, "item": d.item, "warehouse": d.warehouse or "", "qty": c.s(qty), "source": d.source, "call_off": d.call_off or "",
        "tender": d.tender or "", "required_date": str(d.required_date) if d.required_date else None, "status": d.status,
        "warehouse_verified": bool(d.warehouse_verified), "verified_qty": c.s(to_dec(d.verified_qty)) if d.warehouse_verified else None,
        "light": d.sla_risk_level or "NONE", "slack_sea": d.slack_sea, "slack_air": d.slack_air, "mode": d.recommended_mode or "",
        "latest_po_sea": str(d.latest_po_sea) if d.latest_po_sea else None, "pool": d.pool or "", "po_reference": d.po_reference or "",
        "moq": c.s(moq), "actions": [{"key": a, "allowed": _perm(a, d)} for a in acts],
    }  # fmt: skip


def queue() -> dict[str, Any]:
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    rows = c.visible_rows(
        frappe.get_all(
            c.DEMAND,
            filters={"status": ["not in", list(CLOSED)]},
            fields=[
                "name",
                "item",
                "warehouse",
                "qty",
                "source",
                "call_off",
                "tender",
                "required_date",
                "status",
                "warehouse_verified",
                "verified_qty",
                "sla_risk_level",
                "slack_sea",
                "slack_air",
                "recommended_mode",
                "latest_po_sea",
                "pool",
                "po_reference",
                "department",
                "branch",
                "owner",
                "creation",
            ],
            order_by="creation desc",
            limit_page_length=500,
        )
    )
    names = c.item_names(r.item for r in rows)
    moq = {}
    for r in rows:
        if r.item not in moq:
            rule = c.rule_for(r.item)
            moq[r.item] = to_dec(rule.moq_qty) if rule else Decimal(0)
    out = [{**_row(r, moq[r.item]), "item_name": names.get(r.item, r.item)} for r in rows]
    out.sort(
        key=lambda x: (
            {"RED": 0, "YELLOW": 1, "GREEN": 2}.get(x["light"], 3),
            x["required_date"] or "9999",
        )
    )
    return {
        "rows": out,
        "counts": {
            "open": sum(1 for r in out if r["status"] == dm.OPEN),
            "verified": sum(1 for r in out if r["status"] == dm.VERIFIED),
            "air": sum(1 for r in out if r["status"] == dm.AIR_APPROVAL),
            "call_off": sum(1 for r in out if r["source"] == dm.SOURCE_CALL_OFF),
            "min_max": sum(1 for r in out if r["source"] == dm.SOURCE_MIN_MAX),
        },
        "caps": {
            "warehouse": c.allowed(c.MODULE, "lock_unlock"),
            "buyer": c.allowed(c.MODULE, "submit") and c.allowed(c.PURCHASE_MODULE, "create"),
            "approver": c.allowed(c.MODULE, "approve"),
        },
    }


# ------------------------------------------------------------------ Thủ kho: xác nhận tồn thực tế
def verify_stock(demand: str, actual_qty: Any = None) -> dict[str, Any]:
    d0 = frappe.get_doc(c.DEMAND, demand)
    check(c.MODULE, "lock_unlock", c.rec_of(d0))
    d = _lock(demand)
    if d.status != dm.OPEN:
        raise DemandStateError(f"Chỉ xác nhận tồn cho nhu cầu đang chờ (hiện {d.status}).")
    st = c.item_stock(d.item, Requirement(delivery_date=c.today(), require_full_compliance=False))
    system = st.physical
    actual = to_dec(actual_qty) if actual_qty not in (None, "") else system
    if actual < 0:
        raise InvalidArgumentError("Tồn thực tế không được âm.")
    rule = c.rule_for(d.item)
    qty = to_dec(d.qty)
    cancelled = False
    if d.source == dm.SOURCE_MIN_MAX and rule is not None:
        adj = max(Decimal(0), min(actual, st.eligible + (actual - system)))
        parts = forecast_parts(d.item, exclude=d.name)
        other = parts["incoming"] + parts["open"] + parts["proactive"] - parts["unreserved"]
        need = dm.verified_need(
            d.source, qty, adj, other, to_dec(rule.reorder_level), to_dec(rule.max_qty)
        )
        cancelled = need <= 0
        qty = need
    d.db_set(
        {
            "verified_qty": float(actual),
            "warehouse_verified": 1,
            "verified_by": frappe.session.user,
            "verified_on": c.now(),
            "qty": float(qty),
            "status": dm.CANCELLED if cancelled else dm.VERIFIED,
        }
    )
    write_audit(
        c.DEMAND,
        d.name,
        "verify_stock",
        {"actual": str(actual), "system": str(system), "cancelled": cancelled},
    )
    return {
        "name": d.name,
        "status": dm.CANCELLED if cancelled else dm.VERIFIED,
        "qty": c.s(qty),
        "system_on_hand": c.s(system),
        "actual": c.s(actual),
        "variance": c.s(actual - system),
    }


# ------------------------------------------------------------------ Người mua
def _buyer_guard(d: Any) -> None:
    check(c.MODULE, "submit", c.rec_of(d))
    check(c.PURCHASE_MODULE, "create")


def _unit_cost(item: str) -> Decimal:
    v = frappe.db.get_value("Item", item, "valuation_rate")
    return to_dec(v)


def _make_po(d: Any, mode: str) -> Any:
    rule = c.rule_for(d.item)
    qty = to_dec(d.qty)
    po = frappe.get_doc(
        {
            "doctype": c.PO, "supplier": (rule.supplier if rule else "") or "", "item": d.item, "qty": float(qty),
            "amount": float(qty * _unit_cost(d.item)), "shipping_mode": mode, "demand": d.name, "status": "Submitted",
            "lines_json": json.dumps([{"item": d.item, "qty": c.s(qty), "demand": d.name}]),
            "department": d.department, "branch": d.branch,
        }
    )  # fmt: skip
    po.insert(ignore_permissions=True)
    d.db_set({"status": dm.PO_CREATED, "po_reference": po.name})
    return po


def create_po(demand: str) -> dict[str, Any]:
    d0 = frappe.get_doc(c.DEMAND, demand)
    _buyer_guard(d0)
    d = _lock(demand)
    rule = c.rule_for(d.item)
    moq = to_dec(rule.moq_qty) if rule else Decimal(0)
    allowed = dm.next_actions(
        d.status, d.sla_risk_level or "", d.recommended_mode or "", to_dec(d.qty), moq
    )
    if dm.ACT_PO not in allowed:
        raise DemandStateError(
            "Không sinh PO ngay được: chưa xác nhận tồn, dưới MOQ (đưa vào rổ gom) hoặc cần trình duyệt Air."
        )
    mode = d.recommended_mode or "SEA"
    po = _make_po(d, mode)
    write_audit(c.DEMAND, d.name, "create_po", {"po": po.name, "mode": mode})
    return {"name": d.name, "po": po.name, "status": dm.PO_CREATED, "shipping_mode": mode}


def add_to_pool(demand: str, pool: str = "") -> dict[str, Any]:
    d0 = frappe.get_doc(c.DEMAND, demand)
    _buyer_guard(d0)
    d = _lock(demand)
    rule = c.rule_for(d.item)
    moq = to_dec(rule.moq_qty) if rule else Decimal(0)
    if dm.ACT_POOL not in dm.next_actions(
        d.status, d.sla_risk_level or "", d.recommended_mode or "", to_dec(d.qty), moq
    ):
        raise DemandStateError(
            "Không đưa vào rổ gom được: chưa xác nhận tồn hoặc cần trình duyệt Air."
        )
    p = hub.place_demand(d, rule, pool)
    d.db_set({"status": dm.IN_POOL, "pool": p.name})
    write_audit(c.DEMAND, d.name, "add_to_pool", {"pool": p.name})
    return {"name": d.name, "pool": p.name, "status": dm.IN_POOL}


def submit_air(demand: str) -> dict[str, Any]:
    d0 = frappe.get_doc(c.DEMAND, demand)
    _buyer_guard(d0)
    d = _lock(demand)
    if dm.ACT_AIR not in dm.next_actions(
        d.status, d.sla_risk_level or "", d.recommended_mode or "", to_dec(d.qty), Decimal(0)
    ):
        raise DemandStateError(
            "Chỉ trình duyệt Air khi đã xác nhận tồn và đèn Đỏ gợi ý đường hàng không."
        )
    d.db_set("status", dm.AIR_APPROVAL)
    write_audit(c.DEMAND, d.name, "submit_air", {})
    return {"name": d.name, "status": dm.AIR_APPROVAL}


def approve_air(demand: str) -> dict[str, Any]:
    d0 = frappe.get_doc(c.DEMAND, demand)
    check(
        c.MODULE, "approve", c.rec_of(d0)
    )  # bốn mắt: người tạo không tự duyệt (rbac SELF_APPROVAL)
    check(c.PURCHASE_MODULE, "create")
    d = _lock(demand)
    if d.status != dm.AIR_APPROVAL:
        raise DemandStateError("Nhu cầu chưa ở bước chờ duyệt Air.")
    po = _make_po(d, "AIR")
    write_audit(c.DEMAND, d.name, "approve_air", {"po": po.name})
    return {"name": d.name, "po": po.name, "status": dm.PO_CREATED, "shipping_mode": "AIR"}


# ------------------------------------------------------------------ tender_auto_reorder
def _required_for(rule: Any) -> date | None:
    if rule.required_date:
        v = rule.required_date
        return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    return None


def scan(today: date | None = None) -> dict[str, Any]:
    """Quét mặt hàng MTS_MIN_MAX; Q_forecast < Min thì sinh MỘT nhu cầu MIN_MAX_TRIGGER = Max - Q_forecast.

    Idempotent: nhu cầu đang mở nằm trong Q_forecast nên lần quét sau không sinh thêm. MTO_TENDER bị bỏ qua.
    """
    created: list[str] = []
    skipped = 0
    for r in frappe.get_all(
        c.RULE,
        filters={"strategy": MTS},
        fields=[
            "name",
            "item",
            "warehouse",
            "reorder_level",
            "max_qty",
            "required_date",
            "department",
            "branch",
        ],
        limit_page_length=500,
    ):
        parts = forecast_parts(r.item)
        fc = forecast_of(parts)
        need = reorder_qty(MTS, fc, to_dec(r.reorder_level), to_dec(r.max_qty))
        if need <= 0:
            skipped += 1
            continue
        assert_invariant(need + fc == to_dec(r.max_qty), "min_max.order_up_to_max")
        req = _required_for(r)
        sla = _sla_fields(r.item, req)
        default_lead = sla.pop("_default_lead", True)
        doc = frappe.get_doc(
            {
                "doctype": c.DEMAND, "item": r.item, "warehouse": r.warehouse or "", "qty": float(need), "source": dm.SOURCE_MIN_MAX,
                "required_date": req, "status": dm.OPEN, **sla, "department": r.department, "branch": _warehouse_branch(r.warehouse or "") or r.branch,
                "forecast_json": _snapshot(parts, {"default_lead_time": default_lead}),
            }
        )  # fmt: skip
        doc.insert(ignore_permissions=True)
        created.append(str(doc.name))
    return {"created": created, "skipped": skipped}


def tender_auto_reorder() -> None:
    """Scheduler hàng ngày: bỏ qua im lặng khi module tắt (hook doc_events/scheduler phải tự kiểm cờ)."""
    if not c.module_on(c.MODULE):
        return
    scan()


def run_auto_reorder() -> dict[str, Any]:
    check(c.MODULE, "create", c.rbac.Record(owner=frappe.session.user))
    return scan()
