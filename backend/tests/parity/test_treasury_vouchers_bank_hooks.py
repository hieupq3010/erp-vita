"""Phiếu chi, đối chiếu phiếu thu (phần dư, sửa/bỏ), webhook SePay/Casso (gap B-171..B-175, B-180)."""

from __future__ import annotations

import json
import time
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.treasury.domain import allocation as al
from vita_erp.modules.treasury.domain import bank_providers as bp
from vita_erp.modules.treasury.domain import receipt_alloc as ra
from vita_erp.modules.treasury.domain import voucher as vc
from vita_erp.modules.treasury.domain.errors import (
    AllocationError,
    SelfApprovalError,
    SignatureError,
    VoucherStateError,
)
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
APPROVER = frozenset({"Approver"})


# --- Phiếu chi ---------------------------------------------------------------------------------


def test_voucher_below_threshold_pays_immediately() -> None:
    v = vc.submit(vc.PaymentVoucher("PC-1", D(4_999_999), "a"))
    assert v.status == vc.PAID


def test_voucher_at_threshold_waits_then_other_user_approves() -> None:
    v = vc.submit(vc.PaymentVoucher("PC-2", D(5_000_000), "a"))
    assert v.status == vc.PENDING
    with pytest.raises(SelfApprovalError):
        vc.approve(v, "a", APPROVER)
    with pytest.raises(VoucherStateError):
        vc.approve(v, "b", frozenset({"Employee"}))
    assert vc.approve(v, "b", APPROVER).status == vc.PAID
    assert vc.reject(v, "b", APPROVER).status == vc.REJECTED


def test_voucher_state_machine_guards() -> None:
    paid = vc.PaymentVoucher("PC-3", D(10), "a", vc.PAID)
    with pytest.raises(VoucherStateError):
        vc.cancel(paid)
    with pytest.raises(VoucherStateError):
        vc.submit(paid)
    with pytest.raises(InvalidArgumentError):
        vc.submit(vc.PaymentVoucher("PC-4", D(0), "a"))
    with pytest.raises(VoucherStateError):
        vc.submit(vc.PaymentVoucher("PC-5", D(5), "a", ship_reimbursed=True))
    assert vc.cancel(vc.PaymentVoucher("PC-6", D(5), "a")).status == vc.CANCELLED


@settings(max_examples=100, deadline=None)
@given(amount=st.integers(1, 10**10), threshold=st.integers(1, 10**10))
def test_voucher_threshold_property(amount: int, threshold: int) -> None:
    v = vc.submit(vc.PaymentVoucher("P", D(amount), "a"), D(threshold))
    assert v.status == (vc.PAID if amount < threshold else vc.PENDING)


# --- Đối chiếu phiếu thu -----------------------------------------------------------------------


def test_hold_remainder_clears_remaining_and_release_restores() -> None:
    amount, active = D(1000), [D(600)]
    out = ra.hold_remainder(amount, active, None, "DEPOSIT")
    assert out.remaining == D(0) and out.allocated == D(600)
    with pytest.raises(AllocationError):
        ra.hold_remainder(amount, active, "DEPOSIT", "SUSPENSE")
    assert ra.release_remainder(amount, active, "DEPOSIT").remaining == D(400)
    with pytest.raises(AllocationError):
        ra.release_remainder(amount, active, None)
    with pytest.raises(InvalidArgumentError):
        ra.hold_remainder(amount, active, None, "BOGUS")
    with pytest.raises(AllocationError):  # hết dư (trong dung sai 1đ)
        ra.hold_remainder(amount, [D(1000)], None, "DEPOSIT")


def test_reallocate_and_ref_capacity() -> None:
    amount = D(1000)
    st_ = ra.reallocate(amount, [D(300), D(200)], D(200), D(700))
    assert st_.allocated == D(1000) and st_.status == al.RECONCILED
    with pytest.raises(AllocationError):
        ra.reallocate(amount, [D(300), D(200)], D(200), D(702))  # vượt dung sai 1đ
    with pytest.raises(AllocationError):
        ra.reallocate(amount, [D(300)], D(999), D(1))
    ra.check_ref_capacity(D(500), D(400), D(101))  # dung sai
    with pytest.raises(AllocationError):
        ra.check_ref_capacity(D(500), D(400), D(102))
    with pytest.raises(AllocationError):
        ra.check_ref_capacity(D(500), D(0), D(0))


@settings(max_examples=100, deadline=None)
@given(
    amount=st.integers(1, 10**9),
    parts=st.lists(st.integers(1, 10**8), max_size=6),
)
def test_allocation_property_never_negative_and_remaining_consistent(
    amount: int, parts: list[int]
) -> None:
    total = sum(parts)
    if not parts:
        return
    if total > amount + 1:
        with pytest.raises(AllocationError):
            al.allocate(D(amount), [], [D(p) for p in parts])
        return
    state = al.allocate(D(amount), [], [D(p) for p in parts])
    assert state.remaining >= 0 and state.allocated == D(total)
    assert state.remaining == max(D(amount) - D(total), D(0))


# --- Webhook SePay -----------------------------------------------------------------------------

SEPAY_BODY = json.dumps(
    {
        "id": 92704, "gateway": "Vietcombank", "transactionDate": "2026-12-10 10:00:00",
        "accountNumber": "0123499999", "content": "Thanh toan HYZABC234 SAL-ORD-2026-00001",
        "transferType": "in", "transferAmount": 2000000, "referenceCode": "FT1",
    }
).encode()  # fmt: skip


def test_sepay_auth_header() -> None:
    bp.verify_sepay("Apikey s3cret", "s3cret")
    bp.verify_sepay("apikey   s3cret", "s3cret")
    for header, key in (
        (None, "s3cret"), ("Apikey wrong", "s3cret"), ("Bearer s3cret", "s3cret"),
        ("Apikey s3cret", ""), ("Apikey ", "s3cret"),
    ):  # fmt: skip
        with pytest.raises(SignatureError):
            bp.verify_sepay(header, key)


def test_sepay_parse_in_out_and_amount() -> None:
    (t,) = bp.parse_sepay(SEPAY_BODY)
    assert (t.txn_id, t.amount, t.account_no, t.bank_code) == (
        "sepay-92704", D(2000000), "0123499999", "vietcombank",
    )  # fmt: skip
    out = json.loads(SEPAY_BODY)
    out["transferType"] = "out"
    assert bp.parse_sepay(json.dumps(out).encode()) == ()
    out.update(transferType="in", transferAmount=0)
    assert bp.parse_sepay(json.dumps(out).encode()) == ()
    out.pop("id")
    with pytest.raises(InvalidArgumentError):
        bp.parse_sepay(json.dumps(out).encode())
    with pytest.raises(InvalidArgumentError):
        bp.parse_sepay(b"not json")


def test_sepay_amount_decimal_not_float() -> None:
    body = json.loads(SEPAY_BODY)
    body["transferAmount"] = 1234567.89
    (t,) = bp.parse_sepay(json.dumps(body).encode())
    assert t.amount == D("1234567.89")


# --- Webhook Casso -----------------------------------------------------------------------------

CASSO_DATA = {"id": 555, "description": "HYZXYZ234 chuyen khoan", "amount": 150000, "accountNumber": "999", "bankAbbreviation": "ACB", "transactionDateTime": "2026-12-10 09:00:00"}  # fmt: skip


def _casso(secret: str, ts: int, data: object = None) -> tuple[bytes, str]:
    data = CASSO_DATA if data is None else data
    body = json.dumps({"error": 0, "data": data}).encode()
    sig = bp.casso_sign(str(ts), data, secret)
    return body, f"t={ts},v1={sig}"


def test_casso_signature_ok_and_tamper() -> None:
    now = int(time.time())
    body, sig = _casso("k", now)
    bp.verify_casso(body, sig, None, "k", now)
    tampered = body.replace(b"150000", b"950000")
    with pytest.raises(SignatureError):
        bp.verify_casso(tampered, sig, None, "k", now)
    with pytest.raises(SignatureError):
        bp.verify_casso(body, sig, None, "other", now)
    with pytest.raises(SignatureError):
        bp.verify_casso(body, sig, None, "", now)


def test_casso_replay_window_and_key_order_independence() -> None:
    now = int(time.time())
    body, sig = _casso("k", now - 301)
    with pytest.raises(SignatureError):
        bp.verify_casso(body, sig, None, "k", now)
    shuffled = dict(reversed(list(CASSO_DATA.items())))
    assert bp.casso_sign("1", CASSO_DATA, "k") == bp.casso_sign("1", shuffled, "k")
    with pytest.raises(SignatureError):
        bp.verify_casso(b"{}", "garbage", None, "k", now)


def test_casso_legacy_secure_token() -> None:
    bp.verify_casso(b"{}", None, "k", "k", 0)
    with pytest.raises(SignatureError):
        bp.verify_casso(b"{}", None, "bad", "k", 0)
    with pytest.raises(SignatureError):
        bp.verify_casso(b"{}", None, None, "k", 0)


def test_casso_parse_single_list_and_negative() -> None:
    (t,) = bp.parse_casso(json.dumps({"error": 0, "data": CASSO_DATA}).encode())
    assert (t.txn_id, t.amount, t.bank_code) == ("casso-555", D(150000), "acb")
    many = [CASSO_DATA, {**CASSO_DATA, "id": 556, "amount": -5}, {**CASSO_DATA, "id": 557}]
    got = bp.parse_casso(json.dumps({"data": many}).encode())
    assert [x.txn_id for x in got] == ["casso-555", "casso-557"]
    with pytest.raises(InvalidArgumentError):
        bp.parse_casso(json.dumps({"data": {"amount": 1}}).encode())
    with pytest.raises(InvalidArgumentError):
        bp.parse_casso(json.dumps({"data": "x"}).encode())
