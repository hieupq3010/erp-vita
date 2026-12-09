"""Vòng đời PO của yêu cầu mua hàng: bảng chuyển trạng thái thuần + service (frappe giả)."""

from __future__ import annotations

import json
from decimal import Decimal as D
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.purchase.domain import request as pr
from vita_erp.vita_core.contracts import DirectApproval

ALL_STATES = [
    pr.DRAFT,
    pr.PENDING_APPROVAL,
    pr.APPROVED,
    pr.REJECTED,
    pr.PO_CREATED,
    pr.PARTIALLY_RECEIVED,
    pr.COMPLETED,
    pr.CANCELLED,
]
ALL_EVENTS = [
    pr.SUBMIT,
    pr.APPROVE,
    pr.REJECT,
    pr.REOPEN,
    pr.CREATE_PO,
    pr.RECEIVE_PARTIAL,
    pr.RECEIVE_FULL,
    pr.CANCEL,
]


def test_existing_transitions_still_valid() -> None:
    assert pr.next_status(pr.DRAFT, pr.SUBMIT) == pr.PENDING_APPROVAL
    assert pr.next_status(pr.PENDING_APPROVAL, pr.APPROVE) == pr.APPROVED
    assert pr.next_status(pr.PENDING_APPROVAL, pr.REJECT) == pr.REJECTED
    assert pr.next_status(pr.REJECTED, pr.REOPEN) == pr.DRAFT


def test_po_happy_path_and_partial_loops() -> None:
    assert pr.next_status(pr.APPROVED, pr.CREATE_PO) == pr.PO_CREATED
    assert pr.next_status(pr.PO_CREATED, pr.RECEIVE_PARTIAL) == pr.PARTIALLY_RECEIVED
    assert pr.next_status(pr.PARTIALLY_RECEIVED, pr.RECEIVE_PARTIAL) == pr.PARTIALLY_RECEIVED
    assert pr.next_status(pr.PARTIALLY_RECEIVED, pr.RECEIVE_FULL) == pr.COMPLETED
    assert pr.next_status(pr.PO_CREATED, pr.RECEIVE_FULL) == pr.COMPLETED


@pytest.mark.parametrize(
    "state", [pr.DRAFT, pr.PENDING_APPROVAL, pr.APPROVED, pr.REJECTED, pr.PO_CREATED]
)
def test_cancel_legal_before_any_receipt(state: str) -> None:
    assert pr.next_status(state, pr.CANCEL) == pr.CANCELLED


@pytest.mark.parametrize("state", ALL_STATES)
@pytest.mark.parametrize("event", [*ALL_EVENTS, "bogus"])
def test_every_pair_is_either_in_table_or_bad_transition(state: str, event: str) -> None:
    if (state, event) in pr.TRANSITIONS:
        assert pr.next_status(state, event) == pr.TRANSITIONS[(state, event)]
        return
    with pytest.raises(pr.BadTransitionError) as ei:
        pr.next_status(state, event)
    assert ei.value.code == "ERR_BAD_TRANSITION" and ei.value.http_status == 409


@pytest.mark.parametrize(
    ("state", "event"),
    [
        (pr.DRAFT, pr.CREATE_PO),
        (pr.PENDING_APPROVAL, pr.CREATE_PO),
        (pr.REJECTED, pr.CREATE_PO),
        (pr.APPROVED, pr.RECEIVE_FULL),
        (pr.APPROVED, pr.RECEIVE_PARTIAL),
        (pr.PO_CREATED, pr.CREATE_PO),
        (pr.PARTIALLY_RECEIVED, pr.CANCEL),
        (pr.COMPLETED, pr.CANCEL),
        (pr.COMPLETED, pr.RECEIVE_PARTIAL),
        (pr.CANCELLED, pr.CANCEL),
        (pr.CANCELLED, pr.REOPEN),
        (pr.CANCELLED, pr.SUBMIT),
    ],
)
def test_illegal_po_transitions(state: str, event: str) -> None:
    with pytest.raises(pr.BadTransitionError) as ei:
        pr.next_status(state, event)
    assert ei.value.code == "ERR_BAD_TRANSITION"


def test_terminal_states_have_no_exit() -> None:
    for terminal in (pr.COMPLETED, pr.CANCELLED):
        assert not [k for k in pr.TRANSITIONS if k[0] == terminal]


def test_plan_receipt_partial_then_full() -> None:
    total, event = pr.plan_receipt(D(10), D(0), D(4))
    assert (total, event) == (D(4), pr.RECEIVE_PARTIAL)
    total, event = pr.plan_receipt(D(10), total, None)  # nhận nốt
    assert (total, event) == (D(10), pr.RECEIVE_FULL)


@pytest.mark.parametrize(
    ("ordered", "received", "delta"),
    [
        (D(10), D(0), D(0)),
        (D(10), D(0), D(-1)),
        (D(10), D(8), D(3)),  # vượt đặt
        (D(0), D(0), D(1)),  # chưa đặt gì
        (D(10), D(10), None),  # đã nhận đủ, nhận nốt = 0
        (D(10), D(0), D("NaN")),
    ],
)
def test_plan_receipt_rejects_bad_input(ordered: D, received: D, delta: D | None) -> None:
    with pytest.raises(pr.InvalidReceiptError) as ei:
        pr.plan_receipt(ordered, received, delta)
    assert ei.value.code == "ERR_INVALID_RECEIPT"


@given(
    ordered=st.integers(min_value=1, max_value=10_000),
    steps=st.lists(st.integers(min_value=1, max_value=500), min_size=1, max_size=30),
)
def test_receipts_never_exceed_ordered_and_complete_exactly(ordered: int, steps: list[int]) -> None:
    received, status = D(0), pr.PO_CREATED
    for s in steps:
        try:
            received, event = pr.plan_receipt(D(ordered), received, D(s))
        except pr.InvalidReceiptError:
            continue
        status = pr.next_status(status, event)
        assert received <= ordered
        assert (status == pr.COMPLETED) == (received == ordered)
        if status == pr.COMPLETED:
            break


def test_parse_qty_rejects_float() -> None:
    with pytest.raises(pr.InvalidLineError):
        pr.parse_qty(1.5, "qty")
    assert pr.parse_qty("2.5", "qty") == D("2.5")


# ---------------- service (frappe giả) ----------------

LINES = json.dumps([{"qty": "6", "unit_price": "10"}, {"qty": "4", "unit_price": "5"}])


class SpyApproval(DirectApproval):
    def __init__(self, closed: int = 0) -> None:
        self.closed = closed
        self.calls: list[tuple[str, str, str]] = []

    def cancel_open_requests(self, doctype: str, name: str, reason: str) -> int:
        self.calls.append((doctype, name, reason))
        return self.closed


@pytest.fixture
def svc(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.modules.purchase.services import request_service as s

    spy = SpyApproval(closed=1)

    class _Ports:
        approval = spy

    monkeypatch.setattr(s, "get_ports", lambda: _Ports())
    s.spy = spy  # type: ignore[attr-defined]
    return s


def _seed(fake: Any, status: str, name: str = "PR-1") -> None:
    fake.put("Vita Purchase Request", name, status=status, lines_json=LINES, received_qty="0")


def test_service_full_lifecycle(fake_frappe: Any, svc: Any) -> None:
    _seed(fake_frappe, pr.APPROVED)
    assert svc.create_po("PR-1", " PO-77 ")["status"] == pr.PO_CREATED
    assert fake_frappe.row("Vita Purchase Request", "PR-1")["po_reference"] == "PO-77"
    r = svc.mark_received("PR-1", "4")
    assert (r["status"], r["received_qty"], r["ordered_qty"]) == (pr.PARTIALLY_RECEIVED, "4", "10")
    r = svc.mark_received("PR-1", "5")
    assert r["status"] == pr.PARTIALLY_RECEIVED
    r = svc.mark_received("PR-1")  # nhận nốt
    assert (r["status"], r["received_qty"]) == (pr.COMPLETED, "10")


def test_service_receive_over_or_illegal_state(fake_frappe: Any, svc: Any) -> None:
    _seed(fake_frappe, pr.PO_CREATED)
    with pytest.raises(pr.InvalidReceiptError):
        svc.mark_received("PR-1", "11")
    _seed(fake_frappe, pr.APPROVED, "PR-2")
    with pytest.raises(pr.BadTransitionError):
        svc.mark_received("PR-2", "1")  # chưa tạo PO
    assert fake_frappe.row("Vita Purchase Request", "PR-2")["status"] == pr.APPROVED
    with pytest.raises(pr.BadTransitionError):
        svc.create_po("PR-1")  # đã PO Created


def test_service_cancel_closes_approvals_and_is_idempotent(fake_frappe: Any, svc: Any) -> None:
    _seed(fake_frappe, pr.PENDING_APPROVAL)
    out = svc.cancel("PR-1", "  nhầm   nhà cung cấp ")
    assert out == {"name": "PR-1", "status": pr.CANCELLED, "approvals_closed": 1}
    assert svc.spy.calls == [("Vita Purchase Request", "PR-1", pr.CANCEL_REASON)]
    assert (
        fake_frappe.row("Vita Purchase Request", "PR-1")["cancel_reason"] == "nhầm   nhà cung cấp"
    )
    again = svc.cancel("PR-1")
    assert again["approvals_closed"] == 0 and len(svc.spy.calls) == 1


def test_service_cancel_refused_after_receipt(fake_frappe: Any, svc: Any) -> None:
    _seed(fake_frappe, pr.PARTIALLY_RECEIVED)
    with pytest.raises(pr.BadTransitionError):
        svc.cancel("PR-1")
    assert svc.spy.calls == []
    assert fake_frappe.row("Vita Purchase Request", "PR-1")["status"] == pr.PARTIALLY_RECEIVED


def test_api_permissions_per_action(
    fake_frappe: Any, svc: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.api import endpoints as api

    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(api, "check", lambda m, a, *_: seen.append((m, a)))
    _seed(fake_frappe, pr.APPROVED)
    fake_frappe.put("Vita Module Config", "c1", module_id="mod_purchase", enabled=1)
    api.create_po("PR-1")
    api.mark_received("PR-1", "1")
    _seed(fake_frappe, pr.APPROVED)
    api.cancel_request("PR-1", "x")
    assert seen == [
        ("mod_purchase", "write"),
        ("mod_purchase", "write"),
        ("mod_purchase", "cancel"),
    ]


def test_api_blocked_when_module_disabled(fake_frappe: Any, svc: Any) -> None:
    from vita_erp.modules.purchase.api import endpoints as api

    fake_frappe.put("Vita Module Config", "c1", module_id="mod_purchase", enabled=0)
    _seed(fake_frappe, pr.APPROVED)
    for call in (
        lambda: api.create_po("PR-1"),
        lambda: api.mark_received("PR-1"),
        lambda: api.cancel_request("PR-1"),
    ):
        with pytest.raises(fake_frappe.PermissionError, match="ERR_MODULE_DISABLED"):
            call()
    assert fake_frappe.local.response["http_status_code"] == 403
    assert fake_frappe.row("Vita Purchase Request", "PR-1")["status"] == pr.APPROVED
