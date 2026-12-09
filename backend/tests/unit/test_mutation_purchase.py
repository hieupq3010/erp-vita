"""Test biên cho purchase/domain/request.py: nhận hàng, dòng hợp lệ, parse JSON, tổng tiền, ngưỡng duyệt."""

from __future__ import annotations

import dataclasses
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.purchase.domain import request as pr


def test_error_codes_and_status() -> None:
    assert (pr.BadTransitionError.code, pr.BadTransitionError.http_status) == (
        "ERR_BAD_TRANSITION",
        409,
    )
    assert (pr.InvalidLineError.code, pr.InvalidLineError.http_status) == ("ERR_INVALID_LINE", 400)
    assert (pr.InvalidReceiptError.code, pr.InvalidReceiptError.http_status) == (
        "ERR_INVALID_RECEIPT",
        400,
    )


def test_next_status_message_and_chain() -> None:
    with pytest.raises(pr.BadTransitionError, match="cannot approve from Draft"):
        pr.next_status(pr.DRAFT, pr.APPROVE)
    assert pr.next_status(pr.PO_CREATED, pr.RECEIVE_FULL) == pr.COMPLETED
    assert pr.next_status(pr.PARTIALLY_RECEIVED, pr.RECEIVE_PARTIAL) == pr.PARTIALLY_RECEIVED


def test_ordered_qty() -> None:
    assert pr.ordered_qty([]) == D(0)
    assert pr.ordered_qty([pr.Line(D(2), D(1)), pr.Line(D("3.5"), D(1))]) == D("5.5")


# ------------------------------------------------------------ plan_receipt


def test_plan_receipt_partial_then_full() -> None:
    assert pr.plan_receipt(D(10), D(0), D(4)) == (D(4), pr.RECEIVE_PARTIAL)
    assert pr.plan_receipt(D(10), D(4), D(6)) == (D(10), pr.RECEIVE_FULL)
    assert pr.plan_receipt(D(10), D(4), None) == (D(10), pr.RECEIVE_FULL)
    assert pr.plan_receipt(D(10), D(0), None) == (D(10), pr.RECEIVE_FULL)
    assert pr.plan_receipt(D(10), D(9), D("0.5")) == (D("9.5"), pr.RECEIVE_PARTIAL)


def test_plan_receipt_received_zero_is_allowed() -> None:
    assert pr.plan_receipt(D(1), D(0), D(1)) == (D(1), pr.RECEIVE_FULL)


@pytest.mark.parametrize(
    ("ordered", "received", "delta", "msg"),
    [
        (D(0), D(0), D(1), "nothing to receive"),
        (D(-1), D(0), D(1), "nothing to receive"),
        (D(10), D(-1), D(1), "nothing to receive"),
        (D(10), D("10.01"), D(1), "nothing to receive"),
        (D(10), D(10), None, "must be positive"),
        (D(10), D(10), D(1), "must be positive|exceeds"),
        (D(10), D(0), D(0), "must be positive"),
        (D(10), D(0), D(-1), "must be positive"),
        (D(10), D(0), D("NaN"), "must be positive"),
        (D(10), D(0), D("Infinity"), "must be positive"),
        (D(10), D(5), D("5.01"), "exceeds ordered"),
        (D(10), D(0), D("10.01"), "exceeds ordered"),
    ],
)
def test_plan_receipt_rejects(ordered: D, received: D, delta: D | None, msg: str) -> None:
    with pytest.raises(pr.InvalidReceiptError, match=msg):
        pr.plan_receipt(ordered, received, delta)


def test_plan_receipt_over_received_state_is_rejected_even_with_none() -> None:
    # đã nhận vượt đặt (dữ liệu hỏng) không được "nhận nốt" ra số âm
    with pytest.raises(pr.InvalidReceiptError, match="nothing to receive"):
        pr.plan_receipt(D(10), D(11), None)


@given(
    ordered=st.integers(min_value=1, max_value=1000),
    received=st.integers(min_value=0, max_value=1000),
    delta=st.integers(min_value=-5, max_value=1100),
)
def test_plan_receipt_oracle(ordered: int, received: int, delta: int) -> None:
    ok = received <= ordered and delta > 0 and received + delta <= ordered
    if not ok:
        with pytest.raises(pr.InvalidReceiptError):
            pr.plan_receipt(D(ordered), D(received), D(delta))
        return
    total, event = pr.plan_receipt(D(ordered), D(received), D(delta))
    assert total == received + delta
    assert event == (pr.RECEIVE_FULL if received + delta == ordered else pr.RECEIVE_PARTIAL)


# ------------------------------------------------------------ Line / parse


def test_parse_qty_accepts_str_int_rejects_float() -> None:
    assert pr.parse_qty("2.50", "q") == D("2.50")
    assert pr.parse_qty(3, "q") == D(3)
    with pytest.raises(pr.InvalidLineError, match=r"q: float not allowed"):
        pr.parse_qty(1.0, "q")


def test_line_defaults_frozen_and_boundaries() -> None:
    ln = pr.Line(D(1), D(0))
    assert ln.discount_pct == D(0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ln.qty = D(2)  # type: ignore[misc]
    pr.Line(D("0.0001"), D(0), D(0))
    pr.Line(D(1), D(0), D(100))
    pr.Line(D(1), D("0.01"), D("99.99"))


@pytest.mark.parametrize(
    ("qty", "price", "disc", "msg"),
    [
        (D(0), D(1), D(0), "qty must be positive"),
        (D(-1), D(1), D(0), "qty must be positive"),
        (D(1), D("-0.01"), D(0), "unit_price must not be negative"),
        (D(1), D(1), D("-0.01"), "discount_pct must be within 0..100"),
        (D(1), D(1), D("100.01"), "discount_pct must be within 0..100"),
    ],
)
def test_line_rejects(qty: D, price: D, disc: D, msg: str) -> None:
    with pytest.raises(pr.InvalidLineError, match=msg):
        pr.Line(qty, price, disc)


@pytest.mark.parametrize(
    ("value", "msg"),
    [
        (1.5, "f: float not allowed"),
        ("abc", "f: not a number"),
        ("NaN", "f: not finite"),
        ("Infinity", "f: not finite"),
        (None, "f: not a number"),
    ],
)
def test_dec_rejects(value: object, msg: str) -> None:
    with pytest.raises(pr.InvalidLineError, match=msg):
        pr._dec(value, "f")


def test_dec_accepts_int_str_decimal() -> None:
    assert pr._dec(5, "f") == D(5)
    assert pr._dec("1e2", "f") == D(100)
    assert pr._dec(D("0.10"), "f") == D("0.10")
    assert isinstance(pr._dec("7", "f"), D)


def test_lines_from_json_missing_discount_defaults_to_zero() -> None:
    (ln,) = pr.lines_from_json('[{"qty": 2, "unit_price": "10"}]')
    assert ln == pr.Line(D(2), D(10), D(0))
    (ln,) = pr.lines_from_json('[{"qty": 2, "unit_price": 10, "discount": 15.5}]')
    assert ln.discount_pct == D("15.5")


def test_lines_from_json_empty_inputs() -> None:
    assert pr.lines_from_json("") == []
    assert pr.lines_from_json("[]") == []
    assert pr.lines_from_json(None) == []  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "msg"),
    [
        ("{not json", "invalid lines_json"),
        ('{"qty": 1}', "must be a list"),
        ("[1]", "each line must be an object"),
        ('[{"unit_price": 1}]', "qty: not a number"),
        ('[{"qty": 1}]', "unit_price: not a number"),
        ('[{"qty": 1, "unit_price": 1, "discount": "x"}]', "discount: not a number"),
        ('[{"qty": 0, "unit_price": 1}]', "qty must be positive"),
    ],
)
def test_lines_from_json_rejects(text: str, msg: str) -> None:
    with pytest.raises(pr.InvalidLineError, match=msg):
        pr.lines_from_json(text)


# ------------------------------------------------------------ total & approval


def test_total_rounds_each_line_half_up_before_summing() -> None:
    # mỗi dòng 0.005 -> 0.01; tổng 0.02 (làm tròn sau khi cộng sẽ ra 0.01)
    lines = [pr.Line(D("0.005"), D(1)), pr.Line(D("0.005"), D(1))]
    assert pr.total_from_lines(lines) == D("0.02")
    assert str(pr.total_from_lines([])) == "0.00"


def test_total_discount_direction_and_values() -> None:
    assert pr.total_from_lines([pr.Line(D(1), D(100), D(10))]) == D("90.00")
    assert pr.total_from_lines([pr.Line(D(3), D(10), D(0))]) == D("30.00")
    assert pr.total_from_lines([pr.Line(D(2), D(50), D(100))]) == D("0.00")
    assert pr.total_from_lines([pr.Line(D(1), D("0.5"), D(1))]) == D(
        "0.50"
    )  # 0.495 -> 0.50 HALF_UP
    assert pr.total_from_lines([pr.Line(D(2), D("1.25"), D("50"))]) == D("1.25")


def test_needs_approval_threshold_inclusive() -> None:
    assert pr.needs_approval(D(100), D(100)) is True
    assert pr.needs_approval(D("99.99"), D(100)) is False
    assert pr.needs_approval(D("100.01"), D(100)) is True
    assert pr.needs_approval(D(0), D(0)) is True


def test_constants() -> None:
    assert pr.CANCEL_REASON == "PURCHASE_REQUEST_CANCELLED"
