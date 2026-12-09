"""Trạng thái giữ chỗ tồn: chuyển trạng thái hợp lệ, trạng thái cuối, trả 100% khi huỷ."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.inventory.domain import reservation_state as rs

D = Decimal


def test_legal_transitions() -> None:
    assert rs.transition(rs.RESERVED, rs.RELEASE) == rs.RELEASED
    assert rs.transition(rs.RESERVED, rs.CONSUME) == rs.CONSUMED


@pytest.mark.parametrize("status", [rs.CONSUMED, rs.RELEASED, "", "BOGUS"])
@pytest.mark.parametrize("action", [rs.RELEASE, rs.CONSUME, "other"])
def test_terminal_and_unknown_reject(status: str, action: str) -> None:
    assert not rs.can_transition(status, action)
    with pytest.raises(rs.BadTransitionError) as e:
        rs.transition(status, action)
    assert e.value.code == "ERR_BAD_TRANSITION"


def test_reserved_unknown_action_rejects() -> None:
    with pytest.raises(rs.BadTransitionError):
        rs.transition(rs.RESERVED, "cancel")


def test_available_counts_only_reserved() -> None:
    rows = [(rs.RESERVED, D(3)), (rs.CONSUMED, D(5)), (rs.RELEASED, D(7))]
    assert rs.available_after(D(10), rows) == D(7)
    assert rs.available_after(D(10), []) == D(10)


status_st = st.sampled_from([rs.RESERVED, rs.CONSUMED, rs.RELEASED])
qty_st = st.decimals(min_value=0, max_value=1000, places=3)
row_st = st.tuples(status_st, qty_st)


@given(st.lists(row_st, max_size=12), st.lists(row_st, max_size=12), qty_st)
def test_release_all_returns_100_percent(
    mine: list[tuple[str, Decimal]], others: list[tuple[str, Decimal]], slack: Decimal
) -> None:
    """Sau khi huỷ chứng từ: available == on_hand - giữ chỗ RESERVED của chứng từ khác (trả đủ 100%)."""
    on_hand = sum((q for s, q in mine + others if s == rs.RESERVED), D(0)) + slack
    before = rs.available_after(on_hand, mine + others)
    released = [
        (rs.transition(s, rs.RELEASE) if rs.can_transition(s, rs.RELEASE) else s, q)
        for s, q in mine
    ]
    after = rs.available_after(on_hand, released + others)
    mine_reserved = sum((q for s, q in mine if s == rs.RESERVED), D(0))
    assert after == before + mine_reserved
    assert after == on_hand - sum((q for s, q in others if s == rs.RESERVED), D(0))
    assert after >= 0


@given(st.lists(row_st, max_size=12))
def test_release_is_idempotent(rows: list[tuple[str, Decimal]]) -> None:
    def release_all(rs_rows: list[tuple[str, Decimal]]) -> list[tuple[str, Decimal]]:
        return [
            (rs.transition(s, rs.RELEASE) if rs.can_transition(s, rs.RELEASE) else s, q)
            for s, q in rs_rows
        ]

    once = release_all(rows)
    assert release_all(once) == once
    for (before, _), (after, _) in zip(rows, once, strict=True):
        if before in (rs.CONSUMED, rs.RELEASED):
            assert after == before  # trạng thái cuối không đổi
