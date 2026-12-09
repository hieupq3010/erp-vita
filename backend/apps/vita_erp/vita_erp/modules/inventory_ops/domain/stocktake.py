"""Kiểm kê và xử lý chênh lệch: nháp -> đang đếm -> chờ duyệt -> đã duyệt -> đã điều chỉnh."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from vita_erp.vita_core.invariants import assert_invariant

from .common import ZERO, Key, Stock, assert_stock_valid, move, to_qty, total_qty
from .errors import InvalidTransitionError, SelfApprovalError


class StocktakeState(str, Enum):
    DRAFT = "DRAFT"
    COUNTING = "COUNTING"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    ADJUSTED = "ADJUSTED"
    CANCELLED = "CANCELLED"


_NEXT: dict[StocktakeState, frozenset[StocktakeState]] = {
    StocktakeState.DRAFT: frozenset({StocktakeState.COUNTING, StocktakeState.CANCELLED}),
    StocktakeState.COUNTING: frozenset({StocktakeState.PENDING_APPROVAL, StocktakeState.CANCELLED}),
    StocktakeState.PENDING_APPROVAL: frozenset(
        {StocktakeState.APPROVED, StocktakeState.COUNTING, StocktakeState.CANCELLED}
    ),
    StocktakeState.APPROVED: frozenset({StocktakeState.ADJUSTED}),
    StocktakeState.ADJUSTED: frozenset(),
    StocktakeState.CANCELLED: frozenset(),
}


def advance(state: StocktakeState, to: StocktakeState) -> StocktakeState:
    if to not in _NEXT[state]:
        raise InvalidTransitionError(f"kiểm kê {state.value} -> {to.value} không hợp lệ")
    return to


def approve_guard(creator: str, approver: str) -> None:
    """Người lập phiếu không được duyệt phiếu của mình (Z3 Proof 2)."""
    if creator == approver:
        raise SelfApprovalError("người lập không được duyệt chênh lệch kiểm kê của chính mình")


@dataclass(frozen=True)
class Variance:
    item: str
    lot: str
    book: Decimal
    counted: Decimal

    @property
    def diff(self) -> Decimal:
        return self.counted - self.book


def snapshot_book(stock: Stock, warehouse: str) -> dict[tuple[str, str], Decimal]:
    """Chụp tồn sổ của kho tại lúc bắt đầu đếm."""
    return {(i, lot): q for (w, i, lot), q in stock.items() if w == warehouse}


def compute_variances(
    book: dict[tuple[str, str], Decimal], counted: dict[tuple[str, str], Decimal]
) -> tuple[Variance, ...]:
    """Chỉ trả dòng lệch. Dòng không được đếm = chưa đếm (bỏ qua), không coi là 0."""
    out: list[Variance] = []
    for k in sorted(counted):
        c = to_qty(counted[k], allow_zero=True, name="counted")
        b = book.get(k, ZERO)
        if c != b:
            out.append(Variance(k[0], k[1], b, c))
    return tuple(out)


def simulate_adjustment(
    stock: Stock, warehouse: str, variances: tuple[Variance, ...]
) -> dict[Key, Decimal]:
    """Áp từng chênh lệch (delta = counted - book). Không ghi DB.

    Tổng tồn mới = tổng cũ + tổng chênh lệch; tồn âm -> NegativeStockError.
    """
    before = total_qty(stock)
    out = dict(stock)
    for v in variances:
        out = move(out, (warehouse, v.item, v.lot), v.diff)
    assert_invariant(
        total_qty(out) == before + sum((v.diff for v in variances), ZERO),
        "stocktake.adjust.delta_exact",
    )
    assert_stock_valid(out, "stocktake.adjust")
    return out


def post_adjustment(
    stock: Stock, warehouse: str, variances: tuple[Variance, ...]
) -> dict[Key, Decimal]:
    return simulate_adjustment(stock, warehouse, variances)
