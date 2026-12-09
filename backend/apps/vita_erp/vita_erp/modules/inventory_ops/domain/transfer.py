"""Điều chuyển kho 2 pha: xuất kho đi -> hàng đang đi đường -> nhận kho đến.

Hàng đang đi đường nằm ở kho ảo `transit_wh(id)` nên tổng tồn (nguồn + đường + đích) luôn bảo toàn.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum

from vita_erp.vita_core.invariants import assert_invariant

from .common import ZERO, Key, Stock, assert_stock_valid, move, total_qty
from .errors import InvalidTransitionError, InventoryOpsError


class TransferState(str, Enum):
    DRAFT = "DRAFT"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class TransferLine:
    item: str
    lot: str
    qty: Decimal  # số lượng xuất đi
    received: Decimal = ZERO  # đã nhận ở kho đến
    returned: Decimal = ZERO  # đã trả về nguồn (huỷ / chốt thiếu)

    @property
    def in_transit(self) -> Decimal:
        return self.qty - self.received - self.returned


@dataclass(frozen=True)
class Transfer:
    transfer_id: str
    source: str
    dest: str
    lines: tuple[TransferLine, ...]
    state: TransferState = TransferState.DRAFT


def transit_wh(transfer_id: str) -> str:
    return f"__TRANSIT__:{transfer_id}"


def _check_new(t: Transfer) -> None:
    if t.source == t.dest:
        raise InventoryOpsError("kho nguồn và kho đến phải khác nhau")
    if not t.lines:
        raise InventoryOpsError("phiếu chuyển không có dòng")
    if any(ln.qty <= 0 for ln in t.lines):
        raise InventoryOpsError("số lượng dòng phải > 0")


def dispatch(stock: Stock, t: Transfer) -> tuple[dict[Key, Decimal], Transfer]:
    """Pha 1: DRAFT -> IN_TRANSIT; trừ kho nguồn, cộng kho đường (thiếu tồn: NegativeStockError)."""
    if t.state is not TransferState.DRAFT:
        raise InvalidTransitionError(f"không xuất đi từ {t.state.value}")
    _check_new(t)
    before = total_qty(stock)
    out = dict(stock)
    for ln in t.lines:
        out = move(out, (t.source, ln.item, ln.lot), -ln.qty)
        out = move(out, (transit_wh(t.transfer_id), ln.item, ln.lot), ln.qty)
    assert_invariant(total_qty(out) == before, "transfer.dispatch.conservation")
    assert_stock_valid(out, "transfer.dispatch")
    return out, replace(t, state=TransferState.IN_TRANSIT)


def receive(
    stock: Stock, t: Transfer, received: dict[tuple[str, str], Decimal]
) -> tuple[dict[Key, Decimal], Transfer]:
    """Pha 2: nhận (một phần được). Khoá (item, lot) -> số nhận <= đang đi đường.

    Khi mọi dòng hết hàng đi đường -> RECEIVED.
    """
    if t.state is not TransferState.IN_TRANSIT:
        raise InvalidTransitionError(f"không nhận từ {t.state.value}")
    known = {(ln.item, ln.lot) for ln in t.lines}
    if not set(received) <= known:
        raise InventoryOpsError("nhận dòng không có trong phiếu")
    before = total_qty(stock)
    out = dict(stock)
    new_lines: list[TransferLine] = []
    for ln in t.lines:
        q = received.get((ln.item, ln.lot), ZERO)
        if q < 0 or q > ln.in_transit:
            raise InventoryOpsError(f"số nhận vượt hàng đang đi đường: {ln.item}/{ln.lot}")
        if q > 0:
            out = move(out, (transit_wh(t.transfer_id), ln.item, ln.lot), -q)
            out = move(out, (t.dest, ln.item, ln.lot), q)
        new_lines.append(replace(ln, received=ln.received + q))
    assert_invariant(total_qty(out) == before, "transfer.receive.conservation")
    assert_stock_valid(out, "transfer.receive")
    nt = replace(t, lines=tuple(new_lines))
    done = all(ln.in_transit == 0 for ln in nt.lines)
    return out, replace(nt, state=TransferState.RECEIVED) if done else nt


def return_remaining(
    stock: Stock, t: Transfer, *, final: TransferState
) -> tuple[dict[Key, Decimal], Transfer]:
    """Trả phần còn đi đường về kho nguồn (huỷ chuyển, hoặc chốt nhận thiếu)."""
    if t.state is not TransferState.IN_TRANSIT:
        raise InvalidTransitionError(f"không trả hàng từ {t.state.value}")
    if final not in (TransferState.CANCELLED, TransferState.RECEIVED):
        raise InvalidTransitionError("trạng thái cuối không hợp lệ")
    before = total_qty(stock)
    out = dict(stock)
    new_lines: list[TransferLine] = []
    for ln in t.lines:
        rem = ln.in_transit
        if rem > 0:
            out = move(out, (transit_wh(t.transfer_id), ln.item, ln.lot), -rem)
            out = move(out, (t.source, ln.item, ln.lot), rem)
        new_lines.append(replace(ln, returned=ln.returned + rem))
    assert_invariant(total_qty(out) == before, "transfer.return.conservation")
    assert_stock_valid(out, "transfer.return")
    return out, replace(t, lines=tuple(new_lines), state=final)


def simulate_dispatch(stock: Stock, t: Transfer) -> tuple[dict[Key, Decimal], Transfer]:
    """Không ghi DB (domain thuần không ghi): cùng kết quả `dispatch`, để xem trước."""
    return dispatch(stock, t)
