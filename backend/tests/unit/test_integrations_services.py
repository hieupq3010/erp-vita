"""Lớp services của tích hợp trên Frappe giả: webhook PayOS idempotent TRƯỚC khi ghi Sổ quỹ, kho token Zalo,
kiểm tra kết nối khi thiếu khoá. Không mạng, không khoá thật."""

from __future__ import annotations

import sys
import types
from decimal import Decimal
from typing import Any

import pytest
from vita_erp.modules.treasury.domain import payos

CHECKSUM = "unit-test-checksum"


def _signed(
    order_code: int, amount: int, reference: str = "FT1", key: str = CHECKSUM
) -> dict[str, Any]:
    data = {
        "orderCode": order_code,
        "amount": amount,
        "reference": reference,
        "paymentLinkId": "pl",
    }
    return {"code": "00", "data": data, "signature": payos.sign_webhook_data(data, key)}


@pytest.fixture
def payos_env(fake_frappe: Any) -> Any:
    fake_frappe.conf["vita_payos_checksum_key_sandbox"] = CHECKSUM
    fake_frappe.logger = lambda: types.SimpleNamespace(info=lambda *_a, **_k: None)
    fake_frappe.put("Vita Cashbook", "B1", opening_balance="1000", allow_negative=0)
    fake_frappe.put(
        "Vita PayOS Link",
        "L1",
        order_code=555,
        amount=250000,
        status="PENDING",
        paid_txn="",
        book="B1",
    )
    return fake_frappe


def _svc() -> Any:
    from vita_erp.modules.treasury.services import treasury_service

    return treasury_service


def _balance(fake: Any) -> Decimal:
    total = Decimal("1000")
    for e in fake.store.get("Vita Cash Entry", {}).values():
        sign = 1 if e["direction"] == "IN" else -1
        total += sign * Decimal(str(e["amount"]))
    return total


def test_webhook_records_once_then_duplicate_and_conserves_balance(payos_env: Any) -> None:
    svc = _svc()
    body = _signed(555, 250000)
    assert svc.payos_webhook(body) == {"result": "record"}
    assert payos_env.row("Vita PayOS Link", "L1")["status"] == "PAID"
    assert payos_env.row("Vita PayOS Link", "L1")["paid_txn"] == "payos-FT1-555"
    assert _balance(payos_env) == Decimal("251000")
    assert len(payos_env.store["Vita Cash Entry"]) == 1
    # PayOS gửi lại cùng webhook (replay/retry): KHÔNG ghi sổ lần hai
    assert svc.payos_webhook(body) == {"result": "duplicate"}
    assert svc.payos_webhook(body) == {"result": "duplicate"}
    assert len(payos_env.store["Vita Cash Entry"]) == 1
    assert _balance(payos_env) == Decimal("251000")


def test_webhook_amount_mismatch_never_touches_ledger(payos_env: Any) -> None:
    svc = _svc()
    assert svc.payos_webhook(_signed(555, 100)) == {"result": "mismatch"}
    link = payos_env.row("Vita PayOS Link", "L1")
    assert link["status"] == "MISMATCH" and str(link["paid_amount"]) == "100"
    assert not payos_env.store.get("Vita Cash Entry")
    assert _balance(payos_env) == Decimal("1000")


def test_webhook_bad_signature_and_unknown_order_do_nothing(payos_env: Any) -> None:
    from vita_erp.modules.treasury.domain.errors import SignatureError

    svc = _svc()
    with pytest.raises(SignatureError):
        svc.payos_webhook(_signed(555, 250000, key="attacker-key"))
    assert svc.payos_webhook(_signed(999, 5)) == {"result": "ignored"}
    assert not payos_env.store.get("Vita Cash Entry")
    assert payos_env.row("Vita PayOS Link", "L1")["status"] == "PENDING"


def test_webhook_without_configured_key_is_rejected(fake_frappe: Any) -> None:
    from vita_erp.modules.treasury.domain.errors import SignatureError

    fake_frappe.logger = lambda: types.SimpleNamespace(info=lambda *_a, **_k: None)
    with pytest.raises(SignatureError):
        _svc().payos_webhook(_signed(1, 1))


def test_webhook_cancelled_link_is_ignored(payos_env: Any) -> None:
    payos_env.row("Vita PayOS Link", "L1")["status"] = "CANCELLED"
    assert _svc().payos_webhook(_signed(555, 250000)) == {"result": "ignored"}
    assert not payos_env.store.get("Vita Cash Entry")


def _password_stub() -> tuple[dict[str, str], Any]:
    vault: dict[str, str] = {}
    mod = types.ModuleType("frappe.utils.password")

    def set_encrypted_password(
        doctype: str, name: str, pwd: str, fieldname: str = "password"
    ) -> None:
        vault[f"{doctype}/{name}/{fieldname}"] = pwd

    def get_decrypted_password(
        doctype: str, name: str, fieldname: str = "password", raise_exception: bool = True
    ) -> str:
        return vault.get(f"{doctype}/{name}/{fieldname}", "")

    mod.set_encrypted_password = set_encrypted_password  # type: ignore[attr-defined]
    mod.get_decrypted_password = get_decrypted_password  # type: ignore[attr-defined]
    return vault, mod


def test_token_store_roundtrip_and_encrypted_fields(fake_frappe: Any) -> None:
    from vita_erp.modules.omnichannel.domain.zalo_oa import TokenSet
    from vita_erp.modules.omnichannel.services.zalo_token_store import FrappeTokenStore

    vault, mod = _password_stub()
    sys.modules["frappe.utils.password"] = mod
    fake_frappe.db.commit = lambda: None  # type: ignore[attr-defined]
    try:
        fake_frappe.put(
            "Vita Integration Token", "zalo", provider="zalo"
        )  # autoname field:provider
        store = FrappeTokenStore("zalo")
        assert store.load() is None  # hàng có nhưng chưa có token
        store.save(TokenSet("AT-1", "RT-1", 123456))
        got = store.load()
        assert got == TokenSet("AT-1", "RT-1", 123456)
        # token nằm trong kho mật khẩu của Frappe, không nằm trong cột thường của hàng
        row = fake_frappe.store["Vita Integration Token"]["zalo"]
        assert "AT-1" not in str(row) and "RT-1" not in str(row)
        assert "AT-1" in vault.values() and "RT-1" in vault.values()
        store.save(TokenSet("AT-2", "RT-2", 999))  # lần hai cập nhật, không nhân đôi hàng
        assert store.load() == TokenSet("AT-2", "RT-2", 999)
        assert len(fake_frappe.store["Vita Integration Token"]) == 1
    finally:
        sys.modules.pop("frappe.utils.password", None)


def test_connection_test_not_configured_makes_no_network_call(fake_frappe: Any) -> None:
    from vita_erp.vita_core import integration_api as api
    from vita_erp.vita_core import integration_policy as pol

    for provider in ("zalo", "meta", "payos", "vietinvoice"):
        rep = api.run_connection_test(provider)
        assert rep.status == pol.ST_NOT_CONFIGURED and rep.ok is False
        assert rep.missing and all(name.endswith("_SANDBOX") for name in rep.missing)
    with pytest.raises(Exception, match="không hỗ trợ"):
        api.run_connection_test("paypal")


def test_integrations_state_never_contains_secret_values(fake_frappe: Any) -> None:
    from vita_erp.vita_core import integration_api as api

    fake_frappe.conf["zalo_app_secret_sandbox"] = "SUPER-SECRET-VALUE"
    fake_frappe.conf["zalo_app_id_sandbox"] = "12345"
    state = api.get_integrations_state()
    text = repr(state)
    assert "SUPER-SECRET-VALUE" not in text and "12345" not in text
    zalo = next(p for p in state["providers"] if p["id"] == "zalo")
    fields = {f["key"]: f for f in zalo["fields"]}
    assert fields["ZALO_APP_SECRET_SANDBOX"]["present"] is True
    assert fields["ZALO_APP_SECRET_SANDBOX"]["secret"] is True
    assert "ZALO_OA_SECRET_SANDBOX" in zalo["missing"]
    assert state["mode"] == "SANDBOX"
