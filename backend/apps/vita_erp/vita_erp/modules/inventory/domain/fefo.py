"""Giữ chỗ FEFO thuần: lô hết hạn sớm nhất trước, không vượt tồn đạt chuẩn."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.invariants import assert_invariant


@dataclass(frozen=True)
class Lot:
    lot_id: str
    expiry: date
    available: Decimal
    eligible: bool = True


@dataclass(frozen=True)
class Reservation:
    allocations: tuple[tuple[str, Decimal], ...]
    shortage: Decimal


def reserve_fefo(lots: list[Lot], requested: Decimal) -> Reservation:
    if requested < 0:
        raise ValueError("requested must be >= 0")
    if len({lot.lot_id for lot in lots}) != len(lots):
        raise ValueError("duplicate lot_id")
    remaining = requested
    out: list[tuple[str, Decimal]] = []
    avail = {lot.lot_id: lot.available for lot in lots}
    for lot in sorted(lots, key=lambda x: (x.expiry, x.lot_id)):
        if remaining <= 0:
            break
        if not lot.eligible or lot.available <= 0:
            continue
        take = min(remaining, lot.available)
        out.append((lot.lot_id, take))
        remaining -= take
    taken = sum((q for _, q in out), Decimal(0))
    assert_invariant(taken + remaining == requested, "fefo.conservation")
    assert_invariant(all(q <= avail[i] for i, q in out), "fefo.no_oversell")
    return Reservation(tuple(out), remaining)
