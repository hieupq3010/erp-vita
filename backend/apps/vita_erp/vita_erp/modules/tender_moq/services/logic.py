"""Quyết định thuần cho dịch vụ Thầu/MOQ (không import frappe, test được local)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from vita_erp.vita_core.invariants import assert_invariant

from ..domain.lead_time_sla import LeadTimes
from ..domain.moq_copurchase import PoolLine
from ..domain.shelf_life_fefo import Allocation, Batch, Requirement

LOT_SEP = "|"


def to_dec(v: Any) -> Decimal:
    """Đọc số từ DB/API. Cột Float trả float nhị phân: làm tròn 6 chữ số rồi qua chuỗi để cộng dồn
    không tích luỹ sai số nhị phân (0.1 + 0.2 -> 0.3)."""
    if v in (None, ""):
        return Decimal(0)
    if isinstance(v, float):
        return Decimal(str(round(v, 6)))
    return Decimal(str(v))


def parse_date(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def lot_id(batch: str, warehouse: str) -> str:
    return f"{batch}{LOT_SEP}{warehouse}"


def split_lot_id(lot: str) -> tuple[str, str]:
    batch, _, wh = lot.partition(LOT_SEP)
    return batch, wh


def build_requirement(delivery_date: Any, req: Mapping[str, Any] | None) -> Requirement:
    r = req or {}
    return Requirement(
        delivery_date=parse_date(delivery_date),
        min_months=to_dec(r.get("min_months")),
        min_ratio=to_dec(r.get("min_ratio")),
        require_full_compliance=bool(r.get("require_full_compliance", True)),
    )


def build_batches(
    rows: Iterable[Mapping[str, Any]], reserved: Mapping[str, Decimal]
) -> list[Batch]:
    """Mỗi dòng = (lô, kho) với `on_hand`; trừ phần đã giữ chỗ (`reserved` theo lot_id)."""
    out: list[Batch] = []
    for r in rows:
        lid = lot_id(r["batch"], r["warehouse"])
        avail = max(Decimal(0), to_dec(r["on_hand"]) - reserved.get(lid, Decimal(0)))
        exp = parse_date(r["expiry"])
        mfg = parse_date(r["manufacturing"]) if r.get("manufacturing") else exp
        out.append(
            Batch(
                batch_id=lid,
                expiry=exp,
                manufacturing=mfg,
                available=avail,
                co_status=str(r.get("co_status") or "MISSING"),
                cq_status=str(r.get("cq_status") or "MISSING"),
                registration_number=str(r.get("registration_number") or ""),
            )
        )
    return out


def check_allocation(alloc: Allocation, batches: list[Batch], qty: Decimal) -> Decimal:
    """Bất biến: tổng giữ + thiếu == yêu cầu, không vượt tồn từng lô. Trả tổng đã giữ."""
    avail = {b.batch_id: b.available for b in batches}
    taken = sum((q for _, q in alloc.allocations), Decimal(0))
    assert_invariant(taken + alloc.shortage == qty, "reserve.conservation")
    assert_invariant(all(q <= avail[i] for i, q in alloc.allocations), "reserve.no_oversell")
    assert_invariant(all(q > 0 for _, q in alloc.allocations), "reserve.positive_rows")
    return taken


def build_lead_times(
    production: Any, transit_sea: Any, transit_air: Any, customs_qc: Any, internal_buffer: Any
) -> LeadTimes:
    vals = [int(x) for x in (production, transit_sea, transit_air, customs_qc, internal_buffer)]
    if any(v < 0 for v in vals):
        raise ValueError("lead time components must be >= 0")
    return LeadTimes(*vals)


def parse_pool_lines(raw: Iterable[Mapping[str, Any]] | None) -> list[PoolLine]:
    return [
        PoolLine(str(r.get("participant_type", "")), str(r.get("commitment_status", "")))
        for r in (raw or [])
    ]


def tender_ceiling_ok(called: Decimal, won: Decimal, delta: Decimal, tol_pct: Decimal) -> bool:
    return Decimal(0) <= called <= (won + delta) * (1 + tol_pct / Decimal(100))


def can_cancel_call_off(status: str) -> bool:
    return status not in ("Cancelled", "Closed")
