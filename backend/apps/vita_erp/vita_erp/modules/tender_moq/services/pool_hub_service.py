"""Trung tâm Gom hàng MOQ & Phiên Mua chung: thẻ rổ, chi tiết (AI Decision Card, sổ mua chung), khoá rổ + sinh PO tổng.

Quyền: tạo/sửa rổ = `create`/`write`; Người mua khoá rổ + sinh PO = `submit` (mod_tender_moq) + `create` (mod_purchase);
duyệt ngoại lệ dưới MOQ = `approve` (bốn mắt).
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import pooling as pl
from ..domain import tower
from ..domain.errors import PoolStateError
from ..domain.moq_copurchase import PoolLine, can_lock_pool, moq_met
from . import common as c
from .logic import to_dec

POOL_TYPES = ("INTERNAL", "CO_PURCHASE")
REASON_VI = {
    "MISSING_IMPORTER_ENTITY": "chưa nhập đơn vị đứng tên nhập khẩu (Chủ LOA)",
    "PARTNER_NOT_CONFIRMED": "còn đối tác chưa xác nhận hoặc chưa đặt cọc",
    "MOQ_NOT_MET": "chưa đạt MOQ/MOV và chưa có duyệt ngoại lệ",
    "MULTI_ITEM": "rổ có nhiều mặt hàng (mỗi rổ chỉ gom một mặt hàng)",
    "EMPTY": "rổ chưa có dòng nào",
}
_LINE_FIELDS = [
    "name",
    "pool",
    "participant",
    "participant_type",
    "commitment_status",
    "item",
    "qty",
    "fob_value",
    "weight_kg",
    "volume_cbm",
    "customer",
    "confirmed_by",
    "confirmed_on",
]
_POOL_FIELDS = [
    "name",
    "title",
    "pool_type",
    "supplier",
    "item",
    "status",
    "shipping_mode",
    "deadline_to_order",
    "importer_entity_name",
    "loa_holder_ref",
    "document_handover_policy",
    "po_reference",
    "moq_qty",
    "mov_amount",
    "locked",
    "exception_approved",
    "monthly_demand_qty",
    "shelf_life_months",
    "unit_fob_price",
    "department",
    "branch",
    "owner",
    "creation",
]


def line_val(r: Any) -> tower.PoolLineVal:
    return tower.PoolLineVal(
        r.participant or "",
        r.participant_type or "INTERNAL_DEMAND",
        r.commitment_status or "PROPOSED",
        to_dec(r.qty),
        to_dec(r.fob_value),
        to_dec(r.weight_kg),
        to_dec(r.volume_cbm),
    )


def pool_lines(pool: str) -> list[Any]:
    return frappe.get_all(
        c.POOL_LINE,
        filters={"pool": pool},
        fields=_LINE_FIELDS,
        order_by="creation asc",
        limit_page_length=500,
    )


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("T", " ")[:19])


def _ledger_sums(pool: str) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    rows = frappe.get_all(
        c.LEDGER,
        filters={"pool": pool},
        fields=["name", "cost_type", "amount", "method", "allocations_json", "posted_on"],
        order_by="creation asc",
        limit_page_length=200,
    )
    entries = [
        {
            "name": e.name,
            "cost_type": e.cost_type,
            "amount": c.s(to_dec(e.amount)),
            "method": e.method,
            "posted_on": str(e.posted_on) if e.posted_on else None,
            "allocations": json.loads(e.allocations_json or "{}"),
        }
        for e in rows
    ]
    return entries, tower.ledger_totals([e["allocations"] for e in entries], [])


def _status(
    p: Any, vals: list[tower.PoolLineVal], remaining: int | None
) -> tuple[str, bool, dict[str, Decimal]]:
    tot = tower.pool_totals(vals, only_committed=True)
    ok = moq_met(tot["qty"], to_dec(p.moq_qty), tot["value"], to_dec(p.mov_amount))
    st = pl.pool_status(
        p.pool_type,
        locked=bool(p.locked),
        po_reference=p.po_reference or "",
        exception_requested=p.status == pl.EXCEPTION_APPROVAL and not p.exception_approved,
        moq_ok=ok,
        remaining_hours=remaining,
    )
    return st, ok, tot


def _card(p: Any, lines: list[Any], names: dict[str, str], now: datetime) -> dict[str, Any]:
    vals = [line_val(r) for r in lines]
    deadline = _dt(p.deadline_to_order)
    remaining = pl.hours_left(deadline, now)
    status, moq_ok, tot = _status(p, vals, remaining)
    seg = pl.segments(vals, to_dec(p.moq_qty))
    comm = pl.committed(vals)
    live = status not in (pl.LOCKED, pl.PO_ISSUED)
    return {
        "name": p.name, "title": p.title or p.importer_entity_name or p.name, "pool_type": p.pool_type, "supplier": p.supplier or "", "item": p.item or "",
        "item_name": names.get(p.item or "", p.item or ""), "status": status, "shipping_mode": p.shipping_mode or "", "importer": p.importer_entity_name or "",
        "deadline": deadline.isoformat(sep=" ") if deadline else None, "hours_left": remaining, "urgent": bool(live and remaining is not None and remaining <= pl.DEADLINE_WINDOW_HOURS),
        "moq_qty": c.s(to_dec(p.moq_qty)), "mov_amount": c.s(to_dec(p.mov_amount)), "qty": c.s(tot["qty"]), "value": c.s(tot["value"]),
        "moq_pct": str(tower.progress_pct(tot["qty"], to_dec(p.moq_qty))), "mov_pct": str(tower.progress_pct(tot["value"], to_dec(p.mov_amount))),
        "moq_ok": moq_ok, "segments": [{"key": x.key, "qty": c.s(x.qty), "pct": str(x.pct)} for x in seg],
        "partners_confirmed": sum(1 for r in lines if r.participant_type == tower.EXTERNAL and r.commitment_status in tower.COUNTED),
        "partners_pending": sum(1 for r in lines if r.participant_type == tower.EXTERNAL and r.commitment_status == "PROPOSED"),
        "pending_qty": c.s(comm["pending"]), "po_reference": p.po_reference or "", "locked": bool(p.locked),
    }  # fmt: skip


def board() -> dict[str, Any]:
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    pools = c.visible_rows(
        frappe.get_all(c.POOL, fields=_POOL_FIELDS, order_by="creation desc", limit_page_length=200)
    )
    lines: dict[str, list[Any]] = {}
    for ln in frappe.get_all(
        c.POOL_LINE, fields=_LINE_FIELDS, order_by="creation asc", limit_page_length=5000
    ):
        lines.setdefault(ln.pool, []).append(ln)
    names = c.item_names(p.item for p in pools)
    now = c.now()
    cards = [_card(p, lines.get(p.name, []), names, now) for p in pools]
    return {
        "server_now": now.isoformat(sep=" "), "pools": cards,
        "caps": {"create": c.allowed(c.MODULE, "create")},
        "counts": {"urgent": sum(1 for x in cards if x["urgent"]), "moq_met": sum(1 for x in cards if x["status"] == pl.MOQ_MET), "open": sum(1 for x in cards if x["status"] in (pl.OPEN_INTERNAL, pl.OPEN_COPURCHASE, pl.DEADLINE_ALERT, pl.EXCEPTION_APPROVAL))},
    }  # fmt: skip


def _get(pool: str, *, for_update: bool = False) -> Any:
    try:
        return frappe.get_doc(c.POOL, pool, for_update=for_update)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"rổ {pool} không tồn tại") from e


def detail(pool: str) -> dict[str, Any]:
    p = _get(pool)
    check(c.MODULE, "read", c.rec_of(p))
    lines = pool_lines(pool)
    names = c.item_names([p.item or ""])
    now = c.now()
    card = _card(p, lines, names, now)
    vals = [line_val(r) for r in lines]
    entries, _ = _ledger_sums(pool)
    cum = tower.ledger_totals([e["allocations"] for e in entries], [r.name for r in lines])
    tot = tower.pool_totals(vals, only_committed=True)
    ok, reasons = can_lock_pool(
        p.pool_type,
        p.importer_entity_name or "",
        [PoolLine(v.participant_type, v.commitment_status) for v in vals],
        card["moq_ok"],
        bool(p.exception_approved),
    )
    items = {r.item for r in lines if r.commitment_status != "WITHDRAWN" and r.item}
    rows = []
    for r in lines:
        qty, fob, shared = to_dec(r.qty), to_dec(r.fob_value), cum.get(r.name, Decimal(0))
        counted = tower.PoolLineVal(
            "",
            r.participant_type or "",
            r.commitment_status or "",
            qty,
            fob,
            Decimal(0),
            Decimal(0),
        )
        in_total = counted.commitment_status != "WITHDRAWN" and not (
            counted.participant_type == tower.EXTERNAL
            and counted.commitment_status not in tower.COUNTED
        )
        unit = pl.unit_landed_cost(fob, shared, qty) if qty > 0 else Decimal(0)
        rows.append({
            "name": r.name, "participant": r.participant, "participant_type": r.participant_type, "customer": r.customer or "", "commitment_status": r.commitment_status,
            "item": r.item or "", "qty": c.s(qty), "fob_value": c.s(fob), "weight_kg": c.s(to_dec(r.weight_kg)), "volume_cbm": c.s(to_dec(r.volume_cbm)),
            "shared_cost": c.s(shared), "unit_landed_cost": c.s(unit), "handover_value": c.s(unit * qty), "counted": in_total,
            "confirmed_by": r.confirmed_by or "", "confirmed_on": str(r.confirmed_on) if r.confirmed_on else None,
        })  # fmt: skip
    decision: dict[str, Any] | None = None
    decision_note = ""
    comm = pl.committed(vals)
    monthly, shelf = to_dec(p.monthly_demand_qty), to_dec(p.shelf_life_months)
    if monthly <= 0 or shelf <= 0:
        decision_note = "Cần nhập nhu cầu tiêu thụ hằng tháng và hạn dùng còn lại khi hàng về kho để tính ExpiryRiskIndex."
    else:
        card_ = pl.decision_card(
            to_dec(p.moq_qty),
            comm["required"],
            comm["planned"],
            comm["partner"],
            monthly,
            shelf,
            p.pool_type,
        )
        decision = {
            "gap": c.s(card_.gap), "safe_window": str(card_.safe_window.quantize(Decimal("0.1"))), "recommended": card_.recommended, "needs_exception": card_.needs_exception,
            "options": [{"code": o.code, "absorbed_qty": c.s(o.absorbed_qty), "m_consume": None if o.m_consume is None else str(o.m_consume.quantize(Decimal("0.1"))), "index": None if o.index is None else str(o.index.quantize(Decimal("0.01"))), "risk": o.risk, "available": o.available} for o in card_.options],
        }  # fmt: skip
    demands = frappe.get_all(
        c.DEMAND,
        filters={"pool": pool},
        fields=["name", "qty", "status", "source", "required_date"],
        limit_page_length=100,
    )
    po_ok = c.allowed(c.MODULE, "submit", p) and c.allowed(c.PURCHASE_MODULE, "create")
    return {
        **card, "server_now": now.isoformat(sep=" "), "loa_holder_ref": p.loa_holder_ref or "", "document_handover_policy": p.document_handover_policy or "",
        "monthly_demand_qty": c.s(monthly), "shelf_life_months": c.s(shelf), "unit_fob_price": c.s(to_dec(p.unit_fob_price)), "exception_approved": bool(p.exception_approved),
        "exception_requested": p.status == pl.EXCEPTION_APPROVAL and not p.exception_approved, "can_lock": ok and len(items) <= 1 and bool(lines), "lock_reasons": [*reasons, *(["MULTI_ITEM"] if len(items) > 1 else [])],
        "lines": rows, "ledger": entries, "decision": decision, "decision_note": decision_note, "committed_value": c.s(tot["value"]),
        "demands": [{"name": d.name, "qty": c.s(to_dec(d.qty)), "status": d.status, "source": d.source, "required_date": str(d.required_date) if d.required_date else None} for d in demands],
        "caps": {"write": c.allowed(c.MODULE, "write", p), "lock": po_ok, "approve": c.allowed(c.MODULE, "approve", p)},
    }  # fmt: skip


# ------------------------------------------------------------------ tạo / sửa rổ
def _deadline_value(deadline: str) -> datetime | None:
    if not deadline:
        return None
    try:
        v = (
            datetime.fromisoformat(deadline.replace("T", " ")[:19])
            if len(deadline) > 10
            else datetime.combine(datetime.fromisoformat(deadline).date(), time(17, 0))
        )
    except ValueError as e:
        raise InvalidArgumentError(
            "Hạn đặt hàng không hợp lệ (định dạng YYYY-MM-DD hoặc YYYY-MM-DD HH:MM)."
        ) from e
    return v


def _pool_values(**f: Any) -> dict[str, Any]:
    ptype = str(f.get("pool_type") or "INTERNAL")
    if ptype not in POOL_TYPES:
        raise InvalidArgumentError("Loại rổ không hợp lệ.")
    mode = str(f.get("shipping_mode") or "")
    if mode not in ("", "SEA", "AIR", "LOCAL"):
        raise InvalidArgumentError("Phương thức vận chuyển không hợp lệ.")
    nums = {
        k: to_dec(f.get(k))
        for k in (
            "moq_qty",
            "mov_amount",
            "monthly_demand_qty",
            "shelf_life_months",
            "unit_fob_price",
        )
    }
    if any(v < 0 for v in nums.values()):
        raise InvalidArgumentError("Số liệu không được âm.")
    return {
        "title": str(f.get("title") or "").strip(), "pool_type": ptype, "supplier": str(f.get("supplier") or "").strip(), "item": str(f.get("item") or "").strip(),
        "shipping_mode": mode, "importer_entity_name": str(f.get("importer_entity_name") or "").strip(), "loa_holder_ref": str(f.get("loa_holder_ref") or "").strip(),
        "deadline_to_order": _deadline_value(str(f.get("deadline") or "")), **{k: float(v) for k, v in nums.items()},
    }  # fmt: skip


def create_pool(**f: Any) -> dict[str, Any]:
    check(c.MODULE, "create", c.rbac.Record(owner=frappe.session.user))
    vals = _pool_values(**f)
    if not vals["title"]:
        raise InvalidArgumentError("Tên rổ bắt buộc.")
    vals["status"] = pl.OPEN_COPURCHASE if vals["pool_type"] == "CO_PURCHASE" else pl.OPEN_INTERNAL
    doc = frappe.get_doc({"doctype": c.POOL, **vals})
    doc.insert(ignore_permissions=True)
    write_audit(c.POOL, doc.name, "create_pool", {"title": vals["title"]})
    return {"name": doc.name}


def update_pool(pool: str, **f: Any) -> dict[str, Any]:
    p = _get(pool, for_update=True)
    check(c.MODULE, "write", c.rec_of(p))
    if p.locked or p.po_reference:
        raise PoolStateError("Rổ đã khoá hoặc đã phát hành PO, không sửa được.")
    merged = {
        **{
            k: getattr(p, k, None)
            for k in (
                "title",
                "pool_type",
                "supplier",
                "item",
                "shipping_mode",
                "importer_entity_name",
                "loa_holder_ref",
                "moq_qty",
                "mov_amount",
                "monthly_demand_qty",
                "shelf_life_months",
                "unit_fob_price",
            )
        },
        **f,
    }
    if "deadline" not in f:
        merged["deadline"] = str(p.deadline_to_order or "")
    vals = _pool_values(**merged)
    p.update(vals)
    p.save(ignore_permissions=True)
    write_audit(c.POOL, p.name, "update_pool", {k: str(v) for k, v in f.items()})
    return {"name": p.name}


def _demand_deadline(d: Any) -> datetime:
    """Hạn đặt hàng của rổ theo nhu cầu: hạn đặt đường biển muộn nhất; đã quá hạn thì cho 48 giờ để xử lý."""
    floor = c.now() + timedelta(hours=48)
    if not d.latest_po_sea:
        return c.now() + timedelta(days=7)
    return max(datetime.combine(d.latest_po_sea, time(17, 0)), floor)


def place_demand(d: Any, rule: Any | None, pool: str = "") -> Any:
    """Đặt một dòng nhu cầu vào rổ (chọn rổ mở cùng mặt hàng hoặc tạo mới) rồi thêm dòng nhu cầu nội bộ."""
    target: Any | None = None
    if pool:
        target = _get(pool, for_update=True)
        if target.locked or target.po_reference or frappe.db.count(c.LEDGER, {"pool": pool}):
            raise PoolStateError("Rổ đã khoá hoặc đã có bút toán chi phí chung, chọn rổ khác.")
        if target.item and target.item != d.item:
            raise PoolStateError("Rổ này gom mặt hàng khác.")
    else:
        for cand in frappe.get_all(
            c.POOL,
            filters={"item": d.item, "locked": 0},
            fields=["name"],
            order_by="creation asc",
            limit_page_length=20,
        ):
            if not frappe.db.count(c.LEDGER, {"pool": cand.name}):
                target = _get(cand.name, for_update=True)
                if not target.po_reference:
                    break
                target = None
    qty = to_dec(d.qty)
    est = to_dec(frappe.db.get_value("Item", d.item, "valuation_rate"))
    if target is None:
        weekly = c.weekly_history(d.item)
        monthly = (
            (sum(weekly, Decimal(0)) / len(weekly)) * Decimal(52) / Decimal(12)
            if weekly
            else Decimal(0)
        )
        deadline = _demand_deadline(d)
        target = frappe.get_doc({
            "doctype": c.POOL, "title": f"Rổ gom {d.item}", "pool_type": "INTERNAL", "supplier": (rule.supplier if rule else "") or "", "item": d.item,
            "moq_qty": float(to_dec(rule.moq_qty)) if rule else 0, "mov_amount": 0, "status": pl.OPEN_INTERNAL, "shipping_mode": d.recommended_mode or "SEA",
            "deadline_to_order": deadline, "monthly_demand_qty": float(monthly.quantize(Decimal("0.1"))), "department": d.department, "branch": d.branch,
        })  # fmt: skip
        target.insert(ignore_permissions=True)
    elif d.latest_po_sea:
        current = _dt(target.deadline_to_order)
        wanted = _demand_deadline(d)
        if (
            current is None or wanted < current
        ):  # hạn đặt hàng của rổ = hạn sớm nhất của các nhu cầu trong rổ
            target.db_set("deadline_to_order", wanted)
    frappe.get_doc({
        "doctype": c.POOL_LINE, "pool": target.name, "participant": f"Nhu cầu {d.name}", "participant_type": "INTERNAL_DEMAND", "commitment_status": "CONFIRMED",
        "item": d.item, "qty": float(qty), "fob_value": float(qty * est), "weight_kg": 0, "volume_cbm": 0, "department": target.department, "branch": target.branch,
    }).insert(ignore_permissions=True)  # fmt: skip
    return target


# ------------------------------------------------------------------ cam kết đối tác, ngoại lệ
def set_commitment(pool: str, line: str, status: str) -> dict[str, Any]:
    p = _get(pool, for_update=True)
    check(c.MODULE, "write", c.rec_of(p))
    if status not in ("PROPOSED", "CONFIRMED", "DEPOSITED", "WITHDRAWN"):
        raise InvalidArgumentError("Trạng thái cam kết không hợp lệ.")
    if p.locked or p.po_reference:
        raise PoolStateError("Rổ đã khoá, không đổi được cam kết.")
    row = frappe.get_doc(c.POOL_LINE, line)
    if row.pool != pool:
        raise NotFoundError("Dòng không thuộc rổ này.")
    if status == "WITHDRAWN" and frappe.db.count(c.LEDGER, {"pool": pool}):
        raise PoolStateError("Rổ đã có bút toán chi phí chung: không rút dòng để tránh lệch sổ.")
    row.db_set(
        {"commitment_status": status, "confirmed_by": frappe.session.user, "confirmed_on": c.now()}
    )
    write_audit(c.POOL, pool, "commitment", {"line": line, "status": status})
    return {"line": line, "status": status}


def add_partner(
    pool: str,
    participant: str,
    qty: Any,
    fob_value: Any,
    customer: str = "",
    weight_kg: Any = 0,
    volume_cbm: Any = 0,
    status: str = "PROPOSED",
) -> dict[str, Any]:
    p = _get(pool, for_update=True)
    check(c.MODULE, "write", c.rec_of(p))
    if p.locked or p.po_reference or frappe.db.count(c.LEDGER, {"pool": pool}):
        raise PoolStateError("Rổ đã khoá hoặc đã có sổ chi phí chung: không thêm đối tác được.")
    who = participant.strip()
    q, f, w, v = to_dec(qty), to_dec(fob_value), to_dec(weight_kg), to_dec(volume_cbm)
    if not who or q <= 0 or min(f, w, v) < 0:
        raise InvalidArgumentError(
            "Cần tên đối tác và số lượng lớn hơn 0; giá trị, trọng lượng, thể tích không âm."
        )
    if status not in ("PROPOSED", "CONFIRMED", "DEPOSITED"):
        raise InvalidArgumentError("Trạng thái cam kết không hợp lệ.")
    doc = frappe.get_doc({
        "doctype": c.POOL_LINE, "pool": pool, "participant": who, "customer": customer.strip(), "participant_type": "EXTERNAL_PARTNER", "commitment_status": status,
        "item": p.item or "", "qty": float(q), "fob_value": float(f), "weight_kg": float(w), "volume_cbm": float(v), "department": p.department, "branch": p.branch,
    })  # fmt: skip
    doc.insert(ignore_permissions=True)
    write_audit(c.POOL, pool, "add_partner", {"participant": who, "qty": str(q)})
    return {"name": doc.name}


def request_exception(pool: str) -> dict[str, Any]:
    p = _get(pool, for_update=True)
    check(c.MODULE, "submit", c.rec_of(p))
    check(c.PURCHASE_MODULE, "create")
    vals = [line_val(r) for r in pool_lines(pool)]
    tot = tower.pool_totals(vals, only_committed=True)
    if moq_met(tot["qty"], to_dec(p.moq_qty), tot["value"], to_dec(p.mov_amount)):
        raise PoolStateError("Rổ đã đủ MOQ/MOV, không cần duyệt ngoại lệ.")
    if p.locked or p.po_reference:
        raise PoolStateError("Rổ đã khoá.")
    p.db_set("status", pl.EXCEPTION_APPROVAL)
    write_audit(c.POOL, pool, "request_exception", {})
    return {"name": pool, "status": pl.EXCEPTION_APPROVAL}


def approve_exception(pool: str) -> dict[str, Any]:
    p = _get(pool, for_update=True)
    check(c.MODULE, "approve", c.rec_of(p))  # người lập rổ không tự duyệt (bốn mắt)
    if p.status != pl.EXCEPTION_APPROVAL:
        raise PoolStateError("Rổ chưa có yêu cầu duyệt ngoại lệ.")
    p.db_set(
        {
            "exception_approved": 1,
            "status": pl.OPEN_COPURCHASE if p.pool_type == "CO_PURCHASE" else pl.OPEN_INTERNAL,
        }
    )
    write_audit(c.POOL, pool, "approve_exception", {})
    return {"name": pool, "exception_approved": True}


# ------------------------------------------------------------------ khoá rổ + sinh PO tổng
def lock_and_create_po(pool: str) -> dict[str, Any]:
    p0 = _get(pool)
    check(c.MODULE, "submit", c.rec_of(p0))
    check(c.PURCHASE_MODULE, "create")
    p = _get(pool, for_update=True)
    if p.po_reference:
        return {"name": pool, "po": p.po_reference, "locked": True, "existing": True}
    lines = pool_lines(pool)
    vals = [line_val(r) for r in lines]
    tot = tower.pool_totals(vals, only_committed=True)
    ok_moq = moq_met(tot["qty"], to_dec(p.moq_qty), tot["value"], to_dec(p.mov_amount))
    ok, reasons = can_lock_pool(
        p.pool_type,
        p.importer_entity_name or "",
        [PoolLine(v.participant_type, v.commitment_status) for v in vals],
        ok_moq,
        bool(p.exception_approved),
    )
    counted_idx = [
        i
        for i, v in enumerate(vals)
        if v.commitment_status != "WITHDRAWN"
        and not (v.participant_type == tower.EXTERNAL and v.commitment_status not in tower.COUNTED)
    ]
    counted = [lines[i] for i in counted_idx]
    problems = list(reasons)
    if not counted:
        problems.append("EMPTY")
    if len({r.item for r in counted if r.item}) > 1:
        problems.append("MULTI_ITEM")
    if problems:
        raise PoolStateError(
            "Chưa khoá được rổ: " + "; ".join(REASON_VI.get(x, x) for x in problems) + "."
        )
    assert_invariant(ok, "pool.lockable")
    item = next((r.item for r in counted if r.item), p.item or "")
    po_lines = [
        {
            "participant": r.participant,
            "item": r.item or item,
            "qty": c.s(to_dec(r.qty)),
            "fob_value": c.s(to_dec(r.fob_value)),
            "customer": r.customer or "",
        }
        for r in counted
    ]
    po = frappe.get_doc({
        "doctype": c.PO, "supplier": p.supplier or "", "item": item, "qty": float(tot["qty"]), "amount": float(tot["value"]), "shipping_mode": p.shipping_mode or "SEA",
        "pool": pool, "importer_entity_name": p.importer_entity_name or "", "status": "Submitted", "lines_json": json.dumps(po_lines), "department": p.department, "branch": p.branch,
    })  # fmt: skip
    po.insert(ignore_permissions=True)
    assert_invariant(
        sum((to_dec(x["qty"]) for x in po_lines), Decimal(0)) == tot["qty"] == to_dec(po.qty),
        "pool.po_qty_equals_committed",
    )
    p.db_set({"locked": 1, "status": pl.PO_ISSUED, "po_reference": po.name})
    n = 0
    for d in frappe.get_all(c.DEMAND, filters={"pool": pool, "status": "IN_POOL"}, pluck="name"):
        frappe.db.set_value(c.DEMAND, d, {"status": "PO_CREATED", "po_reference": po.name})
        n += 1
    write_audit(
        c.POOL, pool, "lock_and_create_po", {"po": po.name, "qty": str(tot["qty"]), "demands": n}
    )
    return {
        "name": pool,
        "po": po.name,
        "locked": True,
        "qty": c.s(tot["qty"]),
        "amount": c.s(tot["value"]),
        "demands": n,
    }
