from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.treasury.domain import bank, payos
from vita_erp.modules.treasury.domain import cash_import as ci
from vita_erp.modules.treasury.domain import shift as sh
from vita_erp.modules.treasury.domain.errors import (
    InsufficientFundsError,
    SelfApprovalError,
    SignatureError,
    VoucherStateError,
)
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal
KEY = "checksum-key-test"


def make_body(
    order_code: int = 123, code: str = "00", amount: int = 50000, ref: str = "FT1"
) -> dict[str, Any]:
    data = {
        "orderCode": order_code, "amount": amount, "reference": ref, "paymentLinkId": "pl1",
        "description": "Thanh toán đơn", "flag": True, "none": None, "items": [{"b": 1, "a": "é"}],
    }  # fmt: skip
    return {"code": code, "data": data, "signature": payos.sign_webhook_data(data, KEY)}


def test_canonical_rules() -> None:
    s = payos.canonical_data(
        {"b": None, "a": True, "c": "undefined", "d": [{"z": 1, "y": "é"}], "e": "null"}
    )
    assert s == 'a=true&b=&c=&d=[{"y":"é","z":1}]&e='


def test_bad_signature_rejected() -> None:
    body = make_body()
    body["signature"] = "0" * 64
    with pytest.raises(SignatureError):
        payos.process_webhook(body, KEY, frozenset({123}), frozenset())
    body2 = make_body()
    with pytest.raises(SignatureError):
        payos.process_webhook(body2, "other-key", frozenset({123}), frozenset())
    no_sig = {"code": "00", "data": {"orderCode": 123}}
    with pytest.raises(SignatureError):
        payos.process_webhook(no_sig, KEY, frozenset({123}), frozenset())
    with pytest.raises(SignatureError):  # tampered data
        t = make_body()
        t["data"]["amount"] = 1
        payos.process_webhook(t, KEY, frozenset({123}), frozenset())


def test_webhook_record_ignore_duplicate() -> None:
    r = payos.process_webhook(make_body(), KEY, frozenset({123}), frozenset())
    assert r.action == payos.RECORD and r.amount == 50000 and r.txn == "payos-FT1-123"
    assert (
        payos.process_webhook(make_body(), KEY, frozenset({123}), frozenset({r.txn})).action
        == payos.DUPLICATE
    )
    assert (
        payos.process_webhook(make_body(code="01"), KEY, frozenset({123}), frozenset()).action
        == payos.IGNORED
    )
    assert (
        payos.process_webhook(make_body(order_code=999), KEY, frozenset({123}), frozenset()).action
        == payos.IGNORED
    )


@settings(max_examples=100, deadline=None)
@given(
    repeat=st.integers(min_value=1, max_value=8), amount=st.integers(min_value=1, max_value=10**9)
)
def test_repeated_webhook_records_once(repeat: int, amount: int) -> None:
    seen: set[str] = set()
    recorded: list[Decimal] = []
    for _ in range(repeat):
        r = payos.process_webhook(make_body(amount=amount), KEY, frozenset({123}), frozenset(seen))
        if r.action == payos.RECORD:
            seen.add(r.txn)
            recorded.append(r.amount)
    assert recorded == [D(amount)]


@settings(max_examples=100, deadline=None)
@given(sig=st.text(max_size=80))
def test_random_signature_never_accepted(sig: str) -> None:
    body = make_body()
    if sig.strip().lower() == body["signature"]:
        return
    body["signature"] = sig
    with pytest.raises(SignatureError):
        payos.process_webhook(body, KEY, frozenset({123}), frozenset())


def test_link_request_and_mock() -> None:
    req = payos.build_link_request(
        D("1500000.4"), D("500000"), "", "SAL-ORD-2026-00001", 1_700_000_000_123
    )
    assert req.amount == 1_000_000 and req.description == "SAL-ORD-2026-00001"[:25]
    with pytest.raises(InvalidArgumentError):
        payos.build_link_request(D(100), D(100), "X", "N", 1)
    taken = {req.order_code}
    again = payos.build_link_request(
        D(10), D(0), "HYZABC234", "N", 1_700_000_000_123, exists=lambda c: c in taken
    )
    assert again.order_code == req.order_code + 1
    mock = payos.MockPayOS()
    assert mock.create_payment_link(req)["paymentLinkId"].startswith("mock-")
    assert mock.confirm_webhook("https://x.invalid/hook") is True


def test_redact() -> None:
    out = payos.redact(
        {
            "x-api-key": "abc",
            "signature": "s",
            "data": {"accountNumber": "12345678901", "n": 1},
            "m": "TK 12345678901",
        }
    )
    assert out["x-api-key"] == "***" and out["signature"] == "***"
    assert out["data"]["accountNumber"].endswith("8901") and "12345678" not in out["m"]


def test_bank_signature_and_paycode() -> None:
    raw = json.dumps(
        {
            "transaction_id": "T1",
            "amount": 1000000,
            "bank_code": "VCB",
            "content": "hyz-ab c2d3e4 CK",
        }
    ).encode()
    sig = bank.sign_body(raw, "sec")
    bank.verify_body_signature(raw, sig, "sec")
    with pytest.raises(SignatureError):
        bank.verify_body_signature(raw, sig, "wrong")
    with pytest.raises(SignatureError):
        bank.verify_body_signature(raw + b" ", sig, "sec")
    with pytest.raises(SignatureError):
        bank.verify_body_signature(raw, None, "sec")
    txn = bank.parse_bank_body(raw)
    assert txn.txn_id == "vcb-T1" and bank.extract_pay_code(txn.content) == "HYZABC2D3"
    assert bank.extract_pay_code("ck HYZ-abc2d3") == "HYZABC2D3"
    assert not bank.accept_incoming(txn, frozenset({txn.txn_id}))
    assert bank.match_amount(D(100), D(100)) == (bank.MATCHED_FULL, D(100))
    assert bank.match_amount(D(50), D(100)) == (bank.MATCHED_SHORT, D(50))
    assert bank.match_amount(D(150), D(100)) == (bank.MATCHED_OVER, D(100))
    assert bank.match_amount(D(150), D(0)) == (bank.MATCHED_OVER, D(0))


ROW = {
    "Ngày": "01/12/2026",
    "Loại": "Thu",
    "Số tiền": "1.500.000",
    "Người nộp": "An",
    "Số CT/mã GD": "GD1",
}


def test_import_preview_flags_and_idempotent() -> None:
    rows = [
        ROW,
        dict(ROW),
        {**ROW, "Số tiền": "abc"},
        {**ROW, "Số CT/mã GD": "GD2", "Số tiền": "2,000"},
    ]
    p = ci.preview("RECEIPT", rows, today=date(2026, 12, 9))
    assert (p.ok, p.errors, p.duplicates) == (2, 1, 1)
    keys = frozenset(r.key for r in ci.rows_to_write(p))
    p2 = ci.preview("RECEIPT", rows, keys, today=date(2026, 12, 9))
    assert p2.ok == 0 and ci.rows_to_write(p2) == ()


@settings(max_examples=100, deadline=None)
@given(
    amounts=st.lists(st.integers(min_value=1, max_value=10**8), min_size=1, max_size=15),
    split=st.integers(min_value=0, max_value=15),
)
def test_import_idempotent_property(amounts: list[int], split: int) -> None:
    rows: list[dict[str, object]] = [
        {**ROW, "Số tiền": str(a), "Số CT/mã GD": f"G{i}"} for i, a in enumerate(amounts)
    ]
    today = date(2026, 12, 9)
    store: set[str] = set()
    for _ in range(3):  # nhập lại nhiều lần, một phần rồi toàn bộ
        part = rows[: split or None]
        for r in ci.rows_to_write(ci.preview("RECEIPT", part, frozenset(store), today)):
            assert r.key not in store
            store.add(r.key)
    for r in ci.rows_to_write(ci.preview("RECEIPT", rows, frozenset(store), today)):
        store.add(r.key)
    assert len(store) == len(amounts)
    assert ci.rows_to_write(ci.preview("RECEIPT", rows, frozenset(store), today)) == ()


def test_import_limits_and_future_date() -> None:
    with pytest.raises(InvalidArgumentError):
        ci.check_file("a.pdf", 10, 1)
    with pytest.raises(InvalidArgumentError):
        ci.check_file("a.csv", 3 * 1024 * 1024, 1)
    with pytest.raises(InvalidArgumentError):
        ci.check_file("a.csv", 10, 1001)
    p = ci.preview("RECEIPT", [{**ROW, "Ngày": "01/01/2027"}], today=date(2026, 12, 9))
    assert p.rows[0].errors == ("date_in_future",)
    pay = ci.preview("PAYMENT", [{"Ngày": "2026-12-01", "Số tiền": "100"}])
    assert pay.rows[0].errors == ("debit_account",)


def test_shift_close_and_variance_approval() -> None:
    s = sh.open_shift("s1", "WH1", "keeper", D(1000))
    s = sh.record(s, sh.Movement("m1", "COLLECT", D(5000)))
    s = sh.record(s, sh.Movement("m2", "HANDOVER", D(2000)))
    assert sh.record(s, sh.Movement("m2", "HANDOVER", D(2000))) is s
    assert sh.expected_cash(s) == 4000
    ok = sh.close(s, D(4000))
    assert ok.status == sh.CLOSED and ok.variance == 0
    short = sh.close(s, D(2500))
    assert short.status == sh.PENDING_VARIANCE and short.variance == D(-1500)
    with pytest.raises(SelfApprovalError):
        sh.approve_variance(short, "keeper", "x")
    with pytest.raises(InvalidArgumentError):
        sh.approve_variance(short, "boss", " ")
    assert sh.approve_variance(short, "boss", "mất tờ 1000").status == sh.CLOSED
    with pytest.raises(VoucherStateError):
        sh.record(ok, sh.Movement("m9", "COLLECT", D(1)))
    with pytest.raises(InsufficientFundsError):  # quỹ không được âm
        sh.record(s, sh.Movement("m3", "SHIP_FROM_TILL", D(10**6)))


def test_handover() -> None:
    h = sh.make_handover(
        "BGT1", "owner", [sh.HandoverItem("j1", D(100)), sh.HandoverItem("j2", D(50))]
    )
    assert h.total == 150
    with pytest.raises(InvalidArgumentError):
        sh.confirm_handover(h, False)
    assert sh.confirm_handover(h, True).confirmed
    with pytest.raises(InvalidArgumentError):
        sh.make_handover("x", "o", [sh.HandoverItem("j1", D(1)), sh.HandoverItem("j1", D(1))])
