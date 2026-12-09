"""Soạn gộp Wave/Batch Picking: nhóm nhiều lệnh xuất, cấp phát lô FEFO, sắp lộ trình theo vị trí."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from vita_erp.vita_core.invariants import assert_invariant

from .common import ZERO, Key, Stock, move
from .errors import InvalidTransitionError, InventoryOpsError
from .issuing import LotStock, fefo_key, is_eligible


class WaveState(str, Enum):
    DRAFT = "DRAFT"
    RELEASED = "RELEASED"
    PICKING = "PICKING"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


_NEXT: dict[WaveState, frozenset[WaveState]] = {
    WaveState.DRAFT: frozenset({WaveState.RELEASED, WaveState.CANCELLED}),
    WaveState.RELEASED: frozenset({WaveState.PICKING, WaveState.CANCELLED}),
    WaveState.PICKING: frozenset({WaveState.DONE}),
    WaveState.DONE: frozenset(),
    WaveState.CANCELLED: frozenset(),
}


def advance(state: WaveState, to: WaveState) -> WaveState:
    if to not in _NEXT[state]:
        raise InvalidTransitionError(f"wave {state.value} -> {to.value} không hợp lệ")
    return to


@dataclass(frozen=True)
class PickOrder:
    order_id: str
    lines: tuple[tuple[str, Decimal], ...]  # (item, qty)
    priority: int = 0  # nhỏ hơn = ưu tiên trước


@dataclass(frozen=True)
class WaveLot:
    item: str
    lot: str
    qty: Decimal
    expiry: date | None = None
    location: str = ""


@dataclass(frozen=True)
class Allocation:
    order_id: str
    item: str
    lot: str
    location: str
    qty: Decimal


@dataclass(frozen=True)
class PickItem:
    location: str
    item: str
    lot: str
    expiry: date | None
    qty: Decimal


@dataclass(frozen=True)
class WavePlan:
    allocations: tuple[Allocation, ...]
    shortages: tuple[tuple[str, str, Decimal], ...]  # (order, item, thiếu)
    pick_list: tuple[PickItem, ...]


def _as_lot_stock(x: WaveLot) -> LotStock:
    return LotStock(x.lot, x.qty, x.expiry, x.location)


def _allocate(
    orders: list[PickOrder],
    by_item: dict[str, list[WaveLot]],
    cap: dict[tuple[str, str], Decimal],
    allow_partial: bool,
) -> tuple[list[Allocation], list[tuple[str, str, Decimal]]]:
    allocs: list[Allocation] = []
    shortages: list[tuple[str, str, Decimal]] = []
    for order in sorted(orders, key=lambda o: (o.priority, o.order_id)):
        for item, qty in order.lines:
            if qty <= 0:
                raise InventoryOpsError("số lượng dòng lệnh phải > 0")
            pool = by_item.get(item, [])
            avail = sum((cap[(item, w.lot)] for w in pool), ZERO)
            if not allow_partial and avail < qty:
                shortages.append((order.order_id, item, qty - avail))
                continue
            need = qty
            for w in pool:
                take = min(need, cap[(item, w.lot)])
                if take > 0:
                    cap[(item, w.lot)] -= take
                    need -= take
                    allocs.append(Allocation(order.order_id, item, w.lot, w.location, take))
            if need > 0:
                shortages.append((order.order_id, item, need))
    return allocs, shortages


def _pick_list(
    allocs: list[Allocation], meta: dict[tuple[str, str], WaveLot]
) -> tuple[PickItem, ...]:
    agg: dict[tuple[str, str, str], Decimal] = {}
    for a in allocs:
        key = (a.location, a.item, a.lot)
        agg[key] = agg.get(key, ZERO) + a.qty

    def order_key(kv: tuple[tuple[str, str, str], Decimal]) -> tuple[str, date, str, str]:
        loc, item, lot = kv[0]
        return (loc, meta[(item, lot)].expiry or date.max, item, lot)

    return tuple(
        PickItem(loc, item, lot, meta[(item, lot)].expiry, q)
        for (loc, item, lot), q in sorted(agg.items(), key=order_key)
    )


def plan_wave(
    orders: list[PickOrder],
    lots: list[WaveLot],
    today: date,
    *,
    allow_partial: bool = True,
) -> WavePlan:
    """Cấp phát tuần tự theo (priority, order_id); mỗi mặt hàng lấy từ lô FEFO còn dung lượng.

    Không bao giờ cấp phát vượt tồn lô. `allow_partial=False`: lệnh không đủ thì bỏ cả dòng đó.
    """
    if len({o.order_id for o in orders}) != len(orders):
        raise InventoryOpsError("trùng order_id trong wave")
    cap: dict[tuple[str, str], Decimal] = {}
    meta: dict[tuple[str, str], WaveLot] = {}
    for x in lots:
        k = (x.item, x.lot)
        if k in meta:
            raise InventoryOpsError(f"trùng lô {k}")
        meta[k] = x
        if is_eligible(_as_lot_stock(x), today):
            cap[k] = x.qty
    by_item: dict[str, list[WaveLot]] = {}
    for x in lots:
        if (x.item, x.lot) in cap:
            by_item.setdefault(x.item, []).append(x)
    for lst in by_item.values():
        lst.sort(key=lambda w: fefo_key(_as_lot_stock(w)))

    allocs, shortages = _allocate(orders, by_item, cap, allow_partial)
    for k, left in cap.items():
        assert_invariant(0 <= left <= meta[k].qty, "wave.no_oversell")
    pick = _pick_list(allocs, meta)
    return WavePlan(tuple(allocs), tuple(shortages), pick)


def commit_wave(stock: Stock, warehouse: str, plan: WavePlan) -> dict[Key, Decimal]:
    """Trừ tồn theo kế hoạch (chỉ khi soạn xong). Tồn âm -> NegativeStockError."""
    out = dict(stock)
    for p in plan.pick_list:
        out = move(out, (warehouse, p.item, p.lot), -p.qty)
    assert_invariant(all(q >= 0 for q in out.values()), "wave.commit.non_negative")
    return out
