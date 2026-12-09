"""Cấp duyệt theo tên vai trò + xác nhận/huỷ báo giá qua StockReservationPort (không cần frappe)."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.composition import build_ports
from vita_erp.modules.approvals.domain import serialization as ser
from vita_erp.modules.approvals.domain.engine import Flow
from vita_erp.modules.inventory.domain import reservation_state as rs
from vita_erp.modules.sales.domain import quotation as q
from vita_erp.vita_core.contracts import NoStockReservation, StockRequest
from vita_erp.vita_core.errors import (
    InsufficientStockError,
    ModuleDisabledError,
    NoApproverError,
)

# ---- approvals: tên cấp duyệt -> user ----

DIRECTORY: dict[str, list[str]] = {
    "Direct Manager": ["boss@x"],
    "Director": ["dir1@x", "dir2@x", "req@x"],
    "HR Manager": ["hr@x"],
}


def _resolve(name: str, requester: str) -> Collection[str]:
    return DIRECTORY.get(name, [])


def _is_user(name: str) -> bool:
    return "@" in name


def test_role_names_become_user_sets_not_characters() -> None:
    out = ser.resolve_level_specs(["Direct Manager", "Director"], "req@x", _resolve, _is_user)
    assert out == [
        {"approvers": ["boss@x"], "quorum": 1},
        {"approvers": ["dir1@x", "dir2@x"], "quorum": 1},  # requester bị loại
    ]
    flow = Flow("req@x", ser.levels_from_spec(out))
    assert all(len(a) > 1 for lv in flow.levels for a in lv.approvers)


def test_explicit_user_ids_pass_through_and_mapping_quorum_clamped() -> None:
    out = ser.resolve_level_specs(
        [["a@x", "b@x"], {"approvers": ["Director"], "quorum": 5}, "c@x"],
        "req@x",
        _resolve,
        _is_user,
    )
    assert out[0] == {"approvers": ["a@x", "b@x"], "quorum": 1}
    assert out[1] == {"approvers": ["dir1@x", "dir2@x"], "quorum": 2}
    assert out[2]["approvers"] == ["c@x"]


def test_missing_approver_raises_err_no_approver() -> None:
    with pytest.raises(NoApproverError) as e:
        ser.resolve_level_specs(["Direct Manager", "Nobody"], "req@x", _resolve, _is_user)
    assert e.value.code == "ERR_NO_APPROVER" and e.value.http_status == 409


def test_only_requester_in_level_is_no_approver() -> None:
    with pytest.raises(NoApproverError):
        ser.resolve_level_specs(["req@x"], "req@x", _resolve, _is_user)


def test_last_level_stays_pending_ceo_t5() -> None:
    from datetime import datetime, timedelta

    out = ser.resolve_level_specs(["Director"], "req@x", _resolve, _is_user)
    flow = Flow("req@x", ser.levels_from_spec(out))
    now = datetime(2026, 12, 9, 9, 0)
    late = ser.request_status(flow, now + timedelta(days=30), now, False)
    assert late == ser.PENDING_CEO_T5  # quá SLA vẫn chờ, không tự duyệt


_USERS = st.sampled_from(["u1@x", "u2@x", "u3@x", "req@x"])


@given(
    st.dictionaries(
        st.sampled_from(["Direct Manager", "Director", "CEO"]),
        st.lists(_USERS, max_size=4),
    ),
    st.lists(st.sampled_from(["Direct Manager", "Director", "CEO"]), min_size=1, max_size=3),
)
def test_creator_never_in_any_level_property(
    directory: dict[str, list[str]], spec: list[str]
) -> None:
    def resolver(name: str, requester: str) -> Collection[str]:
        return directory.get(name, [])

    try:
        out = ser.resolve_level_specs(spec, "req@x", resolver, _is_user)
    except NoApproverError:
        return
    flow = Flow("req@x", ser.levels_from_spec(out))
    assert all("req@x" not in lv.approvers and lv.approvers for lv in flow.levels)
    assert "req@x" not in flow.levels[-1].approvers


# ---- sales: transitions mới ----


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (q.APPROVED, q.CONFIRMED),
        (q.APPROVED, q.CANCELLED),
        (q.CONFIRMED, q.CANCELLED),
        (q.PENDING, q.CANCELLED),
        (q.DRAFT, q.CANCELLED),
    ],
)
def test_new_legal_transitions(a: str, b: str) -> None:
    q.assert_transition(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (q.DRAFT, q.CONFIRMED),
        (q.PENDING, q.CONFIRMED),
        (q.CANCELLED, q.CONFIRMED),
        (q.CANCELLED, q.DRAFT),
        (q.CONFIRMED, q.APPROVED),
        (q.REJECTED, q.CANCELLED),
    ],
)
def test_new_illegal_transitions(a: str, b: str) -> None:
    with pytest.raises(q.BadTransitionError):
        q.assert_transition(a, b)


def test_stock_requirements_merge_skip_services_and_default_warehouse() -> None:
    lines = [
        {"item": "A", "qty": 2},
        {"item": "A", "qty": 3, "warehouse": "W2"},
        {"item": "A", "qty": 1},
        {"qty": 9, "unit_price": 1},  # dịch vụ
        {"item": "B", "qty": 0},
    ]
    assert q.stock_requirements(lines, "W1") == (
        StockRequest("A", "W1", D(3)),
        StockRequest("A", "W2", D(3)),
    )
    with pytest.raises(q.MissingWarehouseError):
        q.stock_requirements(lines, "")


# ---- fake port ghép với reservation_state ----


class FakePort:
    """Một kho một mặt hàng; giữ chỗ lưu (status, qty) như reservation_state."""

    def __init__(self, on_hand: D) -> None:
        self.on_hand = on_hand
        self.rows: list[tuple[str, str, D]] = []  # (reserved_for, status, qty)

    def available(self) -> D:
        return rs.available_after(self.on_hand, [(s, n) for _, s, n in self.rows])

    def reserve(self, reserved_for: str, lines: Sequence[StockRequest]) -> None:
        need = sum((ln.qty for ln in lines), D(0))
        if need > self.available():
            raise InsufficientStockError("short")
        self.rows += [(reserved_for, rs.RESERVED, ln.qty) for ln in lines]

    def release(self, reserved_for: str, reason: str) -> int:
        n = 0
        for i, (rf, st_, qty) in enumerate(self.rows):
            if rf == reserved_for and rs.can_transition(st_, rs.RELEASE):
                self.rows[i] = (rf, rs.transition(st_, rs.RELEASE), qty)
                n += 1
        return n


def _confirm(status: str, lines: list[dict[str, object]], port: FakePort) -> str:
    port.reserve("QN-1", q.confirm_plan(status, lines, "W"))
    return q.CONFIRMED


def _cancel(status: str, port: FakePort) -> str:
    q.cancel_plan(status)
    port.release("QN-1", q.CANCEL_REASON)
    return q.CANCELLED


def test_confirm_shortage_reserves_nothing() -> None:
    port = FakePort(D(5))
    lines: list[dict[str, object]] = [{"item": "A", "qty": 3}, {"item": "A", "qty": 3}]
    with pytest.raises(InsufficientStockError):
        _confirm(q.APPROVED, lines, port)
    assert port.rows == [] and port.available() == D(5)


def test_confirm_requires_approved() -> None:
    with pytest.raises(q.BadTransitionError):
        _confirm(q.DRAFT, [{"item": "A", "qty": 1}], FakePort(D(5)))


def test_cancel_is_idempotent() -> None:
    port = FakePort(D(10))
    _confirm(q.APPROVED, [{"item": "A", "qty": 4}], port)
    assert port.available() == D(6)
    assert q.cancel_plan(q.CONFIRMED) is True
    _cancel(q.CONFIRMED, port)
    assert q.cancel_plan(q.CANCELLED) is False  # huỷ lặp: không đổi trạng thái
    port.release("QN-1", q.CANCEL_REASON)  # gọi lại release không đổi tồn
    assert port.available() == D(10)


@given(
    st.integers(min_value=0, max_value=1000),
    st.lists(st.integers(min_value=1, max_value=400), min_size=1, max_size=5),
)
def test_cancel_after_confirm_restores_available(on_hand: int, qtys: list[int]) -> None:
    port = FakePort(D(on_hand))
    lines: list[dict[str, object]] = [{"item": "A", "qty": n} for n in qtys]
    try:
        _confirm(q.APPROVED, lines, port)
    except InsufficientStockError:
        assert port.available() == D(on_hand) and sum(qtys) > on_hand
        return
    assert port.available() == D(on_hand) - sum(qtys)
    _cancel(q.CONFIRMED, port)
    assert port.available() == D(on_hand)


# ---- port null-object ----


def test_null_stock_port_refuses_stock_lines_but_allows_service_only() -> None:
    port = build_ports({"mod_inventory": False}).stock_reservation
    assert isinstance(port, NoStockReservation)
    port.reserve("QN", [])  # chỉ dịch vụ: được
    assert port.release("QN", "CANCELLED") == 0
    with pytest.raises(ModuleDisabledError) as e:
        port.reserve("QN", [StockRequest("A", "W", D(1))])
    assert e.value.code == "ERR_MODULE_DISABLED"


def test_stock_port_registered_when_inventory_on() -> None:
    assert build_ports({"mod_inventory": True})._stock_impl is not None
    assert isinstance(build_ports({"mod_inventory": False}).stock_reservation, NoStockReservation)
