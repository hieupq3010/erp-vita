"""Hồi quy audit H-01/H-02/M-03/M-05 của mod_treasury trên Frappe giả (không bench, không mạng)."""

from __future__ import annotations

import types
from decimal import Decimal
from typing import Any

import pytest
from vita_erp.modules.treasury.domain import cashbook as cb
from vita_erp.modules.treasury.domain import payos
from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import (
    InvalidArgumentError,
    InvariantViolation,
    PermissionDeniedError,
)

CHECKSUM = "unit-test-checksum"


# --- H-01: khoá idempotency do client chọn --------------------------------------------------


@pytest.mark.parametrize(
    "key", ["PV-PV-0042", "pv-1", "sepay-9", "CASSO-1", "payos-x-1", "bank-7", "usr-abc", "", "  "]
)
def test_user_key_rejects_reserved_prefix_and_empty(key: str) -> None:
    with pytest.raises(InvalidArgumentError):
        cb.user_entry_key(key, "a@x")


def test_user_key_is_namespaced_per_user_and_stable() -> None:
    a = cb.user_entry_key("k1", "a@x")
    assert a == cb.user_entry_key("k1", "a@x")
    assert a != cb.user_entry_key("k1", "b@x")
    assert a.startswith("usr-") and not a.lower().startswith(("pv-", "sepay-", "casso-", "payos-"))
    with pytest.raises(InvalidArgumentError):
        cb.user_entry_key("x" * 141, "a@x")


def _svc() -> Any:
    from vita_erp.modules.treasury.services import treasury_service

    return treasury_service


def _pay_svc() -> Any:
    from vita_erp.modules.treasury.services import payments_service

    return payments_service


@pytest.fixture
def env(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    fake_frappe.utils.now = lambda: "2026-12-15 09:00:00"
    fake_frappe.logger = lambda: types.SimpleNamespace(info=lambda *_a, **_k: None)
    fake_frappe.put("Vita Cashbook", "B1", opening_balance="1000", allow_negative=0, owner="o@x")
    fake_frappe.put("Vita Cashbook", "B2", opening_balance="1000", allow_negative=0, owner="o@x")
    svc = _svc()
    calls: list[tuple[str, str, Any]] = []

    def fake_check(module: str, action: str, record: Any = None) -> None:
        calls.append((module, action, record))

    monkeypatch.setattr(svc, "check", fake_check)
    monkeypatch.setattr(
        svc,
        "record_of",
        lambda doctype, name, **_k: (
            rbac.Record(owner="o@x", department="D1", branch="BR1")
            if fake_frappe.db.exists(doctype, name)
            else (_ for _ in ()).throw(LookupError(name))
        ),
    )
    fake_frappe.calls = calls
    return fake_frappe


def test_record_entry_namespaces_key_and_cannot_squat_system_key(env: Any) -> None:
    svc = _svc()
    with pytest.raises(InvalidArgumentError):
        svc.record_entry("B1", "IN", "1", cb.CASH_RECEIPT, "x", "PV-PV-0042")
    r = svc.record_entry("B1", "IN", "5", cb.CASH_RECEIPT, "x", "my-key")
    assert r["duplicate"] is False
    names = list(env.store["Vita Cash Entry"])
    assert len(names) == 1 and names[0].startswith("usr-") and names[0] != "my-key"
    # cùng user, cùng khoá: idempotent
    assert svc.record_entry("B1", "IN", "5", cb.CASH_RECEIPT, "x", "my-key")["duplicate"] is True
    assert len(env.store["Vita Cash Entry"]) == 1


def test_record_entry_rejects_non_manual_kind(env: Any) -> None:
    with pytest.raises(InvalidArgumentError):
        _svc().record_entry("B1", "IN", "5", cb.BANK_CREDIT, "x", "k")


def test_post_entry_refuses_key_owned_by_entry_in_other_book(env: Any) -> None:
    svc = _svc()
    env.put("Vita Cash Entry", "PV-V1", book="B2", direction="OUT", amount="1", kind="PAYMENT")
    with pytest.raises(InvariantViolation):
        svc._post_entry("B1", "OUT", "1", cb.PAYMENT, "V1", "PV-V1")


def _voucher(env: Any, name: str = "V1", book: str = "B1") -> Any:
    env.put(
        "Vita Payment Voucher", name, book=book, amount="50", creator="c@x", status="APPROVED",
        approver="a@x", ship_reimbursed=0,
    )  # fmt: skip
    return env.get_doc("Vita Payment Voucher", name)


def test_pay_rejects_voucher_key_squatted_by_foreign_entry(env: Any) -> None:
    ps = _pay_svc()
    # kẻ tấn công đã đặt trước dòng IN trong cùng sổ với tên PV-V1
    env.put(
        "Vita Cash Entry",
        "PV-V1",
        book="B1",
        direction="IN",
        amount="1",
        kind="CASH_RECEIPT",
        ref="x",
    )
    d = _voucher(env)
    with pytest.raises(InvariantViolation):
        ps._pay(d)
    assert env.row("Vita Payment Voucher", "V1")["status"] == "APPROVED"


def test_pay_retry_accepts_vouchers_own_entry(env: Any) -> None:
    ps = _pay_svc()
    env.put(
        "Vita Cash Entry",
        "PV-V1",
        book="B1",
        direction="OUT",
        amount="50",
        kind="PAYMENT",
        ref="V1",
    )
    d = _voucher(env)
    ps._pay(d)
    assert env.row("Vita Payment Voucher", "V1")["status"] == "PAID"


def test_pay_normal_flow_posts_out_entry(env: Any) -> None:
    ps = _pay_svc()
    d = _voucher(env)
    ps._pay(d)
    e = env.row("Vita Cash Entry", "PV-V1")
    assert e["direction"] == "OUT" and e["ref"] == "V1" and e["book"] == "B1"


# --- H-02: Record theo sổ/ca ----------------------------------------------------------------


def _records(env: Any, action: str) -> list[Any]:
    return [r for (_m, a, r) in env.calls if a == action and r is not None]


def test_record_void_import_statement_pass_book_record(env: Any) -> None:
    svc = _svc()
    svc.record_entry("B1", "IN", "9", cb.CASH_RECEIPT, "x", "k")
    assert _records(env, "create")[-1] == rbac.Record("o@x", "D1", "BR1")
    eid = next(iter(env.store["Vita Cash Entry"]))
    svc.void_entry("B1", eid, "why")
    assert _records(env, "cancel")[-1].branch == "BR1"
    n = len(_records(env, "create"))
    svc.import_commit("B1", "RECEIPT", [])
    assert len(_records(env, "create")) == n + 1
    with pytest.raises(InvalidArgumentError):  # mapping rỗng: quyền theo sổ đã được kiểm trước đó
        svc.statement_commit("B1", [], {}, "SPLIT", "IN")
    assert len(_records(env, "create")) == n + 2


def test_denied_scope_blocks_write_before_any_db_change(env: Any, monkeypatch: Any) -> None:
    svc = _svc()

    def deny(_m: str, _a: str, record: Any = None) -> None:
        if record is not None:
            raise PermissionDeniedError("OUT_OF_SCOPE")

    monkeypatch.setattr(svc, "check", deny)
    for fn in (
        lambda: svc.record_entry("B1", "IN", "9", cb.CASH_RECEIPT, "x", "k"),
        lambda: svc.void_entry("B1", "e", "why"),
        lambda: svc.import_commit("B1", "RECEIPT", []),
        lambda: svc.statement_commit("B1", [], {}, "SPLIT", "IN"),
        lambda: svc.book_summary("B1"),
        lambda: svc.book_entries("B1"),
    ):
        with pytest.raises(PermissionDeniedError):
            fn()
    assert not env.store.get("Vita Cash Entry")


def _shift(env: Any) -> None:
    env.put(
        "Vita Warehouse Cash Shift", "S1", warehouse="W", keeper="k@x", opening_cash="100",
        keeper_ship_advance="0", status="OPEN", counted_cash=None, variance=None, owner="k@x",
    )  # fmt: skip


def test_shift_close_and_approve_lock_row_and_check_shift_record(env: Any) -> None:
    svc = _svc()
    _shift(env)
    svc.shift_close("S1", "100")
    assert ("Vita Warehouse Cash Shift", "S1", True) in env.reads
    assert _records(env, "write")[-1] == rbac.Record("o@x", "D1", "BR1")
    env.row("Vita Warehouse Cash Shift", "S1")["status"] = "CLOSED_VARIANCE"
    env.row("Vita Warehouse Cash Shift", "S1")["variance"] = "-5"
    env.row("Vita Warehouse Cash Shift", "S1")["counted_cash"] = "95"
    with pytest.raises(Exception):  # domain có thể từ chối; cần khoá + Record
        svc.shift_approve_variance("S1", "ok")
    assert _records(env, "approve")


# --- M-03: Data Scope cho danh sách ---------------------------------------------------------


def test_book_list_and_statement_batches_apply_data_scope(env: Any, monkeypatch: Any) -> None:
    svc = _svc()
    seen: list[list[str]] = []

    def scope(_m: str, _a: str, rows: Any, **_k: Any) -> list[dict[str, Any]]:
        rows = list(rows)
        seen.append([str(r.get("code") or r.get("name")) for r in rows])
        return rows[:1]  # chỉ giữ dòng đầu

    env.put("Vita Cashbook", "B1", code="B1", opening_balance="1000", owner="o@x")
    env.put("Vita Cashbook", "B2", code="B2", opening_balance="1000", owner="o@x")
    monkeypatch.setattr(svc, "apply_data_scope", scope)
    out = svc.book_list()
    assert [b["code"] for b in out] == ["B1"] and seen[0] == ["B1", "B2"]
    env.put("Vita Cash Import Batch", "I1", book="B1", rows_written=1)
    env.put("Vita Cash Import Batch", "I2", book="B2", rows_written=1)
    assert [b["name"] for b in svc.statement_batches()] == ["I1"]


def test_payos_link_status_checks_link_record(env: Any) -> None:
    svc = _svc()
    env.put("Vita PayOS Link", "L1", order_code=1, amount=10, status="PAID", paid_txn="t")
    assert svc.payos_link_status("L1")["status"] == "PAID"
    assert _records(env, "read")[-1] == rbac.Record("o@x", "D1", "BR1")


def test_bank_event_list_and_candidates_apply_scope(env: Any, monkeypatch: Any) -> None:
    ps = _pay_svc()
    monkeypatch.setattr(ps, "check", lambda *_a, **_k: None)
    env.put("Vita Bank Webhook Event", "T1", book="B1", amount="5", provider="sepay")
    env.put("Vita Bank Webhook Event", "T2", book="B2", amount="5", provider="sepay")
    env.put("Vita Cashbook", "B1", owner="o@x", department="D1", branch="BR1")
    env.put("Vita Cashbook", "B2", owner="o@x", department="D2", branch="BR2")
    seen: list[Any] = []

    def scope(_m: str, _a: str, rows: Any, **_k: Any) -> list[dict[str, Any]]:
        rows = list(rows)
        seen.append([(r.get("name"), r.get("department"), r.get("branch")) for r in rows])
        return [r for r in rows if r.get("branch") == "BR1"]

    monkeypatch.setattr(ps, "apply_data_scope", scope)
    out = ps.bank_event_list()
    assert [r["name"] for r in out] == ["T1"]
    assert "owner" not in out[0]
    env.put("Vita Cash Entry", "E1", direction="IN", voided=0, amount="5", owner="o@x")
    env.put(
        "Sales Invoice",
        "SI1",
        docstatus=1,
        outstanding_amount=5,
        grand_total=5,
        owner="x@x",
        customer="C",
    )
    assert [c["ref_name"] for c in ps.receipt_candidates("E1")] == []  # scope giả lọc theo branch
    assert len(seen) == 2


# --- M-05: chữ ký trước, không quét bảng ---------------------------------------------------


def _signed(order_code: int, amount: int, key: str = CHECKSUM) -> dict[str, Any]:
    data = {"orderCode": order_code, "amount": amount, "reference": "FT1", "paymentLinkId": "pl"}
    return {"code": "00", "data": data, "signature": payos.sign_webhook_data(data, key)}


def test_payos_webhook_bad_signature_never_touches_link_table(env: Any) -> None:
    from vita_erp.modules.treasury.domain.errors import SignatureError

    svc = _svc()
    env.conf["vita_payos_checksum_key_sandbox"] = CHECKSUM
    env.put(
        "Vita PayOS Link",
        "L1",
        order_code=555,
        amount=250000,
        status="PENDING",
        paid_txn="",
        book="B1",
    )
    touched: list[str] = []
    orig_all, orig_get = env.get_all, env.db.get_value
    env.get_all = lambda dt, *a, **k: (touched.append(dt), orig_all(dt, *a, **k))[1]
    env.db.get_value = lambda dt, *a, **k: (touched.append(dt), orig_get(dt, *a, **k))[1]
    with pytest.raises(SignatureError):
        svc.payos_webhook(_signed(555, 250000, key="attacker"))
    assert "Vita PayOS Link" not in touched
    assert svc.payos_webhook(_signed(555, 250000)) == {"result": "record"}
    assert env.row("Vita PayOS Link", "L1")["status"] == "PAID"


def test_guest_guard_rate_limit_and_body_cap(fake_frappe: Any) -> None:
    from vita_erp.modules.treasury.domain.errors import (
        WebhookPayloadTooLargeError,
        WebhookRateLimitedError,
    )
    from vita_erp.modules.treasury.services import guest_guard as gg

    assert gg.window_decision(119, 120, 61) == (True, 0)
    assert gg.window_decision(120, 120, 61) == (False, 59)
    fake_frappe.conf["vita_treasury_webhook_rate_per_min"] = 3
    for _ in range(3):
        gg.enforce_rate("1.2.3.4", now_s=600)
    with pytest.raises(WebhookRateLimitedError) as ei:
        gg.enforce_rate("1.2.3.4", now_s=600)
    assert ei.value.http_status == 429 and ei.value.retry_after >= 1
    gg.enforce_rate("9.9.9.9", now_s=600)  # IP khác không bị ảnh hưởng
    gg.enforce_rate("1.2.3.4", now_s=660)  # cửa sổ mới

    big = types.SimpleNamespace(content_length=gg.MAX_BODY_BYTES + 1, get_data=lambda: b"")
    with pytest.raises(WebhookPayloadTooLargeError):
        gg.read_guest_body(big)
    lying = types.SimpleNamespace(
        content_length=None, get_data=lambda: b"x" * (gg.MAX_BODY_BYTES + 1)
    )
    with pytest.raises(WebhookPayloadTooLargeError):
        gg.read_guest_body(lying)
    ok = types.SimpleNamespace(content_length=2, get_data=lambda: b"{}")
    fake_frappe.conf["vita_treasury_webhook_rate_per_min"] = 100
    assert gg.read_guest_body(ok) == b"{}"
    assert Decimal(1)  # giữ import Decimal cho kiểu tiền ở các ca trên
