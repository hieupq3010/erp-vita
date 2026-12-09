"""Kanban gói thầu: guard kéo thả (Hypothesis: không có đường tới trạng thái không hợp lệ), lọc, SLA."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.tender_kanban import ports
from vita_erp.modules.tender_kanban.domain import kanban as kb
from vita_erp.vita_core.errors import (
    InvalidArgumentError,
    ModuleDisabledError,
    PermissionDeniedError,
    VitaError,
)

TODAY = date(2026, 12, 9)


def card(name: str = "T1", status: str = kb.S_INVITE, **kw: object) -> kb.TenderCard:
    base: dict[str, object] = {"tender_name": name, "customer": "BV Bạch Mai", "giai_doan": ""}
    base.update(kw)
    return kb.TenderCard(name=name, status=status, **base)  # type: ignore[arg-type]


# ---- cấu trúc ----
def test_six_columns_ten_statuses() -> None:
    assert len(kb.COLUMNS) == 6 and len(kb.STATUSES) == 10 and len(set(kb.STATUSES)) == 10
    assert kb.OPEN_STATUSES == set(kb.STATUSES[:5])
    assert {kb.column_of(s) for s in kb.STATUSES} == {
        kb.C_NOTICE, kb.C_PREPARE, kb.C_SUBMIT, kb.C_OPENING, kb.C_FINAL,
    }  # fmt: skip


# ---- guard (property) ----
statuses = st.sampled_from(kb.STATUSES)
columns = st.sampled_from(kb.COLUMN_KEYS)
ket_qua = st.sampled_from(["", "thang", "thua", "x"])
trang_thai = st.one_of(st.sampled_from(["", *kb.STATUSES]), st.text(max_size=8))


@settings(max_examples=400, deadline=None)
@given(statuses, columns, ket_qua, trang_thai, st.booleans())
def test_no_path_to_invalid_state(cur: str, col: str, kq: str, tt: str, can: bool) -> None:
    try:
        plan = kb.plan_move(cur, col, ket_qua=kq, trang_thai=tt, can_drag=can)
    except (kb.KanbanTransitionError, PermissionDeniedError):
        return  # bị chặn là đúng
    assert plan.status in kb.STATUSES  # luôn là status hợp lệ
    assert can  # xem rút gọn không bao giờ kéo được
    assert plan.giai_doan == kb.label_of(col)  # giai đoạn đồng bộ với cột đích
    expected = kb.C_OPENING if col == kb.C_RESULT else col
    assert kb.column_of(plan.status) == expected
    if col == kb.C_FINAL:
        assert (kq == "thang") == (plan.status in kb.WON_STATUSES)
        assert (kq == "thua") == (plan.status in kb.LOST_STATUSES)
    assert plan.status != cur or col in (kb.C_RESULT, kb.C_OPENING)  # không phải thao tác rỗng


@settings(max_examples=200, deadline=None)
@given(statuses, st.lists(st.tuples(columns, ket_qua), max_size=8))
def test_any_move_sequence_stays_valid_and_synced(start: str, moves: list[tuple[str, str]]) -> None:
    status, gd = start, ""
    for col, kq in moves:
        try:
            plan = kb.plan_move(status, col, ket_qua=kq, current_giai_doan=gd)
        except VitaError:
            continue
        status, gd = plan.status, plan.giai_doan
        assert status in kb.STATUSES
        assert kb.reconcile(status, gd) == kb.MovePlan(status, gd)  # cặp luôn nhất quán


# ---- ví dụ theo manifest ----
def test_drop_mapping_examples() -> None:
    assert kb.plan_move(kb.S_PLAN, kb.C_PREPARE).status == kb.S_PREPARE
    assert kb.plan_move(kb.S_PREPARE, kb.C_NOTICE).status == kb.S_INVITE
    assert kb.plan_move(kb.S_SUBMITTED, kb.C_OPENING).status == kb.S_OPENING
    assert kb.plan_move(kb.S_SUBMITTED, kb.C_RESULT).giai_doan == "Kết quả lựa chọn nhà thầu"
    assert kb.plan_move(kb.S_OPENING, kb.C_FINAL, ket_qua="thang").status == kb.S_WON_ALL
    assert kb.plan_move(kb.S_OPENING, kb.C_FINAL, ket_qua="thua").status == kb.S_LOST
    assert kb.plan_move(
        kb.S_OPENING, kb.C_FINAL, ket_qua="thang", trang_thai=kb.S_SIGNED
    ).status == kb.S_SIGNED  # fmt: skip
    with pytest.raises(kb.KanbanTransitionError):
        kb.plan_move(kb.S_OPENING, kb.C_FINAL)  # thiếu kết quả
    with pytest.raises(kb.KanbanTransitionError):
        kb.plan_move(kb.S_OPENING, kb.C_FINAL, ket_qua="thang", trang_thai=kb.S_LOST)
    with pytest.raises(kb.KanbanTransitionError):
        kb.plan_move(kb.S_PREPARE, kb.C_PREPARE)  # cùng cột
    with pytest.raises(PermissionDeniedError):
        kb.plan_move(kb.S_PREPARE, kb.C_SUBMIT, can_drag=False)
    with pytest.raises(InvalidArgumentError):
        kb.plan_move("lạ", kb.C_SUBMIT)
    with pytest.raises(InvalidArgumentError):
        kb.plan_move(kb.S_PREPARE, "cot_la")


def test_reconcile_hook() -> None:
    assert kb.reconcile(kb.S_SUBMITTED, "").giai_doan == "Nộp thầu"
    assert kb.reconcile(kb.S_OPENING, "Kết quả lựa chọn nhà thầu").status == kb.S_OPENING
    assert kb.reconcile(kb.S_PREPARE, "Nộp thầu").status == kb.S_SUBMITTED
    with pytest.raises(kb.KanbanTransitionError):
        kb.reconcile(kb.S_PREPARE, "Thắng / Thua")
    with pytest.raises(InvalidArgumentError):
        kb.reconcile(kb.S_PREPARE, "không có")


# ---- SLA, nhãn hạn, lọc ----
def test_sla_bucket_pure_from_deadline() -> None:
    d = date.fromordinal
    assert kb.sla_bucket(None, TODAY) == "none"
    assert kb.sla_bucket(d(TODAY.toordinal() - 1), TODAY) == "overdue"
    assert kb.sla_bucket(TODAY, TODAY) == "due_3d"
    assert kb.sla_bucket(d(TODAY.toordinal() + 3), TODAY) == "due_3d"
    assert kb.sla_bucket(d(TODAY.toordinal() + 10), TODAY) == "due_10d"
    assert kb.sla_bucket(d(TODAY.toordinal() + 11), TODAY) == "later"


def test_deadline_label_rules() -> None:
    d = date.fromordinal
    late = card(bid_close=d(TODAY.toordinal() - 2))
    assert kb.deadline_label(late, TODAY).text.startswith("Đã đóng ")
    assert kb.deadline_label(card(bid_close=d(TODAY.toordinal() + 2)), TODAY).kind == "red"
    assert kb.deadline_label(card(bid_close=d(TODAY.toordinal() + 8)), TODAY).kind == "orange"
    assert kb.deadline_label(card(bid_close=d(TODAY.toordinal() + 30)), TODAY).kind == "green"
    sub = card(status=kb.S_SUBMITTED, bid_close=d(TODAY.toordinal() + 2))
    assert kb.deadline_label(sub, TODAY).kind == "date"  # từ Nộp thầu chỉ hiện ngày
    assert kb.deadline_label(card(status=kb.S_WON_ALL, bid_close=TODAY), TODAY).kind == "hidden"


def test_filters_hospital_owner_sla_and_kinds() -> None:
    d = date.fromordinal
    cards = [
        card("A", kb.S_INVITE, customer="BV Bạch Mai", handler="h1", bid_close=d(TODAY.toordinal() + 2)),
        card("B", kb.S_SUBMITTED, customer="Bệnh viện Chợ Rẫy", phu_trach="h2", bid_close=d(TODAY.toordinal() + 20)),
        card("C", kb.S_WON_ALL, customer="BV Bạch Mai", sales_person="h1"),
    ]  # fmt: skip

    def names(**kw: str) -> list[str]:
        return [c.name for c in kb.filter_cards(cards, kb.BoardFilter(**kw), "h1", TODAY)]

    assert names(kind="dang_theo") == ["A", "B"]
    assert names(kind="cho_ket_qua") == ["B"]
    assert names(kind="cua_toi") == ["A", "C"]
    assert names(hospital="bach mai") == ["A", "C"]  # không phân biệt dấu
    assert names(owner="h2") == ["B"]
    assert names(sla="due_3d") == ["A"]
    assert names(search="cho ray") == ["B"]
    with pytest.raises(InvalidArgumentError):
        names(sla="zzz")
    with pytest.raises(InvalidArgumentError):
        names(kind="zzz")


def test_board_puts_manual_result_card_in_column_five() -> None:
    cards = [
        card("A", kb.S_OPENING, giai_doan="Kết quả lựa chọn nhà thầu"),
        card("B", kb.S_OPENING),
    ]
    board = kb.build_board(cards, kb.BoardFilter(), "u", TODAY)
    by = {b.column.key: [c.name for c in b.cards] for b in board}
    assert by[kb.C_RESULT] == ["A"] and by[kb.C_OPENING] == ["B"] and len(board) == 6


def test_sort_by_deadline_and_cap() -> None:
    d = date.fromordinal
    many = [card(f"T{i:03d}", bid_close=d(TODAY.toordinal() + (i % 50))) for i in range(400)]
    out = kb.filter_cards(many, kb.BoardFilter(), "u", TODAY)
    assert len(out) == 300
    assert [c.bid_close for c in out] == sorted(c.bid_close for c in out if c.bid_close)


# ---- quyền xem ----
def test_view_levels_and_redaction() -> None:
    c = card(handler="h", task_assignees=frozenset({"w"}), bid_value=Decimal("5"), result_note="x")
    assert kb.view_level(c, "h", can_write=False) == "full"
    assert kb.view_level(c, "w", can_write=False) == "brief"
    assert kb.view_level(c, "z", can_write=False) == "none"
    assert kb.view_level(c, "z", can_write=True) == "full"
    r = kb.redact(c)
    assert r.bid_value is None and r.result_note == "" and r.restricted


# ---- Port + null-object ----
def test_port_null_when_tender_moq_off() -> None:
    ports.reset_registry()
    off = ports.tender_port({"mod_tender_moq": False})
    assert off.list_cards() == ()
    with pytest.raises(ModuleDisabledError):
        off.get_card("T")
    with pytest.raises(ModuleDisabledError):
        off.apply_move("T", kb.MovePlan(kb.S_PREPARE, "Chuẩn bị hồ sơ"), "u")
    assert off.can_write("T", "u") is False

    class Fake:
        def list_cards(self) -> list[kb.TenderCard]:
            return [card()]

        def get_card(self, name: str) -> kb.TenderCard:
            return card(name)

        def can_write(self, name: str, actor: str) -> bool:
            return True

        def apply_move(self, name: str, plan: kb.MovePlan, actor: str) -> None:
            return None

    ports.register(Fake)
    on = {"mod_tender_moq": True, "mod_inventory": True}
    assert len(ports.tender_port(on).list_cards()) == 1
    # phụ thuộc cứng (mod_inventory) tắt -> tender_moq hiệu lực tắt -> null-object
    assert ports.tender_port({"mod_tender_moq": True}).list_cards() == ()
    ports.reset_registry()
