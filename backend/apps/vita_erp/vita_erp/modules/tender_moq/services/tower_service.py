"""Màn Thầu/MOQ: Control Tower, hợp đồng thầu + phụ lục, gọi hàng + Lot Inspector, nối kho Min/Max
+ đèn Lead Time, rổ gom MOQ + sổ mua chung Landed Cost (Largest Remainder)."""

# ruff: noqa: E501
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import tower
from ..domain.contract_quota import apply_annex, quota_breakdown
from ..domain.forecast_minmax import MTS, forecast_qty, reorder_qty
from ..domain.lead_time_sla import LeadTimes, evaluate_sla
from ..domain.moq_copurchase import (
    CostLine,
    PoolLine,
    allocate_shared_cost,
    can_lock_pool,
    moq_met,
)
from ..domain.shelf_life_fefo import Requirement, allocate, evaluate_batch, explain_batch
from . import stock_service as stock
from .logic import build_batches, build_requirement, parse_date, to_dec
from .tender_service import TENDER, _inv, _lock_tender, _record

MODULE = "mod_tender_moq"
CALL_OFF = "Vita Tender Call Off"
ANNEX = "Vita Tender Annex"
RULE = "Vita Replenish Rule"
POOL = "Vita Purchase Pool"
POOL_LINE = "Vita Pool Line"
LEDGER = "Vita Landed Cost Entry"

REASON_TEXT = {
    "EXPIRED_AT_DELIVERY": "Lô đã hết hạn tại ngày giao",
    "EXPIRY_BELOW_MONTHS": "Hạn dùng còn lại tại ngày giao ngắn hơn số tháng yêu cầu",
    "EXPIRY_BELOW_RATIO": "Hạn dùng còn lại tại ngày giao thấp hơn tỷ lệ tối thiểu của vòng đời",
    "MISSING_CO": "Chưa xác minh CO",
    "MISSING_CQ": "Chưa xác minh CQ",
    "MISSING_REG_NO": "Thiếu số đăng ký lưu hành",
}


def _rec() -> rbac.Record:
    return rbac.Record(owner=frappe.session.user)


def _today() -> date:
    return frappe.utils.getdate()


def _s(d: Decimal) -> str:
    return format(d.normalize(), "f") if d == d.to_integral_value() else str(d)


# ------------------------------------------------------------------ Control Tower
def _quota_of(t: Any) -> dict[str, Decimal]:
    return quota_breakdown(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
    )


def control_tower() -> dict[str, Any]:
    check(MODULE, "read", _rec())
    today = _today()
    tenders = frappe.get_all(
        TENDER,
        fields=[
            "name",
            "tender_name",
            "customer",
            "won_qty",
            "amended_delta",
            "tolerance_percent",
            "called_qty",
            "status",
        ],
        limit_page_length=500,
    )
    open_co = frappe.get_all(
        CALL_OFF,
        filters={"status": "Open"},
        fields=["name", "tender", "qty", "delivery_date"],
        order_by="delivery_date asc",
        limit_page_length=1000,
    )
    by_tender: dict[str, list[Any]] = {}
    for c in open_co:
        by_tender.setdefault(c.tender, []).append(c)
    rows: list[dict[str, Any]] = []
    for t in tenders:
        q = _quota_of(t)
        cos = by_tender.get(t.name, [])
        rows.append({
            "name": t.name, "tender_name": t.tender_name, "customer": t.customer, "status": t.status,
            "effective": _s(q["effective"]), "max_allowed": _s(q["max_allowed"]), "called": _s(to_dec(t.called_qty)),
            "remaining": _s(q["remaining_max"]), "usage_pct": str(q["usage_pct"]), "tone": tower.usage_tone(q["usage_pct"]),
            "open_call_offs": len(cos), "next_delivery": str(cos[0].delivery_date) if cos else None,
        })  # fmt: skip
    due_soon = [
        {
            "name": c.name,
            "tender": c.tender,
            "qty": _s(to_dec(c.qty)),
            "delivery_date": str(c.delivery_date),
            "days": (parse_date(c.delivery_date) - today).days,
        }
        for c in open_co
        if (parse_date(c.delivery_date) - today).days <= 14
    ]
    lead = [r for r in _minmax_rows(today) if r["light"] != "GREEN"]
    pools = [p for p in _pool_rows() if not p["locked"]]
    return {
        "kpi": {
            "tenders": len(rows), "open_call_offs": len(open_co), "due_soon": len(due_soon),
            "usage_critical": sum(1 for r in rows if r["tone"] == "danger"),
            "lead_red": sum(1 for r in lead if r["light"] == "RED"), "pools_near_moq": sum(1 for p in pools if Decimal(p["moq_pct"]) >= tower.POOL_NEAR),
        },
        "tenders": sorted(rows, key=lambda r: -Decimal(r["usage_pct"])),
        "due_soon": due_soon, "lead_alerts": lead, "pools": pools,
    }  # fmt: skip


# ------------------------------------------------------------------ Hợp đồng thầu 4 tab + phụ lục
def contract_detail(tender: str) -> dict[str, Any]:
    t = frappe.get_doc(TENDER, tender)
    check(MODULE, "read", _record(t))
    q = _quota_of(t)
    cos = frappe.get_all(
        CALL_OFF,
        filters={"tender": tender},
        fields=["name", "qty", "delivery_date", "status", "creation"],
        order_by="delivery_date asc",
    )
    annexes = frappe.get_all(
        ANNEX,
        filters={"tender": tender},
        fields=["name", "annex_no", "delta_qty", "signed_on", "note", "owner"],
        order_by="creation asc",
    )
    return {
        "name": t.name, "tender_name": t.tender_name, "customer": t.customer, "status": t.status,
        "won_qty": _s(to_dec(t.won_qty)), "amended_delta": _s(to_dec(t.amended_delta)), "tolerance_percent": _s(to_dec(t.tolerance_percent)),
        "called_qty": _s(to_dec(t.called_qty)),
        "quota": {k: str(v) for k, v in q.items()}, "tone": tower.usage_tone(q["usage_pct"]),
        "call_offs": [{"name": c.name, "qty": _s(to_dec(c.qty)), "delivery_date": str(c.delivery_date), "status": c.status} for c in cos],
        "annexes": [{"name": a.name, "annex_no": a.annex_no, "delta_qty": _s(to_dec(a.delta_qty)), "signed_on": str(a.signed_on) if a.signed_on else None, "note": a.note or "", "by": a.owner} for a in annexes],
    }  # fmt: skip


def _annex(won: Decimal, amended: Decimal, tol: Decimal, called: Decimal, delta: Decimal) -> Decimal:
    try:
        return apply_annex(won, amended, tol, called, delta)
    except ValueError as e:
        raise InvalidArgumentError(f"Phụ lục không hợp lệ: {e}") from e


def simulate_annex(tender: str, delta_qty: Any) -> dict[str, Any]:
    t = frappe.get_doc(TENDER, tender)
    check(MODULE, "read", _record(t))
    d = to_dec(delta_qty)
    new = _annex(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
        d,
    )
    q = quota_breakdown(to_dec(t.won_qty), new, to_dec(t.tolerance_percent), to_dec(t.called_qty))
    return {"simulated": True, "amended_delta": _s(new), **{k: str(v) for k, v in q.items()}}


def add_annex(
    tender: str, annex_no: str, delta_qty: Any, note: str = "", signed_on: str = ""
) -> dict[str, Any]:
    t0 = frappe.get_doc(TENDER, tender)
    check(MODULE, "write", _record(t0))
    if not annex_no.strip():
        raise InvalidArgumentError("Số phụ lục bắt buộc.")
    t = _lock_tender(tender)
    _inv(t, "tender.called_within_ceiling.before")
    d = to_dec(delta_qty)
    new = _annex(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
        d,
    )
    doc = frappe.get_doc(
        {
            "doctype": ANNEX,
            "tender": tender,
            "annex_no": annex_no.strip(),
            "delta_qty": float(d),
            "note": note,
            "signed_on": signed_on or _today(),
            "department": t.department,
            "branch": t.branch,
        }
    )
    doc.insert(ignore_permissions=True)
    t.db_set("amended_delta", float(new))
    _inv(t, "tender.called_within_ceiling.after")
    write_audit(TENDER, tender, "annex", {"annex": annex_no, "delta": str(d)})
    return {"name": doc.name, "amended_delta": _s(new)}


# ------------------------------------------------------------------ Gọi hàng split-pane + Lot Inspector
def explain_lots(
    item: str, qty: Any, delivery_date: Any, requirement: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Giải thích MỌI lô của mặt hàng: lô nào được giữ bao nhiêu, lô nào bị loại và vì sao (không ghi DB)."""
    check(MODULE, "read", _rec())
    q = to_dec(qty)
    req = build_requirement(delivery_date, requirement)
    rows = stock._batch_rows(item, lock=False)
    held = stock._reserved(item, lock=False)
    batches = build_batches(rows, held)
    alloc = allocate(batches, req, q)
    taken = dict(alloc.allocations)
    lots = []
    for b in batches:
        ex = explain_batch(b, req, taken.get(b.batch_id, Decimal(0)))
        lots.append({
            "lot": b.batch_id, "expiry": b.expiry.isoformat(), "available": _s(b.available),
            "co_status": b.co_status, "cq_status": b.cq_status, "registration_number": b.registration_number,
            "days_at_delivery": ex.days_at_delivery, "months_at_delivery": str(ex.months_at_delivery),
            "life_ratio": str(ex.life_ratio), "eligible": ex.eligible, "allocated": _s(ex.allocated),
            "reasons": [{"code": r, "text": REASON_TEXT.get(r, r)} for r in ex.reasons],
        })  # fmt: skip
    lots.sort(key=lambda x: (not x["eligible"], x["expiry"], x["lot"]))
    return {
        "simulated": True, "item": item, "qty": _s(q), "reserved_qty": _s(sum(taken.values(), Decimal(0))),
        "shortage": _s(alloc.shortage), "lots": lots,
        "requirement": {"delivery_date": req.delivery_date.isoformat(), "min_months": _s(req.min_months), "min_ratio": _s(req.min_ratio), "require_full_compliance": req.require_full_compliance},
    }  # fmt: skip


def call_off_workspace() -> dict[str, Any]:
    check(MODULE, "read", _rec())
    cos = frappe.get_all(
        CALL_OFF,
        fields=["name", "tender", "qty", "delivery_date", "status"],
        order_by="delivery_date asc",
        limit_page_length=500,
    )
    names = {t.name: t.tender_name for t in frappe.get_all(TENDER, fields=["name", "tender_name"])}
    items = sorted(
        {r.item for r in frappe.get_all("Batch", fields=["item"], limit_page_length=2000) if r.item}
    )
    return {
        "call_offs": [{"name": c.name, "tender": c.tender, "tender_name": names.get(c.tender, c.tender), "qty": _s(to_dec(c.qty)), "delivery_date": str(c.delivery_date), "status": c.status} for c in cos],
        "items": items,
    }  # fmt: skip


# ------------------------------------------------------------------ Nối kho Min/Max + đèn Lead Time
def _eligible_on_hand(item: str, today: date) -> Decimal:
    rows = stock._batch_rows(item, lock=False)
    req = Requirement(delivery_date=today, require_full_compliance=False)
    held = stock._reserved(item, lock=False)
    return sum(
        (b.available for b in build_batches(rows, held) if not evaluate_batch(b, req)), Decimal(0)
    )


def _proactive(item: str) -> Decimal:
    rows = frappe.get_all(
        POOL_LINE,
        filters={"item": item},
        fields=[
            "participant",
            "participant_type",
            "commitment_status",
            "qty",
            "fob_value",
            "weight_kg",
            "volume_cbm",
        ],
    )
    return tower.proactive_qty(_line_val(r) for r in rows)


def _minmax_rows(today: date) -> list[dict[str, Any]]:
    out = []
    for r in frappe.get_all(
        RULE,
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
            "required_date",
        ],
        limit_page_length=500,
    ):
        eligible = _eligible_on_hand(r.item, today)
        fc = forecast_qty(eligible, Decimal(0), Decimal(0), _proactive(r.item), Decimal(0))
        need = reorder_qty(r.strategy or MTS, fc, to_dec(r.reorder_level), to_dec(r.max_qty))
        light, slack, mode, latest = "NONE", None, "", None
        if r.required_date:
            sla = evaluate_sla(
                parse_date(r.required_date),
                today,
                LeadTimes(
                    int(r.lead_production or 0),
                    int(r.lead_transit_sea or 0),
                    int(r.lead_transit_air or 0),
                    int(r.lead_customs_qc or 0),
                    int(r.lead_buffer or 0),
                ),
            )
            light, slack, mode, latest = (
                sla.level,
                sla.slack_sea,
                sla.recommended_mode,
                sla.latest_po_sea.isoformat(),
            )
        out.append({
            "name": r.name, "item": r.item, "warehouse": r.warehouse or "", "strategy": r.strategy or MTS,
            "reorder_level": _s(to_dec(r.reorder_level)), "max_qty": _s(to_dec(r.max_qty)), "eligible_on_hand": _s(eligible),
            "forecast": _s(fc), "suggest_qty": _s(need), "needs_mr": need > 0,
            "required_date": str(r.required_date) if r.required_date else None, "light": light, "slack_sea": slack, "mode": mode, "latest_po": latest,
        })  # fmt: skip
    return out


def minmax_board() -> list[dict[str, Any]]:
    check(MODULE, "read", _rec())
    return _minmax_rows(_today())


def save_rule(item: str, strategy: str = MTS, reorder_level: Any = 0, max_qty: Any = 0, warehouse: str = "", lead_production: int = 0, lead_transit_sea: int = 0, lead_transit_air: int = 0, lead_customs_qc: int = 0, lead_buffer: int = 0, required_date: str = "") -> dict[str, Any]:  # fmt: skip
    check(MODULE, "write", _rec())
    if not item.strip():
        raise InvalidArgumentError("Mặt hàng bắt buộc.")
    lv, mx = to_dec(reorder_level), to_dec(max_qty)
    if lv < 0 or mx < lv:
        raise InvalidArgumentError("Mức tối đa phải >= mức tối thiểu >= 0.")
    vals = {"item": item.strip(), "warehouse": warehouse, "strategy": strategy, "reorder_level": float(lv), "max_qty": float(mx),
            "lead_production": int(lead_production), "lead_transit_sea": int(lead_transit_sea), "lead_transit_air": int(lead_transit_air),
            "lead_customs_qc": int(lead_customs_qc), "lead_buffer": int(lead_buffer), "required_date": required_date or None}  # fmt: skip
    old = frappe.db.get_value(RULE, {"item": item.strip(), "warehouse": warehouse}, "name")
    if old:
        doc = frappe.get_doc(RULE, old)
        doc.update(vals)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": RULE, **vals})
        doc.insert(ignore_permissions=True)
    return {"name": doc.name}


# ------------------------------------------------------------------ Rổ gom MOQ + Sổ mua chung
def _line_val(r: Any) -> tower.PoolLineVal:
    return tower.PoolLineVal(
        r.participant or "",
        r.participant_type or "INTERNAL_DEMAND",
        r.commitment_status or "PROPOSED",
        to_dec(r.qty),
        to_dec(r.fob_value),
        to_dec(r.weight_kg),
        to_dec(r.volume_cbm),
    )


def _pool_lines(pool: str) -> list[Any]:
    return frappe.get_all(
        POOL_LINE,
        filters={"pool": pool},
        fields=[
            "name",
            "participant",
            "participant_type",
            "commitment_status",
            "item",
            "qty",
            "fob_value",
            "weight_kg",
            "volume_cbm",
        ],
        order_by="creation asc",
    )


def _pool_rows() -> list[dict[str, Any]]:
    out = []
    for p in frappe.get_all(
        POOL,
        fields=[
            "name",
            "pool_type",
            "importer_entity_name",
            "moq_qty",
            "mov_amount",
            "locked",
            "exception_approved",
        ],
        limit_page_length=200,
    ):
        tot = tower.pool_totals([_line_val(r) for r in _pool_lines(p.name)], only_committed=True)
        out.append({
            "name": p.name, "pool_type": p.pool_type, "importer": p.importer_entity_name or "", "locked": bool(p.locked),
            "moq_qty": _s(to_dec(p.moq_qty)), "mov_amount": _s(to_dec(p.mov_amount)), "qty": _s(tot["qty"]), "value": _s(tot["value"]),
            "moq_pct": str(tower.progress_pct(tot["qty"], to_dec(p.moq_qty))), "mov_pct": str(tower.progress_pct(tot["value"], to_dec(p.mov_amount))),
        })  # fmt: skip
    return out


def pool_list() -> list[dict[str, Any]]:
    check(MODULE, "read", _rec())
    return _pool_rows()


def pool_basket(pool: str) -> dict[str, Any]:
    p = frappe.get_doc(POOL, pool)
    check(MODULE, "read", rbac.Record(owner=p.owner, department=p.department, branch=p.branch))
    lines = _pool_lines(pool)
    vals = [_line_val(r) for r in lines]
    tot = tower.pool_totals(vals, only_committed=True)
    ok_moq = moq_met(tot["qty"], to_dec(p.moq_qty), tot["value"], to_dec(p.mov_amount))
    can, reasons = can_lock_pool(
        p.pool_type,
        p.importer_entity_name or "",
        [PoolLine(v.participant_type, v.commitment_status) for v in vals],
        ok_moq,
        bool(p.exception_approved),
    )
    ledger = frappe.get_all(
        LEDGER,
        filters={"pool": pool},
        fields=["name", "cost_type", "amount", "method", "allocations_json", "posted_on"],
        order_by="creation asc",
    )
    entries = [
        {
            "name": e.name,
            "cost_type": e.cost_type,
            "amount": _s(to_dec(e.amount)),
            "method": e.method,
            "posted_on": str(e.posted_on) if e.posted_on else None,
            "allocations": json.loads(e.allocations_json or "{}"),
        }
        for e in ledger
    ]
    names = [r.name for r in lines]
    cum = tower.ledger_totals([e["allocations"] for e in entries], names)
    return {
        "name": pool, "pool_type": p.pool_type, "importer": p.importer_entity_name or "", "locked": bool(p.locked),
        "moq_qty": _s(to_dec(p.moq_qty)), "mov_amount": _s(to_dec(p.mov_amount)), "qty": _s(tot["qty"]), "value": _s(tot["value"]),
        "moq_pct": str(tower.progress_pct(tot["qty"], to_dec(p.moq_qty))), "mov_pct": str(tower.progress_pct(tot["value"], to_dec(p.mov_amount))),
        "can_lock": can, "lock_reasons": list(reasons), "exception_approved": bool(p.exception_approved),
        "lines": [{"name": r.name, "participant": r.participant, "participant_type": r.participant_type, "commitment_status": r.commitment_status, "item": r.item or "", "qty": _s(to_dec(r.qty)), "fob_value": _s(to_dec(r.fob_value)), "weight_kg": _s(to_dec(r.weight_kg)), "volume_cbm": _s(to_dec(r.volume_cbm)), "landed_total": _s(cum.get(r.name, Decimal(0)))} for r in lines],
        "ledger": entries,
    }  # fmt: skip


def save_pool_lines(pool: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Thay toàn bộ dòng của rổ (chưa khoá); số liệu Decimal, loại dòng không hợp lệ bằng lỗi rõ ràng."""
    p = frappe.get_doc(POOL, pool, for_update=True)
    check(MODULE, "write", rbac.Record(owner=p.owner, department=p.department, branch=p.branch))
    if p.locked:
        raise InvalidArgumentError("Rổ đã khoá, không sửa được dòng.")
    if frappe.db.count(LEDGER, {"pool": pool}):
        raise InvalidArgumentError(
            "Rổ đã có bút toán chi phí chung: không thay dòng để tránh lệch sổ."
        )
    clean = []
    for i, ln in enumerate(lines, 1):
        who = str(ln.get("participant", "")).strip()
        if not who:
            raise InvalidArgumentError(f"Dòng {i}: thiếu tên bên tham gia.")
        pt = str(ln.get("participant_type", "INTERNAL_DEMAND"))
        cs = str(ln.get("commitment_status", "PROPOSED"))
        if pt not in ("INTERNAL_DEMAND", "INTERNAL_PROACTIVE", "EXTERNAL_PARTNER") or cs not in (
            "PROPOSED",
            "CONFIRMED",
            "DEPOSITED",
            "WITHDRAWN",
        ):
            raise InvalidArgumentError(f"Dòng {i}: loại bên hoặc trạng thái cam kết không hợp lệ.")
        vals = {k: to_dec(ln.get(k)) for k in ("qty", "fob_value", "weight_kg", "volume_cbm")}
        if any(v < 0 for v in vals.values()):
            raise InvalidArgumentError(f"Dòng {i}: số liệu không được âm.")
        clean.append(
            {
                "doctype": POOL_LINE,
                "pool": pool,
                "participant": who,
                "participant_type": pt,
                "commitment_status": cs,
                "item": str(ln.get("item", "")),
                **{k: float(v) for k, v in vals.items()},
                "department": p.department,
                "branch": p.branch,
            }
        )
    for old in frappe.get_all(POOL_LINE, filters={"pool": pool}, pluck="name"):
        frappe.delete_doc(POOL_LINE, old, ignore_permissions=True, force=True)
    for c in clean:
        frappe.get_doc(c).insert(ignore_permissions=True)
    write_audit(POOL, pool, "lines", {"count": len(clean)})
    return {"name": pool, "lines": len(clean)}


def _allocate(pool: str, amount: Any, method: str) -> tuple[Decimal, list[Any], list[Decimal]]:
    amt = to_dec(amount)
    if amt <= 0:
        raise InvalidArgumentError("Chi phí phải > 0.")
    lines = [r for r in _pool_lines(pool) if (r.commitment_status or "") != "WITHDRAWN"]
    if not lines:
        raise InvalidArgumentError("Rổ chưa có dòng nào để phân bổ.")
    cl = [CostLine(to_dec(r.fob_value), to_dec(r.weight_kg), to_dec(r.volume_cbm)) for r in lines]
    try:
        parts = allocate_shared_cost(
    except ValueError as e:
        raise InvalidArgumentError(f"Không phân bổ được: {e}") from e
        amt, cl, method, places=0
    )  # VND: làm tròn nguyên, phần dư theo Largest Remainder
    assert_invariant(sum(parts, Decimal(0)) == amt, "landed_cost.sum_equals_total")
    return amt, lines, parts


def simulate_landed_cost(pool: str, amount: Any, method: str) -> dict[str, Any]:
    check(MODULE, "read", _rec())
    amt, lines, parts = _allocate(pool, amount, method)
    return {"simulated": True, "amount": _s(amt), "method": method, "allocated_total": _s(sum(parts, Decimal(0))),
            "allocations": [{"line": r.name, "participant": r.participant, "amount": _s(p)} for r, p in zip(lines, parts, strict=True)]}  # fmt: skip


def post_landed_cost(pool: str, cost_type: str, amount: Any, method: str) -> dict[str, Any]:
    p = frappe.get_doc(POOL, pool, for_update=True)
    check(MODULE, "write", rbac.Record(owner=p.owner, department=p.department, branch=p.branch))
    if not cost_type.strip():
        raise InvalidArgumentError("Loại chi phí bắt buộc.")
    amt, lines, parts = _allocate(pool, amount, method)
    alloc = {r.name: _s(x) for r, x in zip(lines, parts, strict=True)}
    doc = frappe.get_doc(
        {
            "doctype": LEDGER,
            "pool": pool,
            "cost_type": cost_type.strip(),
            "amount": float(amt),
            "method": method,
            "allocations_json": json.dumps(alloc),
            "posted_on": _today(),
            "department": p.department,
            "branch": p.branch,
        }
    )
    doc.insert(ignore_permissions=True)
    assert_invariant(
        sum((Decimal(v) for v in alloc.values()), Decimal(0)) == amt,
        "landed_cost.ledger_sum_equals_total",
    )
    write_audit(POOL, pool, "landed_cost", {"type": cost_type, "amount": str(amt)})
    return {"name": doc.name, "allocated_total": _s(sum(parts, Decimal(0)))}


def lock_pool_saved(pool: str) -> dict[str, Any]:
    """Khoá rổ theo các dòng đã lưu (cam kết đối tác, MOQ/MOV); lý do chặn trả về như `lock_pool`."""
    from .pool_service import lock_pool

    p = frappe.get_doc(POOL, pool)
    vals = [_line_val(r) for r in _pool_lines(pool)]
    tot = tower.pool_totals(vals, only_committed=True)
    lines = [
        {"participant_type": v.participant_type, "commitment_status": v.commitment_status}
        for v in vals
    ]
    if not vals:
        raise NotFoundError(f"rổ {p.name} chưa có dòng nào")
    return lock_pool(pool, tot["qty"], tot["value"], lines)
