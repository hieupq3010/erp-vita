"""Kiểm toán đối kháng M-01/M-02/M-04/M-10/M-11: scope hộp thư, scope HĐĐT, giữ chỗ tồn, webchat, OTP CTV.

Domain chạy thẳng; services/api chạy trên `fake_frappe` với ma trận quyền dựng tay (người gọi `me@x`).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from vita_erp.modules.omnichannel.domain import guard
from vita_erp.modules.omnichannel.domain.errors import RateLimitedError
from vita_erp.modules.retail.domain import partner as pt
from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

S = rbac.Scope
ALL_ON = dict.fromkeys(registry.ALL_MODULES, True)


@pytest.fixture
def core(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {
        "matrix": {},
        "users": {
            "me@x": rbac.User("me@x", frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"}))
        },
    }
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(ALL_ON))
    monkeypatch.setattr(frappe_api, "_load_matrix", lambda: state["matrix"])
    monkeypatch.setattr(
        frappe_api,
        "_current_user",
        lambda user_id=None: state["users"].get(
            user_id or "me@x", rbac.User(user_id or "", frozenset())
        ),
    )
    fake_frappe.session.user = "me@x"
    fake_frappe.roles = ["Employee"]
    frappe_api.state = state  # type: ignore[attr-defined]
    return frappe_api


def grant(core: Any, module: str, action: str, *scopes: rbac.Scope, pos: str = "P") -> None:
    g = core.state["matrix"].get(pos, ())
    core.state["matrix"][pos] = (*g, rbac.Grant(module, action, frozenset(scopes)))


def svc(path: str) -> Any:
    return importlib.import_module(f"vita_erp.modules.{path}")


# ============================================================ M-01 omnichannel
def _convs(fake: Any) -> None:
    fake.put("Vita Omni Conversation", "C-MINE", channel="zalo", status="OPEN", assigned_to="me@x",
             owner="Administrator", department="D1", branch="B1")  # fmt: skip
    fake.put("Vita Omni Conversation", "C-OTHER", channel="zalo", status="OPEN", assigned_to="bob@x",
             owner="Administrator", department="D2", branch="B2")  # fmt: skip
    fake.put("Vita Omni Conversation", "C-NEW", channel="zalo", status="OPEN", assigned_to="",
             owner="Administrator", department="D2", branch="B2")  # fmt: skip


def test_m01_list_conversations_and_inbox_apply_data_scope(core: Any, fake_frappe: Any) -> None:
    _convs(fake_frappe)
    grant(core, "mod_omnichannel", "read", S.OWN_ONLY)
    omni = svc("omnichannel.services")
    assert [r["name"] for r in omni.list_conversations()] == ["C-MINE"]
    assert all("owner" not in r for r in omni.list_conversations())
    inbox = svc("omnichannel.services.inbox_service")
    out = inbox.list_inbox()
    assert [i["name"] for i in out["items"]] == ["C-MINE"] and out["counts"]["OPEN"] == 1


def test_m01_company_scope_sees_all(core: Any, fake_frappe: Any) -> None:
    _convs(fake_frappe)
    grant(core, "mod_omnichannel", "read", S.COMPANY_ALL)
    assert len(svc("omnichannel.services").list_conversations()) == 3


def test_m01_conversation_actions_check_record_scope(core: Any, fake_frappe: Any) -> None:
    _convs(fake_frappe)
    grant(core, "mod_omnichannel", "read", S.OWN_ONLY)
    grant(core, "mod_omnichannel", "write", S.OWN_ONLY)
    omni = svc("omnichannel.services")
    inbox = svc("omnichannel.services.inbox_service")
    assert omni.set_status("C-MINE", "DONE")["status"] == "DONE"
    for call in (
        lambda: omni.set_status("C-OTHER", "DONE"),
        lambda: omni.send_message("C-OTHER", "hi"),
        lambda: inbox.get_conversation("C-OTHER"),
        lambda: inbox.update_contact("C-OTHER", note="x"),
        lambda: inbox.tag_attribution("C-OTHER", ad_id="A1"),
        lambda: inbox.send_payment_link("C-OTHER", "1000"),
        lambda: inbox.create_lead_from_conversation("C-OTHER"),
    ):
        with pytest.raises(PermissionDeniedError):
            call()
    assert fake_frappe.row("Vita Omni Conversation", "C-OTHER")["status"] == "OPEN"


def test_m01_assign_validates_target_user(core: Any, fake_frappe: Any) -> None:
    _convs(fake_frappe)
    grant(core, "mod_omnichannel", "write", S.COMPANY_ALL)
    core.state["users"]["ok@x"] = rbac.User(
        "ok@x", frozenset({"P"}), frozenset({"D2"}), frozenset({"B2"})
    )
    core.state["users"]["noperm@x"] = rbac.User("noperm@x", frozenset({"Q"}))
    core.state["users"]["off@x"] = rbac.User("off@x", frozenset({"P"}))
    fake_frappe.put("User", "ok@x", enabled=1)
    fake_frappe.put("User", "noperm@x", enabled=1)
    fake_frappe.put("User", "off@x", enabled=0)
    omni = svc("omnichannel.services")
    for bad in ("ghost@x", "off@x", "noperm@x", ""):
        with pytest.raises(InvalidArgumentError):
            omni.assign("C-NEW", bad)
    assert fake_frappe.row("Vita Omni Conversation", "C-NEW")["assigned_to"] == ""
    assert omni.assign("C-NEW", "ok@x")["assigned_to"] == "ok@x"


# ============================================================ M-02 einvoice
def _invoices(fake: Any) -> None:
    blank = dict.fromkeys(
        ("series", "number", "grand_total", "issued_at", "invoice_kind", "original_invoice_id",
         "replaced_by", "tax_status", "adjustments"), None)  # fmt: skip
    fake.put("Vita E-Invoice", "INV-MINE", **blank, source_doc="S1", status="DRAFT", owner="me@x",
             department="D1", branch="B1", customer_name="A", payload_json="{}")  # fmt: skip
    fake.put("Vita E-Invoice", "INV-OTHER", **blank, source_doc="S2", status="DRAFT", owner="zed@x",
             department="D2", branch="B2", customer_name="B", payload_json="{}")  # fmt: skip


def test_m02_list_and_get_respect_department_scope(core: Any, fake_frappe: Any) -> None:
    _invoices(fake_frappe)
    grant(core, "mod_einvoice", "read", S.DEPARTMENT)
    e = svc("einvoice.services.einvoice_service")
    assert [r["name"] for r in e.list_invoices()] == ["INV-MINE"]
    for call in (
        lambda: e.get_invoice("INV-OTHER"),
        lambda: e.lookup("INV-OTHER"),
        lambda: e.render("INV-OTHER", "pdf"),
    ):
        with pytest.raises(PermissionDeniedError):
            call()


def test_m02_write_actions_check_invoice_record(core: Any, fake_frappe: Any) -> None:
    _invoices(fake_frappe)
    for act in ("write", "cancel", "submit"):
        grant(core, "mod_einvoice", act, S.OWN_ONLY)
    e = svc("einvoice.services.einvoice_service")
    cust = {"name": "X", "tax_code": "", "address": "a", "email": ""}
    lines = [{"name": "i", "qty": "1", "net_rate": "10", "vat_rate": "0"}]
    for call in (
        lambda: e.adjust("INV-OTHER", "INCREASE", "r", cust, lines, "k"),
        lambda: e.replace("INV-OTHER", "r", cust, lines, "k"),
        lambda: e.cancel("INV-OTHER", "r", "2026-12-01", "BB1"),
        lambda: e.issue("INV-OTHER"),
        lambda: e.resend_tax("INV-OTHER"),
    ):
        with pytest.raises(PermissionDeniedError):
            call()


# ============================================================ M-04 inventory
def test_m04_reserve_checks_warehouse_branch(core: Any, fake_frappe: Any) -> None:
    fake_frappe.put("Warehouse", "WH-A", branch="B1")
    fake_frappe.put("Warehouse", "WH-B", branch="B2")
    grant(core, "mod_inventory", "write", S.BRANCH_WAREHOUSE)
    api = svc("inventory.api.reservation")
    assert api.warehouse_record("WH-A").branch == "B1"
    assert api.warehouse_record("WH-A").owner == "me@x"
    reserved: list[tuple[str, str]] = []
    api.svc.reserve = lambda item, wh, qty, label: (
        reserved.append((wh, label)) or SimpleNamespace(allocations=(), shortage=0)
    )
    api.reserve("I", "WH-A", "1", "SO-1")
    assert reserved == [("WH-A", "SO-1")]
    with pytest.raises((fake_frappe.PermissionError, fake_frappe.ValidationError)):
        api.reserve("I", "WH-B", "1", "SO-2")  # kho chi nhánh khác
    assert reserved == [("WH-A", "SO-1")]


def test_m04_open_label_cap_per_caller(core: Any, fake_frappe: Any) -> None:
    api = svc("inventory.api.reservation")
    fake_frappe.conf["inventory_max_open_reservations_per_user"] = 3
    for i in range(3):
        fake_frappe.put("Vita Stock Reservation", f"R{i}", owner="me@x", status="RESERVED",
                        reserved_for=f"SO-{i}")  # fmt: skip
    fake_frappe.put(
        "Vita Stock Reservation", "RX", owner="zed@x", status="RESERVED", reserved_for="SO-9"
    )
    api.assert_open_label_cap("SO-1")  # gọi lại nhãn đã có: không tính thêm
    with pytest.raises(Exception, match="chưa xác nhận"):
        api.assert_open_label_cap("SO-NEW")
    fake_frappe.roles = ["System Manager"]  # quản trị miễn hạn mức
    api.assert_open_label_cap("SO-NEW")


# ============================================================ M-10 webchat
@pytest.mark.parametrize(
    ("origin", "token", "ok"),
    [
        (None, "tok", False),  # token một mình không đủ khi đã cấu hình danh sách origin
        ("https://a.com", "tok", True),
        ("https://evil.com", "tok", False),
    ],
)
def test_m10_origin_required_with_widget_token(origin: str | None, token: str, ok: bool) -> None:
    assert (
        guard.webchat_authorized(
            origin=origin,
            widget_token=token,
            allowed_origins={"https://a.com"},
            expected_widget_token="tok",
        )
        is ok
    )


def test_m10_token_only_still_works_when_no_origin_list() -> None:
    assert guard.webchat_authorized(
        origin=None, widget_token="tok", allowed_origins=set(), expected_widget_token="tok"
    )


def test_m10_parse_daily_quota() -> None:
    assert guard.parse_daily_quota("5") == 5
    for bad in (None, "", "abc", "0", "-3"):
        assert guard.parse_daily_quota(bad) == guard.NEW_CONV_PER_IP_DAY


def _chat(token: str, mid: str) -> bytes:
    import json

    return json.dumps({"token": token, "message_id": mid, "text": "hi"}).encode()


def test_m10_new_conversation_daily_quota_per_ip(core: Any, fake_frappe: Any) -> None:
    fake_frappe.conf.update(
        {
            "webchat_widget_token": "wt",
            "omni_webchat_allowed_origins": "https://shop.example.com",
            "omni_webchat_new_conv_per_ip_day": 3,
        }
    )
    fake_frappe.local.request_ip = "9.9.9.9"
    omni = svc("omnichannel.services")
    gg = svc("omnichannel.services.guest_guard")
    gg.MEMORY.clear()
    clock = {"ms": 1_000_000}
    gg._now_ms = lambda: clock["ms"]
    hdr = {"Origin": "https://shop.example.com", "X-Vita-Widget-Token": "wt"}
    for i in range(3):
        clock["ms"] += 60_000  # tránh bucket tần suất; chỉ thử hạn mức ngày
        omni.handle_webhook("webchat", hdr, _chat(f"{i:020d}", f"m{i}"))
    clock["ms"] += 60_000
    omni.handle_webhook(
        "webchat", hdr, _chat(f"{0:020d}", "m-again")
    )  # hội thoại cũ: không tính quota
    with pytest.raises(RateLimitedError) as err:
        omni.handle_webhook("webchat", hdr, _chat("n" * 20, "m-new"))
    assert err.value.retry_after > 3600
    fake_frappe.local.request_ip = "8.8.8.8"  # IP khác không bị ảnh hưởng
    omni.handle_webhook("webchat", hdr, _chat("n" * 20, "m-other-ip"))
    clock["ms"] += 86_400_000 + 120_000  # sang ngày mới
    fake_frappe.local.request_ip = "9.9.9.9"
    omni.handle_webhook("webchat", hdr, _chat("q" * 20, "m-next-day"))


# ============================================================ M-11 retail OTP
@pytest.fixture
def ptn(fake_frappe: Any) -> Any:
    fake_frappe.local.request_ip = "1.2.3.4"
    fake_frappe.conf.update({"vita_retail_otp_salt": "s3cret"})
    fake_frappe.utils.now_datetime = lambda: fake_frappe.now
    return svc("retail.services.partner_service")


def test_m11_missing_salt_is_error_not_default(ptn: Any, fake_frappe: Any) -> None:
    fake_frappe.conf.clear()
    with pytest.raises(ptn.OtpNotConfiguredError):
        ptn.request_otp("0912345678")
    assert not fake_frappe.store.get("Vita Partner Otp")
    fake_frappe.conf["vita_retail_otp_echo"] = True  # dev-live: giữ chạy được
    assert ptn.request_otp("0912345678")["sent"] is True
    fake_frappe.conf.clear()
    fake_frappe.conf["encryption_key"] = "site-key"
    assert ptn.request_otp("0912345679")["sent"] is True


def test_m11_request_otp_rate_limited_per_ip(ptn: Any, fake_frappe: Any) -> None:
    fake_frappe.conf["vita_retail_otp_per_ip_per_hour"] = 3
    for i in range(3):
        ptn.request_otp(f"09123456{i:02d}")
    with pytest.raises(ptn.OtpRateLimitError):
        ptn.request_otp("0912345699")
    fake_frappe.local.request_ip = "5.6.7.8"
    ptn.request_otp("0912345699")


def test_m11_request_otp_global_cap(ptn: Any, fake_frappe: Any) -> None:
    fake_frappe.conf["vita_retail_otp_global_per_hour"] = 2
    for i in range(2):
        fake_frappe.local.request_ip = f"10.0.0.{i}"
        ptn.request_otp(f"09123456{i:02d}")
    fake_frappe.local.request_ip = "10.0.0.9"
    with pytest.raises(ptn.OtpRateLimitError):
        ptn.request_otp("0912345600")


def test_m11_lookup_ref_rate_limited(ptn: Any, fake_frappe: Any) -> None:
    fake_frappe.conf["vita_retail_lookup_per_ip_per_hour"] = 2
    assert ptn.lookup_ref("ABC")["valid"] is False
    ptn.lookup_ref("ABC")
    with pytest.raises(ptn.OtpRateLimitError):
        ptn.lookup_ref("ABC")


def _otp_row(code: str, **over: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "name": "O1", "code_hash": pt.hash_otp("0912345678", code, "s3cret"),
        "expires_epoch": 4_102_444_800, "attempts": 0, "used": 0,
    }  # fmt: skip
    return SimpleNamespace(**{**base, **over})


def test_m11_register_locks_row_and_increments_attempts_atomically(
    ptn: Any, fake_frappe: Any
) -> None:
    fake_frappe.db.sql_results = [[_otp_row("123456")]]
    with pytest.raises(ptn.OtpRejectedError):
        ptn.register("An Nguyen", "0912345678", "000000", agreed=True)
    select, update = fake_frappe.db.sql_calls[0][0], fake_frappe.db.sql_calls[1][0]
    assert select.endswith("for update") and "used = 0" in select
    assert "attempts = attempts + 1" in update and "attempts < " in update
    assert getattr(fake_frappe.db, "commits", 0) == 1  # lần đoán sai phải bền (không bị rollback)


def test_m11_register_success_uses_random_referral(ptn: Any, fake_frappe: Any) -> None:
    fake_frappe.db.sql_results = [[_otp_row("123456")]]
    fake_frappe.put("Vita Partner Otp", "O1", used=0)
    out = ptn.register("An Nguyen", "0912345678", "123456", agreed=True)
    assert out["status"] == "PENDING" and len(out["referral_code"]) == pt.REFERRAL_LENGTH
    assert fake_frappe.row("Vita Partner Otp", "O1")["used"] == 1


def test_m11_referral_codes_random_not_derivable() -> None:
    codes = {pt.new_referral_code() for _ in range(200)}
    assert len(codes) == 200 and all(
        len(c) == 8 and set(c) <= set(pt.REFERRAL_ALPHABET) for c in codes
    )
    assert not hasattr(pt, "referral_code")  # hàm suy ra từ số điện thoại đã bị gỡ


_ = Callable
