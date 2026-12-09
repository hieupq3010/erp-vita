from __future__ import annotations

from decimal import Decimal as D

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.accounting.domain.invoicing import (
    Line,
    allocate_payment,
    document_totals,
    line_totals,
)
from vita_erp.vita_core.contracts import ApprovalOutcome, Ports


def test_tax_exclusive_and_inclusive():
    ex = line_totals(Line(D(2), D(100), tax_percent=D(10)), False)
    assert (ex.net, ex.tax, ex.total) == (D("200.00"), D("20.00"), D("220.00"))
    inc = line_totals(Line(D(1), D(110), tax_percent=D(10)), True)
    assert (inc.net, inc.tax, inc.total) == (D("100.00"), D("10.00"), D("110.00"))
    disc = line_totals(Line(D(1), D(100), discount_percent=D(10)), False)
    assert disc.total == D("90.00")


def test_payment_fifo():
    out, left = allocate_payment([("A", D(100)), ("B", D(50)), ("C", D(0))], D(120))
    assert out == [("A", D(100)), ("B", D(20))] and left == 0
    out, left = allocate_payment([("A", D(10))], D(25))
    assert out == [("A", D(10))] and left == D(15)
    assert allocate_payment([("A", D(10))], D(0)) == ([], D(0))
    with pytest.raises(ValueError):
        allocate_payment([("A", D(1))], D(-1))


@settings(max_examples=200, deadline=None)
@given(
    lines=st.lists(
        st.tuples(
            st.decimals(D("0"), D("1000"), places=2),
            st.decimals(D("0"), D("100000"), places=2),
            st.decimals(D("0"), D("50"), places=1),
            st.sampled_from([D(0), D(5), D(8), D(10)]),
        ),
        min_size=1,
        max_size=8,
    ),
    inclusive=st.booleans(),
)
def test_document_totals_consistent(lines: list[tuple[D, D, D, D]], inclusive: bool) -> None:
    t = document_totals([Line(*x) for x in lines], inclusive)
    assert t.net + t.tax == t.total and t.net >= 0 and t.tax >= 0


@settings(max_examples=200, deadline=None)
@given(
    due=st.lists(st.decimals(D("0"), D("1000"), places=2), max_size=6),
    pay=st.decimals(D("0"), D("5000"), places=2),
)
def test_payment_never_exceeds_due(due: list[D], pay: D) -> None:
    out, left = allocate_payment([(f"I{i}", d) for i, d in enumerate(due)], pay)
    assert sum((a for _, a in out), D(0)) + left == pay
    assert all(a <= dict((f"I{i}", d) for i, d in enumerate(due))[i] for i, a in out)


def test_ports_fallback_when_approvals_off():
    class Real:
        def request(self, doctype: str, name: str, amount: D, requester: str) -> ApprovalOutcome:
            return ApprovalOutcome(False, True, "needs approval")

    off = Ports({})
    off.register_approval(Real)
    assert off.approval.request("PO", "1", D(1), "u").approved
    on = Ports({"mod_approvals": True})
    assert on.approval.request("PO", "1", D(1), "u").approved  # chưa đăng ký -> fallback
    on.register_approval(Real)
    assert on.approval.request("PO", "1", D(1), "u").pending
