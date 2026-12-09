from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.treasury.domain import allocation as al
from vita_erp.modules.treasury.domain import cashbook as cb
from vita_erp.modules.treasury.domain import voucher as vc
from vita_erp.modules.treasury.domain.errors import (
    AllocationError,
    InsufficientFundsError,
    SelfApprovalError,
    VoucherStateError,
)
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
amounts = st.integers(min_value=1, max_value=10_000_000).map(D)

ops = st.lists(
    st.tuples(
        st.sampled_from(["receipt", "payment", "transfer", "void"]),
        amounts,
        st.integers(min_value=0, max_value=30),
    ),
    max_size=60,
)


@settings(max_examples=200, deadline=None)
@given(ops=ops, opening=st.integers(min_value=0, max_value=5_000_000).map(D))
def test_balance_conserved_under_random_ops(
    ops: list[tuple[str, Decimal, int]], opening: Decimal
) -> None:
    a = cb.open_book("A", opening)
    b = cb.open_book("B", D(0))
    grand_before = a.ending_balance + b.ending_balance
    external = D(0)  # tiền vào/ra ngoài hệ thống hai sổ
    for i, (kind, amt, idx) in enumerate(ops):
        try:
            if kind == "receipt":
                new = cb.post(a, cb.Entry(f"r{i}", "IN", amt, cb.CASH_RECEIPT))
                external += new.total_in - a.total_in
                a = new
            elif kind == "payment":
                new = cb.post(a, cb.Entry(f"p{i}", "OUT", amt, cb.PAYMENT))
                external -= new.total_out - a.total_out
                a = new
            elif kind == "transfer":
                a, b = cb.transfer(a, b, amt, f"t{i}")
            elif a.entries:
                target = a.entries[idx % len(a.entries)]
                before = a.ending_balance
                a = cb.void(a, target.id)
                if target.direction == "IN":
                    external -= before - a.ending_balance
                else:
                    external += a.ending_balance - before
        except (InsufficientFundsError, VoucherStateError):
            pass
        cb.assert_book(a)
        cb.assert_book(b)
        assert a.ending_balance == a.opening_balance + a.total_in - a.total_out
        assert b.ending_balance >= 0
    # bảo toàn: tổng hai sổ == ban đầu + dòng vào ngoài - dòng ra ngoài (transfer nội bộ triệt tiêu)
    assert a.ending_balance + b.ending_balance == grand_before + external


def test_transfer_failure_changes_nothing() -> None:
    a = cb.open_book("A", D(100))
    b = cb.open_book("B", D(0))
    with pytest.raises(InsufficientFundsError):
        cb.transfer(a, b, D(101), "t1")
    assert a.ending_balance == 100 and b.ending_balance == 0


def test_post_idempotent_and_negative_rejected() -> None:
    a = cb.open_book("A", D(10))
    e = cb.Entry("x", "IN", D(5), cb.CASH_RECEIPT)
    once = cb.post(a, e)
    assert cb.post(once, e) is once
    with pytest.raises(InsufficientFundsError):
        cb.post(a, cb.Entry("y", "OUT", D(11), cb.PAYMENT))
    with pytest.raises(InvalidArgumentError):
        cb.post(a, cb.Entry("z", "IN", D(0), cb.CASH_RECEIPT))


def test_bank_credit_cannot_be_voided_and_void_reverses() -> None:
    a = cb.post(cb.open_book("A", D(0)), cb.Entry("b", "IN", D(50), cb.BANK_CREDIT))
    with pytest.raises(VoucherStateError):
        cb.void(a, "b")
    a = cb.post(a, cb.Entry("c", "IN", D(20), cb.CASH_RECEIPT))
    assert cb.void(a, "c").ending_balance == 50
    # hủy phiếu thu khiến âm khi đã chi
    a = cb.post(a, cb.Entry("p", "OUT", D(60), cb.PAYMENT))
    with pytest.raises(InsufficientFundsError):
        cb.void(a, "c")


@given(
    amount=st.integers(min_value=1, max_value=10**9).map(D),
    parts=st.lists(st.integers(min_value=0, max_value=10**9).map(D), max_size=6),
)
def test_allocation_bounds(amount: Decimal, parts: list[Decimal]) -> None:
    allocated = D(0)
    existing: list[Decimal] = []
    for p in parts:
        if p == 0:
            continue
        try:
            st_ = al.allocate(amount, existing, [p])
        except AllocationError:
            assert allocated + p > amount + al.TOLERANCE
            continue
        existing.append(p)
        allocated += p
        assert st_.allocated <= amount + al.TOLERANCE
        assert st_.remaining >= 0
        assert st_.allocated + st_.remaining <= amount + al.TOLERANCE or st_.allocated > amount


def test_allocation_status() -> None:
    assert al.allocation_state(D(100), []).status == al.UNRECONCILED
    assert al.allocation_state(D(100), [D(40)]).status == al.PARTIAL
    assert al.allocation_state(D(100), [D(99)]).status == al.RECONCILED  # dung sai 1đ
    s = al.allocation_state(D(100), [D(40)], "DEPOSIT")
    assert s.remaining == 0


def test_payment_voucher_threshold_and_self_approval() -> None:
    small = vc.submit(vc.PaymentVoucher("v1", D(1_000_000), "u1"))
    assert small.status == vc.PAID
    big = vc.submit(vc.PaymentVoucher("v2", D(5_000_000), "u1"))
    assert big.status == vc.PENDING
    with pytest.raises(SelfApprovalError):
        vc.approve(big, "u1", frozenset({"Approver"}))
    with pytest.raises(VoucherStateError):
        vc.approve(big, "u2", frozenset({"Employee"}))
    assert vc.approve(big, "u2", frozenset({"Approver"})).status == vc.PAID
    with pytest.raises(VoucherStateError):
        vc.submit(vc.PaymentVoucher("v3", D(10), "u1", ship_reimbursed=True))
