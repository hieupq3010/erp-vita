"""Test domain purchase (request) và contracts (lifecycle)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.contracts.domain import lifecycle as ct
from vita_erp.modules.purchase.domain import request as pr
from vita_erp.vita_core.errors import VitaError

# ---------- purchase ----------


def test_total_from_lines_discount_and_rounding() -> None:
    lines = [pr.Line(D("3"), D("10.005"), D("10")), pr.Line(D("1"), D("5"))]
    # 3*10.005*0.9 = 27.0135 -> 27.01 ; + 5.00
    assert pr.total_from_lines(lines) == D("32.01")


def test_total_empty_is_zero() -> None:
    assert pr.total_from_lines([]) == D("0.00")


@given(
    st.lists(
        st.tuples(
            st.decimals(min_value="0.01", max_value="1000", places=2),
            st.decimals(min_value="0", max_value="100000", places=2),
            st.decimals(min_value="0", max_value="100", places=2),
        ),
        max_size=8,
    )
)
def test_total_non_negative_and_bounded(rows: list[tuple[D, D, D]]) -> None:
    lines = [pr.Line(q, p, d) for q, p, d in rows]
    total = pr.total_from_lines(lines)
    gross = sum((q * p for q, p, _ in rows), D(0))
    assert D(0) <= total <= gross + D("0.01") * len(rows)


@pytest.mark.parametrize(
    ("qty", "price", "disc"),
    [("0", "1", "0"), ("-1", "1", "0"), ("1", "-1", "0"), ("1", "1", "-1"), ("1", "1", "101")],
)
def test_line_validation(qty: str, price: str, disc: str) -> None:
    with pytest.raises(pr.InvalidLineError):
        pr.Line(D(qty), D(price), D(disc))


def test_lines_from_json_decimal_exact() -> None:
    lines = pr.lines_from_json('[{"qty": 2, "unit_price": 0.1, "discount": 5.5}]')
    assert lines == [pr.Line(D("2"), D("0.1"), D("5.5"))]
    assert pr.lines_from_json("") == []


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"a": 1}',
        "[1]",
        '[{"qty": "abc", "unit_price": 1}]',
        '[{"qty": 1}]',
        '[{"qty": "NaN", "unit_price": 1}]',
    ],
)
def test_lines_from_json_rejects(text: str) -> None:
    with pytest.raises(pr.InvalidLineError):
        pr.lines_from_json(text)


def test_dec_rejects_float() -> None:
    with pytest.raises(pr.InvalidLineError):
        pr._dec(1.5, "qty")  # pyright: ignore[reportPrivateUsage]


def test_purchase_transitions_legal() -> None:
    assert pr.next_status(pr.DRAFT, pr.SUBMIT) == pr.PENDING_APPROVAL
    assert pr.next_status(pr.PENDING_APPROVAL, pr.APPROVE) == pr.APPROVED
    assert pr.next_status(pr.PENDING_APPROVAL, pr.REJECT) == pr.REJECTED
    assert pr.next_status(pr.REJECTED, pr.REOPEN) == pr.DRAFT


@pytest.mark.parametrize("state", [pr.DRAFT, pr.PENDING_APPROVAL, pr.APPROVED, pr.REJECTED])
@pytest.mark.parametrize("event", [pr.SUBMIT, pr.APPROVE, pr.REJECT, pr.REOPEN, "bogus"])
def test_purchase_illegal_transitions(state: str, event: str) -> None:
    if (state, event) in pr.TRANSITIONS:
        return
    with pytest.raises(pr.BadTransitionError) as ei:
        pr.next_status(state, event)
    assert ei.value.code == "ERR_BAD_TRANSITION"
    assert ei.value.http_status == 409
    assert isinstance(ei.value, VitaError)


def test_needs_approval() -> None:
    assert pr.needs_approval(D("100"), D("100"))
    assert pr.needs_approval(D("100.01"), D("100"))
    assert not pr.needs_approval(D("99.99"), D("100"))


# ---------- contracts ----------

D1 = date(2026, 1, 1)


def test_contract_transitions_legal() -> None:
    assert ct.next_status(ct.DRAFT, ct.ACTIVATE) == ct.ACTIVE
    assert ct.next_status(ct.ACTIVE, ct.EXPIRE) == ct.EXPIRED
    assert ct.next_status(ct.ACTIVE, ct.TERMINATE) == ct.TERMINATED


@pytest.mark.parametrize("state", [ct.DRAFT, ct.ACTIVE, ct.EXPIRED, ct.TERMINATED])
@pytest.mark.parametrize("event", [ct.ACTIVATE, ct.EXPIRE, ct.TERMINATE, "bogus"])
def test_contract_illegal_transitions(state: str, event: str) -> None:
    if (state, event) in ct.TRANSITIONS:
        return
    with pytest.raises(ct.BadTransitionError) as ei:
        ct.next_status(state, event)
    assert ei.value.code == "ERR_BAD_TRANSITION"
    assert ei.value.http_status == 409


def test_is_expired_boundaries() -> None:
    end = date(2026, 6, 30)
    assert not ct.is_expired(None, D1)
    assert not ct.is_expired(end, end)
    assert ct.is_expired(end, date(2026, 7, 1))
    assert not ct.is_expired(end, date(2026, 6, 29))


def test_days_to_expiry() -> None:
    assert ct.days_to_expiry(None, D1) is None
    assert ct.days_to_expiry(date(2026, 1, 11), D1) == 10
    assert ct.days_to_expiry(D1, D1) == 0
    assert ct.days_to_expiry(date(2025, 12, 31), D1) == -1


def test_validate_period() -> None:
    ct.validate_period(D1, None)
    ct.validate_period(D1, D1)
    with pytest.raises(ct.InvalidContractError):
        ct.validate_period(None, D1)
    with pytest.raises(ct.InvalidContractError):
        ct.validate_period(D1, date(2025, 12, 31))


@given(st.dates(), st.dates())
def test_expired_iff_negative_days(end: date, today: date) -> None:
    left = ct.days_to_expiry(end, today)
    assert left is not None
    assert ct.is_expired(end, today) == (left < 0)


def test_validate_value() -> None:
    ct.validate_value(D("0"))
    ct.validate_value(D("1000.50"))
    with pytest.raises(ct.InvalidContractError):
        ct.validate_value(D("-1"))
    with pytest.raises(ct.InvalidContractError):
        ct.validate_value(D("Infinity"))
