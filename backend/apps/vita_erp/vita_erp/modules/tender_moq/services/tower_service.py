"""Màn Thầu/MOQ: Control Tower, hợp đồng thầu + phụ lục, gọi hàng + Lot Inspector, nối kho Min/Max
+ đèn Lead Time, rổ gom MOQ + sổ mua chung Landed Cost (Largest Remainder)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from ..domain import tower
from ..domain.contract_quota import apply_annex, quota_breakdown
from ..domain.moq_copurchase import (
    CostLine,
    allocate_shared_cost,
)
from ..domain.shelf_life_fefo import allocate, explain_batch
from . import stock_service as stock
from .logic import build_batches, build_requirement, to_dec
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


def _annex(
    won: Decimal, amended: Decimal, tol: Decimal, called: Decimal, delta: Decimal
) -> Decimal:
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
        # VND: làm tròn nguyên, phần dư theo Largest Remainder
        parts = allocate_shared_cost(amt, cl, method, places=0)
    except ValueError as e:
        raise InvalidArgumentError(f"Không phân bổ được: {e}") from e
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
