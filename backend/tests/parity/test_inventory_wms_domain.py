"""Domain WMS (nhóm việc theo bước, chuyến, tiền thủ kho, cận hạn, quy đổi thùng/túi)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from vita_erp.modules.inventory_ops.domain import wms
from vita_erp.modules.inventory_ops.domain.errors import InventoryOpsError
from vita_erp.modules.inventory_ops.domain.job import Stage

TODAY = date(2026, 12, 9)


def _c(n: str, st: Stage, owner: str = "A", ship: str = "Tự giao") -> wms.JobCard:
    return wms.JobCard(n, st, owner, ship)


def test_group_by_stage_orders_pending_first_and_filters() -> None:
    jobs = [
        _c("1", Stage.NEED_PICK),
        _c("2", Stage.PENDING_SEND, "B", "GHN"),
        _c("3", Stage.DONE),
        _c("4", Stage.CANCELLED),
        _c("5", Stage.IN_DELIVERY, "B"),
    ]
    g = wms.group_by_stage(jobs)
    assert next(iter(g)) == Stage.PENDING_SEND.value
    assert [c.name for c in g["Cần soạn"]] == ["1"]
    assert "3" not in [c.name for col in g.values() for c in col]
    assert [c.name for col in wms.group_by_stage(jobs, owner="B").values() for c in col] == [
        "2",
        "5",
    ]
    only = wms.group_by_stage(jobs, ship_method="GHN")
    assert [c.name for col in only.values() for c in col] == ["2"]


def test_format_packs() -> None:
    assert wms.format_packs(D(31), D(12), "thùng", "túi") == "2 thùng + 7 túi"
    assert wms.format_packs(D(24), D(12), "thùng", "túi") == "2 thùng"
    assert wms.format_packs(D(5), D(12), "thùng", "túi") == "5 túi"
    assert wms.format_packs(D(0), D(12), "thùng", "túi") == "0 túi"
    assert wms.format_packs(D(3), D(1), "thùng", "cái") == "3 cái"
    assert wms.format_packs(D("2.5"), D(12), "thùng", "túi") == "2.5 túi"
    with pytest.raises(InventoryOpsError):
        wms.format_packs(D(-1), D(12), "thùng", "túi")


def test_trip_state_and_join_rules() -> None:
    assert wms.trip_state([]) == "Trống"
    j = [wms.TripJob("a", Stage.PICKED, 0), wms.TripJob("b", Stage.PICKED, 1)]
    assert wms.trip_state(j) == "Chuẩn bị"
    j2 = [wms.TripJob("a", Stage.IN_DELIVERY, 0), wms.TripJob("b", Stage.PICKED, 1)]
    assert wms.trip_state(j2) == "Đang chạy"
    j3 = [wms.TripJob("a", Stage.DONE, 0), wms.TripJob("b", Stage.PICKED, 1)]
    assert wms.trip_state(j3) == "Đang chạy"
    j4 = [wms.TripJob("a", Stage.DONE, 0), wms.TripJob("b", Stage.FAILED, 1)]
    assert wms.trip_state(j4) == "Hoàn tất"
    wms.can_join_trip(Stage.PICKED, "Tự giao", "")
    with pytest.raises(InventoryOpsError):
        wms.can_join_trip(Stage.PICKED, "GHN", "")
    with pytest.raises(InventoryOpsError):
        wms.can_join_trip(Stage.PICKED, "Tự giao", "T1")
    with pytest.raises(InventoryOpsError):
        wms.can_join_trip(Stage.DONE, "Tự giao", "")


def test_reorder_seq_clamps() -> None:
    assert wms.reorder_seq(["a", "b", "c"], "c", 0) == ["c", "a", "b"]
    assert wms.reorder_seq(["a", "b", "c"], "a", 99) == ["b", "c", "a"]
    assert wms.reorder_seq(["a", "b", "c"], "b", -5) == ["b", "a", "c"]
    with pytest.raises(InventoryOpsError):
        wms.reorder_seq(["a"], "z", 0)


def test_cash_held_and_handover_guard() -> None:
    ev = [
        wms.CashEvent("A", "COLLECT", D(1_000_000)),
        wms.CashEvent("A", "COLLECT", D(500_000)),
        wms.CashEvent("A", "SHIP_ADVANCE", D(50_000)),
        wms.CashEvent("A", "HANDOVER", D(400_000)),
        wms.CashEvent("B", "COLLECT", D(10)),
    ]
    held = wms.cash_held(ev)
    assert held["A"]["holding"] == D(1_050_000)
    assert held["B"]["holding"] == D(10)
    wms.validate_handover(held["A"]["holding"], D(1_050_000))
    with pytest.raises(InventoryOpsError):
        wms.validate_handover(held["A"]["holding"], D(1_050_001))
    with pytest.raises(InventoryOpsError):
        wms.validate_handover(D(5), D(0))
    with pytest.raises(InventoryOpsError):
        wms.cash_held([wms.CashEvent("A", "COLLECT", D(-1))])
    with pytest.raises(InventoryOpsError):
        wms.cash_held([wms.CashEvent("A", "???", D(1))])
    assert wms.cash_held([wms.CashEvent("A", "HANDOVER", D(5))])["A"]["holding"] == D(0)


def test_expiring_lots_and_bands() -> None:
    rows = [
        wms.LotRow("W", "I1", "L-old", D(5), TODAY - timedelta(days=3)),
        wms.LotRow("W", "I1", "L-red", D(5), TODAY + timedelta(days=100)),
        wms.LotRow("W", "I2", "L-yel", D(5), TODAY + timedelta(days=200)),
        wms.LotRow("W", "I2", "L-ok", D(5), TODAY + timedelta(days=500)),
        wms.LotRow("W", "I3", "L-none", D(5), None),
        wms.LotRow("W", "I3", "L-zero", D(0), TODAY + timedelta(days=10)),
    ]
    out = wms.expiring_lots(rows, TODAY)
    assert [x["lot"] for x in out] == ["L-old", "L-red", "L-yel"]
    assert [x["band"] for x in out] == ["expired", "red", "yellow"]
    assert [x["lot"] for x in wms.expiring_lots(rows, TODAY, 180)] == ["L-old", "L-red"]


def test_below_reorder() -> None:
    out = wms.below_reorder(
        {"A": D(5), "B": D(100)}, {"A": D(20), "B": D(50), "C": D(10), "D": D(0)}
    )
    assert [(x["item"], x["short"]) for x in out] == [("A", "15"), ("C", "10")]


def test_group_stock_by_owner_sums_and_sorts_lots() -> None:
    rows = [
        wms.LotRow("W", "I1", "L2", D(3), TODAY + timedelta(days=400)),
        wms.LotRow("W", "I1", "L1", D(2), TODAY + timedelta(days=100)),
        wms.LotRow("W", "I2", "L9", D(7), None),
        wms.LotRow("W", "I2", "L8", D(0), None),
    ]
    out = wms.group_stock_by_owner(rows, {"I1": "Hynozen"}, TODAY)
    assert [o["owner"] for o in out] == ["Chưa gán chủ hàng", "Hynozen"]
    hyn = out[1]
    assert hyn["qty"] == "5"
    items = hyn["items"]
    assert isinstance(items, list)
    assert [lot["lot"] for lot in items[0]["lots"]] == ["L1", "L2"]
    assert items[0]["lots"][0]["band"] == "red"


def test_pii_due_and_job_id() -> None:
    assert wms.job_id_for_order("SO-1") == "SO:SO-1"
    d = TODAY - timedelta(days=30)
    assert wms.pii_due(d, Stage.DONE, False, TODAY)
    assert not wms.pii_due(d, Stage.IN_DELIVERY, False, TODAY)
    assert not wms.pii_due(d, Stage.DONE, True, TODAY)
    assert not wms.pii_due(TODAY - timedelta(days=29), Stage.FAILED, False, TODAY)
    assert not wms.pii_due(None, Stage.DONE, False, TODAY)
