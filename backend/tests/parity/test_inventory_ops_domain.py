"""Test domain mod_inventory_ops: nhập/xuất/chuyển/soạn gộp/kiểm kê/việc kho + Hypothesis bất biến."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.inventory_ops import ports
from vita_erp.modules.inventory_ops.domain import issuing, receiving, stocktake, transfer, wave
from vita_erp.modules.inventory_ops.domain import job as jobmod
from vita_erp.modules.inventory_ops.domain.common import Key, to_qty, total_qty
from vita_erp.modules.inventory_ops.domain.errors import (
    InvalidQuantityError,
    InvalidTransitionError,
    InventoryOpsError,
    IssueValidationError,
    NegativeStockError,
    ReceiptValidationError,
    SelfApprovalError,
    StockPortUnavailableError,
)

TODAY = date(2026, 12, 9)
D = Decimal


def dec(lo: int = 1, hi: int = 50) -> st.SearchStrategy[Decimal]:
    return st.integers(lo, hi).map(Decimal)


# ---------- số lượng ----------
def test_to_qty_rejects_float_and_nonpositive() -> None:
    with pytest.raises(InvalidQuantityError):
        to_qty(1.5)
    with pytest.raises(InvalidQuantityError):
        to_qty("0")
    with pytest.raises(InvalidQuantityError):
        to_qty("NaN")
    assert to_qty("0", allow_zero=True) == 0
    assert to_qty("2.5") == D("2.5")


# ---------- nhập kho ----------
def _line(**kw: object) -> receiving.ReceiptLine:
    base: dict[str, object] = {"item": "A", "qty": D(5), "remaining": D(10)}
    base.update(kw)
    return receiving.ReceiptLine(**base)  # type: ignore[arg-type]


def test_receipt_validation_rules() -> None:
    assert receiving.validate_line(_line(), TODAY) == []
    assert "QTY_OVER_REMAINING" in receiving.validate_line(_line(qty=D(11)), TODAY)
    assert "QTY_NOT_POSITIVE" in receiving.validate_line(_line(qty=D(0)), TODAY)
    assert "LOT_REQUIRED" in receiving.validate_line(_line(tracking="lot"), TODAY)
    needs = _line(tracking="lot", lot="L1", needs_expiry=True)
    assert "EXPIRY_REQUIRED" in receiving.validate_line(needs, TODAY)
    past = _line(tracking="lot", lot="L1", needs_expiry=True, expiry=TODAY - timedelta(days=1))
    assert "EXPIRY_PASSED" in receiving.validate_line(past, TODAY)
    ser = _line(tracking="serial", qty=D(2), serials=("a", "A"))
    assert "SERIAL_MISMATCH" in receiving.validate_line(ser, TODAY)
    ok = _line(tracking="serial", qty=D(2), serials=("a", "b"))
    assert receiving.validate_line(ok, TODAY) == []


def test_serial_reconcile_case_insensitive() -> None:
    r = receiving.reconcile_serials(["a1", "A1", "z9"], ["A1", "B2"])
    assert r.duplicate == ("A1",)
    assert r.missing == ("B2",)
    assert r.extra == ("z9",)
    assert receiving.reconcile_serials(["x"], None).extra == ()


def test_existing_lot_checks() -> None:
    e = receiving.check_existing_lot(
        item="A", expiry=TODAY, existing_item="B", existing_expiry=TODAY + timedelta(days=1)
    )
    assert set(e) == {"LOT_OTHER_ITEM", "LOT_EXPIRY_DIFFERS"}
    assert (
        receiving.check_existing_lot(
            item="A", expiry=None, existing_item=None, existing_expiry=None
        )
        == []
    )


def test_post_receipt_ok_and_error() -> None:
    out = receiving.post_receipt({}, "W", [_line(lot="L")], TODAY)
    assert out == {("W", "A", "L"): D(5)}
    with pytest.raises(ReceiptValidationError):
        receiving.post_receipt({}, "W", [_line(qty=D(99))], TODAY)
    plan = receiving.simulate_receipt({}, "W", [_line()], TODAY)
    assert plan.remaining_after == {0: D(5)}


# ---------- xuất kho ----------
STOCK: dict[Key, Decimal] = {("W", "A", "L1"): D(5), ("W", "A", "L2"): D(5), ("W", "A", "L3"): D(5)}
EXP = {
    "L1": TODAY + timedelta(days=100),
    "L2": TODAY + timedelta(days=30),
    "L3": TODAY - timedelta(days=1),
}


def test_issue_fefo_skips_expired_and_prefers_earlier() -> None:
    plan, out = issuing.simulate_issue(STOCK, "W", "A", D(7), TODAY, expiries=EXP)
    assert plan.picks == (("L2", D(5)), ("L1", D(2)))
    assert out[("W", "A", "L3")] == D(5)  # lô hết hạn không bị đụng


def test_issue_no_expiry_last_and_bigger_first_on_tie() -> None:
    lots = [
        issuing.LotStock("N", D(9)),
        issuing.LotStock("S", D(1), TODAY + timedelta(days=10)),
        issuing.LotStock("B", D(8), TODAY + timedelta(days=10)),
    ]
    plan = issuing.plan_issue(lots, D(15), TODAY)
    assert [lot for lot, _ in plan.picks] == ["B", "S", "N"]


def test_issue_designated_lot_only() -> None:
    plan, _ = issuing.simulate_issue(
        STOCK, "W", "A", D(3), TODAY, expiries=EXP, designated_lot="L1"
    )
    assert plan.picks == (("L1", D(3)),)
    with pytest.raises(IssueValidationError):
        issuing.simulate_issue(STOCK, "W", "A", D(6), TODAY, expiries=EXP, designated_lot="L1")
    with pytest.raises(IssueValidationError):
        issuing.simulate_issue(STOCK, "W", "A", D(1), TODAY, expiries=EXP, designated_lot="L3")


def test_issue_shortage_not_partial() -> None:
    plan, out = issuing.simulate_issue(STOCK, "W", "A", D(11), TODAY, expiries=EXP)
    assert plan.shortage == D(1) and out == STOCK
    with pytest.raises(IssueValidationError):
        issuing.post_issue(STOCK, "W", "A", D(11), TODAY, expiries=EXP)


# ---------- chuyển kho ----------
def test_transfer_two_phase_and_partial() -> None:
    s0: dict[Key, Decimal] = {("S", "A", "L"): D(10)}
    t = transfer.Transfer("T1", "S", "D", (transfer.TransferLine("A", "L", D(10)),))
    s1, t1 = transfer.dispatch(s0, t)
    assert s1 == {(transfer.transit_wh("T1"), "A", "L"): D(10)}
    s2, t2 = transfer.receive(s1, t1, {("A", "L"): D(6)})
    assert t2.state is transfer.TransferState.IN_TRANSIT and s2[("D", "A", "L")] == D(6)
    s3, t3 = transfer.return_remaining(s2, t2, final=transfer.TransferState.RECEIVED)
    assert s3 == {("D", "A", "L"): D(6), ("S", "A", "L"): D(4)}
    assert t3.state is transfer.TransferState.RECEIVED and total_qty(s3) == D(10)
    with pytest.raises(InvalidTransitionError):
        transfer.dispatch(s3, t3)
    with pytest.raises(InventoryOpsError):
        transfer.receive(s1, t1, {("A", "L"): D(11)})


def test_transfer_rejects_insufficient_and_same_wh() -> None:
    t = transfer.Transfer("T", "S", "D", (transfer.TransferLine("A", "L", D(1)),))
    with pytest.raises(NegativeStockError):
        transfer.dispatch({}, t)
    same = transfer.Transfer("T", "S", "S", t.lines)
    with pytest.raises(InventoryOpsError):
        transfer.dispatch({("S", "A", "L"): D(1)}, same)


# ---------- wave ----------
def _lots() -> list[wave.WaveLot]:
    return [
        wave.WaveLot("A", "L1", D(6), TODAY + timedelta(days=60), "B-02"),
        wave.WaveLot("A", "L2", D(6), TODAY + timedelta(days=20), "A-01"),
        wave.WaveLot("A", "L3", D(9), TODAY - timedelta(days=2), "A-02"),  # hết hạn
        wave.WaveLot("A", "L4", D(5), None, "A-03"),
    ]


def test_wave_basic_fefo_and_route_order() -> None:
    orders = [
        wave.PickOrder("O1", (("A", D(8)),), 1),
        wave.PickOrder("O2", (("A", D(7)),), 2),
    ]
    plan = wave.plan_wave(orders, _lots(), TODAY)
    used = {(a.lot) for a in plan.allocations}
    assert "L3" not in used
    assert plan.shortages == ()
    locs = [p.location for p in plan.pick_list]
    assert locs == sorted(locs)


def test_wave_all_or_nothing_and_shortage() -> None:
    orders = [wave.PickOrder("O1", (("A", D(18)),)), wave.PickOrder("O2", (("A", D(3)),))]
    p1 = wave.plan_wave(orders, _lots(), TODAY, allow_partial=False)
    assert p1.shortages == (("O1", "A", D(1)),)
    assert sum(a.qty for a in p1.allocations if a.order_id == "O2") == 3
    p2 = wave.plan_wave(orders, _lots(), TODAY, allow_partial=True)
    assert sum(a.qty for a in p2.allocations) == 17
    assert p2.shortages == (("O1", "A", D(1)), ("O2", "A", D(3)))


def test_wave_state_machine() -> None:
    s = wave.advance(wave.WaveState.DRAFT, wave.WaveState.RELEASED)
    s = wave.advance(s, wave.WaveState.PICKING)
    assert wave.advance(s, wave.WaveState.DONE) is wave.WaveState.DONE
    with pytest.raises(InvalidTransitionError):
        wave.advance(wave.WaveState.DONE, wave.WaveState.RELEASED)


def test_commit_wave_reduces_stock() -> None:
    plan = wave.plan_wave([wave.PickOrder("O", (("A", D(4)),))], _lots(), TODAY)
    stock: dict[Key, Decimal] = {("W", x.item, x.lot): x.qty for x in _lots()}
    out = wave.commit_wave(stock, "W", plan)
    assert total_qty(out) == total_qty(stock) - 4


# ---------- kiểm kê ----------
def test_stocktake_flow_and_guards() -> None:
    s = stocktake.StocktakeState.DRAFT
    for nxt in (
        stocktake.StocktakeState.COUNTING,
        stocktake.StocktakeState.PENDING_APPROVAL,
        stocktake.StocktakeState.COUNTING,  # từ chối -> đếm lại
        stocktake.StocktakeState.PENDING_APPROVAL,
        stocktake.StocktakeState.APPROVED,
        stocktake.StocktakeState.ADJUSTED,
    ):
        s = stocktake.advance(s, nxt)
    with pytest.raises(InvalidTransitionError):
        stocktake.advance(stocktake.StocktakeState.DRAFT, stocktake.StocktakeState.APPROVED)
    with pytest.raises(SelfApprovalError):
        stocktake.approve_guard("u1", "u1")
    stocktake.approve_guard("u1", "u2")


def test_stocktake_uncounted_lines_ignored() -> None:
    book = {("A", "L1"): D(5), ("A", "L2"): D(3)}
    vs = stocktake.compute_variances(book, {("A", "L1"): D(4)})
    assert [(v.lot, v.diff) for v in vs] == [("L1", D(-1))]


# ---------- việc kho ----------
def test_job_internal_flow_and_cash_rule() -> None:
    j = jobmod.Job("J1")
    j = jobmod.pick_done(j, (("L1", D(2)),))
    j = jobmod.ship(j)
    assert j.stage is jobmod.Stage.IN_DELIVERY
    with pytest.raises(InventoryOpsError):
        jobmod.delivered(
            jobmod.Job("J", stage=jobmod.Stage.IN_DELIVERY, ship_method="Ship (COD)"), D(5), TODAY
        )
    done = jobmod.delivered(j, D(5), TODAY)
    assert done.stage is jobmod.Stage.DONE and done.cash_collected == D(5)
    with pytest.raises(InvalidTransitionError):
        jobmod.pick_done(done, ())


def test_job_remote_pending_resend() -> None:
    j = jobmod.Job("J", remote_owner=True)
    held = jobmod.ship(j, jobmod.RemoteResult.TRANSIENT)
    assert held.stage is jobmod.Stage.PENDING_SEND and held.pending_action == "ship"
    with pytest.raises(InvalidTransitionError, match="Gửi lại"):
        jobmod.delivered(held, D(0), TODAY)
    with pytest.raises(InventoryOpsError):
        jobmod.ship(j, jobmod.RemoteResult.BUSINESS)
    assert jobmod.resend(held, jobmod.RemoteResult.OK).stage is jobmod.Stage.IN_DELIVERY
    assert jobmod.cancel(held).stage is jobmod.Stage.CANCELLED
    off = jobmod.Job("J", remote_owner=True, connection_enabled=False)
    with pytest.raises(InventoryOpsError):
        jobmod.ship(off, jobmod.RemoteResult.OK)


def test_job_failed_cancel_sync_purge_band() -> None:
    d = jobmod.Job("J", stage=jobmod.Stage.IN_DELIVERY)
    assert jobmod.delivery_failed(d, "khách vắng").stage is jobmod.Stage.FAILED
    with pytest.raises(InventoryOpsError):
        jobmod.delivery_failed(d, " ")
    with pytest.raises(InvalidTransitionError):
        jobmod.cancel(d)
    assert jobmod.sync_from_remote(None, "Đang giao", "J") is None
    created = jobmod.sync_from_remote(None, "Đang đóng gói", "J")
    assert created is not None and created.stage is jobmod.Stage.NEED_PICK
    assert jobmod.sync_from_remote(d, "Hủy", "J") == d
    fin = jobmod.delivered(d, D(0), TODAY - timedelta(days=31))
    assert jobmod.purge_due(fin, TODAY) and not jobmod.purge_due(fin, TODAY - timedelta(days=20))
    assert jobmod.purge_pii(jobmod.Job("J", recipient="x")).recipient == ""
    assert jobmod.expiry_band(TODAY + timedelta(days=100), TODAY) == "red"
    assert jobmod.expiry_band(TODAY + timedelta(days=200), TODAY) == "yellow"
    assert jobmod.expiry_band(TODAY + timedelta(days=300), TODAY) == "ok"
    assert jobmod.expiry_band(None, TODAY) == "none"
    assert [s for s in jobmod.Stage].__len__() == 7


# ---------- ports ----------
def test_null_port_and_in_memory_idempotent() -> None:
    n = ports.NullStockPort()
    assert n.snapshot(["W"], []) == {}
    with pytest.raises(StockPortUnavailableError):
        n.post_movements({("W", "A", ""): D(1)}, ref="r", idempotency_key="k")
    m = ports.InMemoryStockPort({("W", "A", ""): D(3)})
    m.post_movements({("W", "A", ""): D(2)}, ref="r", idempotency_key="k")
    m.post_movements({("W", "A", ""): D(2)}, ref="r", idempotency_key="k")
    assert m.stock[("W", "A", "")] == D(5)
    with pytest.raises(StockPortUnavailableError):
        m.post_movements({("W", "A", ""): D(-9)}, ref="r", idempotency_key="k2")
    assert ports.diff_movements({("W", "A", ""): D(1)}, {("W", "A", ""): D(1)}) == {}


# ======================= Hypothesis =======================
WH = ["W1", "W2"]
ITEMS = ["A", "B"]
LOTS = ["L1", "L2", "L3"]

op_st = st.one_of(
    st.tuples(
        st.just("rcv"), st.sampled_from(WH), st.sampled_from(ITEMS), st.sampled_from(LOTS), dec()
    ),
    st.tuples(
        st.just("iss"), st.sampled_from(WH), st.sampled_from(ITEMS), st.sampled_from(LOTS), dec()
    ),
    st.tuples(st.just("iss_fefo"), st.sampled_from(WH), st.sampled_from(ITEMS), st.just(""), dec()),
    st.tuples(
        st.just("xfer"), st.sampled_from(WH), st.sampled_from(ITEMS), st.sampled_from(LOTS), dec()
    ),
)


@settings(max_examples=200, deadline=None)
@given(st.lists(op_st, max_size=40))
def test_random_ops_never_negative_and_totals_exact(
    ops: list[tuple[str, str, str, str, Decimal]],
) -> None:
    stock: dict[Key, Decimal] = {}
    expected = D(0)
    n = 0
    for kind, wh, item, lot, q in ops:
        n += 1
        try:
            if kind == "rcv":
                stock = receiving.post_receipt(
                    stock, wh, [receiving.ReceiptLine(item, q, q, lot=lot)], TODAY
                )
                expected += q
            elif kind == "iss":
                stock = issuing.post_issue(stock, wh, item, q, TODAY, designated_lot=lot)
                expected -= q
            elif kind == "iss_fefo":
                stock = issuing.post_issue(stock, wh, item, q, TODAY)
                expected -= q
            else:
                dst = WH[1] if wh == WH[0] else WH[0]
                t = transfer.Transfer(f"T{n}", wh, dst, (transfer.TransferLine(item, lot, q),))
                s1, t1 = transfer.dispatch(stock, t)
                half = q / 2
                s2, t2 = transfer.receive(s1, t1, {(item, lot): half})
                s3, _ = transfer.return_remaining(s2, t2, final=transfer.TransferState.RECEIVED)
                stock = s3
        except (NegativeStockError, IssueValidationError):
            pass
        assert all(v >= 0 for v in stock.values())
        assert total_qty(stock) == expected


@settings(max_examples=150, deadline=None)
@given(
    st.dictionaries(st.sampled_from(LOTS), dec(), min_size=1),
    st.lists(st.tuples(st.sampled_from(LOTS), dec(0, 60)), max_size=6),
)
def test_transfer_conserves_total(src: dict[str, Decimal], recv: list[tuple[str, Decimal]]) -> None:
    stock: dict[Key, Decimal] = {("S", "A", lot): q for lot, q in src.items()}
    lines = tuple(transfer.TransferLine("A", lot, q) for lot, q in src.items())
    t = transfer.Transfer("T", "S", "D", lines)
    total = total_qty(stock)
    stock, t = transfer.dispatch(stock, t)
    assert total_qty(stock) == total
    for lot, q in recv:
        if t.state is not transfer.TransferState.IN_TRANSIT:
            break
        line = (
            next(x for x in t.lines if x.lot == lot) if any(x.lot == lot for x in t.lines) else None
        )
        if line is None:
            continue
        take = min(q, line.in_transit)
        stock, t = transfer.receive(stock, t, {("A", lot): take})
        assert total_qty(stock) == total
    if t.state is transfer.TransferState.IN_TRANSIT:
        stock, t = transfer.return_remaining(stock, t, final=transfer.TransferState.CANCELLED)
    assert total_qty(stock) == total
    assert all(k[0] in ("S", "D") for k in stock), "không còn hàng kẹt ở kho đường sau khi chốt"


lot_st = st.lists(
    st.tuples(
        dec(0, 30),
        st.one_of(st.none(), st.integers(-5, 200)),
        st.sampled_from(["A-01", "A-02", "B-01"]),
    ),
    min_size=0,
    max_size=6,
)
order_st = st.lists(
    st.lists(st.tuples(st.sampled_from(["A", "B"]), dec(1, 25)), min_size=1, max_size=3),
    max_size=5,
)


@settings(max_examples=200, deadline=None)
@given(lot_st, lot_st, order_st, st.booleans())
def test_wave_never_oversells_and_respects_fefo(
    la: list[tuple[Decimal, int | None, str]],
    lb: list[tuple[Decimal, int | None, str]],
    raw_orders: list[list[tuple[str, Decimal]]],
    partial: bool,
) -> None:
    lots: list[wave.WaveLot] = []
    for item, src in (("A", la), ("B", lb)):
        for i, (q, days, loc) in enumerate(src):
            exp = None if days is None else TODAY + timedelta(days=days)
            lots.append(wave.WaveLot(item, f"{item}{i}", q, exp, loc))
    orders = [wave.PickOrder(f"O{i}", tuple(ls), i % 3) for i, ls in enumerate(raw_orders)]
    plan = wave.plan_wave(orders, lots, TODAY, allow_partial=partial)

    used: dict[tuple[str, str], Decimal] = {}
    for a in plan.allocations:
        used[(a.item, a.lot)] = used.get((a.item, a.lot), D(0)) + a.qty
    by_key = {(x.item, x.lot): x for x in lots}
    for k, u in used.items():
        assert u <= by_key[k].qty  # không vượt tồn
        exp = by_key[k].expiry
        assert exp is None or exp >= TODAY  # không lấy lô hết hạn
    # FEFO: lô dùng thì mọi lô đứng trước (cùng mặt hàng, còn hạn) phải đã dùng hết
    for item in ("A", "B"):
        elig = sorted(
            (
                issuing.LotStock(x.lot, x.qty, x.expiry)
                for x in lots
                if x.item == item
                and issuing.is_eligible(issuing.LotStock(x.lot, x.qty, x.expiry), TODAY)
            ),
            key=issuing.fefo_key,
        )
        for j, lot in enumerate(elig):
            if used.get((item, lot.lot), D(0)) > 0:
                for earlier in elig[:j]:
                    assert used.get((item, earlier.lot), D(0)) == earlier.qty
    # pick list khớp tổng cấp phát
    assert sum((p.qty for p in plan.pick_list), D(0)) == sum(used.values(), D(0))
    # sổ sau commit không âm
    stock: dict[Key, Decimal] = {("W", x.item, x.lot): x.qty for x in lots if x.qty > 0}
    out = wave.commit_wave(stock, "W", plan)
    assert all(v >= 0 for v in out.values())


@settings(max_examples=200, deadline=None)
@given(
    st.dictionaries(
        st.tuples(st.sampled_from(ITEMS), st.sampled_from(LOTS)), dec(1, 40), min_size=1
    ),
    st.dictionaries(st.tuples(st.sampled_from(ITEMS), st.sampled_from(LOTS)), dec(0, 80)),
)
def test_stocktake_adjustment_equals_variance(
    book: dict[tuple[str, str], Decimal], counted: dict[tuple[str, str], Decimal]
) -> None:
    stock: dict[Key, Decimal] = {("W", i, lot): q for (i, lot), q in book.items()}
    snap = stocktake.snapshot_book(stock, "W")
    assert snap == book
    vs = stocktake.compute_variances(snap, counted)
    out = stocktake.post_adjustment(stock, "W", vs)
    for (i, lot), c in counted.items():
        assert out.get(("W", i, lot), D(0)) == c  # kho khớp số đếm
    for k, q in stock.items():
        if (k[1], k[2]) not in counted:
            assert out[k] == q  # dòng chưa đếm không đổi
    assert total_qty(out) - total_qty(stock) == sum((v.diff for v in vs), D(0))
    assert all(v >= 0 for v in out.values())
