"""Wave 2 bảo mật (5 lỗ hổng Medium): CRM Data Scope, webhook webchat, token Mini App, check_conflicts, post_note.

Domain thuần chạy thẳng; lớp services/api chạy với `fake_frappe` (người dùng "me@x", vị trí "P").
"""

from __future__ import annotations

import importlib
import json
import sys
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.collab.domain import calendar as cal
from vita_erp.modules.omnichannel.domain import guard
from vita_erp.modules.omnichannel.domain import ratelimit as rl
from vita_erp.modules.omnichannel.domain.errors import (
    PayloadTooLargeError,
    RateLimitedError,
    WebchatForbiddenError,
)
from vita_erp.modules.portal_miniapp.domain import gateway as gw
from vita_erp.modules.portal_miniapp.domain import zalo_auth as za
from vita_erp.modules.portal_miniapp.domain.errors import (
    InvalidTokenError,
    ZaloAuthUnavailableError,
)
from vita_erp.vita_core import matrix_admin as ma
from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import NotFoundError, PermissionDeniedError

S = rbac.Scope
ALL_ON = dict.fromkeys(registry.ALL_MODULES, True)


# ============================================================================ fixtures
@pytest.fixture
def core(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {
        "matrix": {},
        "modules": dict(ALL_ON),
        "user": rbac.User("me@x", frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"})),
    }
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(state["modules"]))
    monkeypatch.setattr(frappe_api, "_load_matrix", lambda: state["matrix"])
    monkeypatch.setattr(
        frappe_api,
        "_current_user",
        lambda user_id=None: (
            state["user"]
            if user_id in (None, state["user"].id)
            else rbac.User(user_id, frozenset())
        ),
    )
    frappe_api.state = state  # type: ignore[attr-defined]
    fake_frappe.session.user = "me@x"
    fake_frappe.roles = ["Employee"]
    return frappe_api


def grant(core: Any, module: str, action: str, *scopes: S, pos: str = "P") -> None:
    g = core.state["matrix"].get(pos, ())
    core.state["matrix"][pos] = (*g, rbac.Grant(module, action, frozenset(scopes)))


def svc(path: str) -> Any:
    return importlib.import_module(f"vita_erp.modules.{path}")


@pytest.fixture
def shell(core: Any, fake_frappe: Any) -> Any:
    """`shell_api` nạp lại trên frappe giả (module này không nằm trong danh sách dọn của conftest)."""
    name = "vita_erp.vita_core.shell_api"
    sys.modules.pop(name, None)
    fake_frappe.utils.now = lambda: "2026-12-09 09:00:00"
    fake_frappe.has_permission = lambda dt, ptype, doc=None, **_k: core.has_permission(
        doc, None, ptype
    )
    mod = importlib.import_module(name)
    yield mod
    sys.modules.pop(name, None)


# ============================================================================ 1. CRM Data Scope
def _emp(fake: Any, user: str, dept: str | None, branch: str | None) -> None:
    fake.put("Employee", f"E-{user}", user_id=user, department=dept, branch=branch, status="Active")


def _customers(fake: Any) -> None:
    _emp(fake, "me@x", "D1", "B1")
    _emp(fake, "peer@x", "D1", "B1")
    _emp(fake, "far@x", "D9", "B9")
    for name, owner in (
        ("C-own", "me@x"),
        ("C-peer", "peer@x"),
        ("C-far", "far@x"),
        ("C-ghost", "gone@x"),
    ):
        fake.put("Customer", name, customer_name=name, customer_type="Company", tax_id="",
                 mobile_no="", customer_group="", owner=owner)  # fmt: skip


@pytest.mark.parametrize(
    ("scopes", "expected"),
    [
        ((S.OWN_ONLY,), ["C-own"]),
        ((S.DEPARTMENT,), ["C-own", "C-peer"]),
        ((S.BRANCH_WAREHOUSE,), ["C-own", "C-peer"]),
        ((S.OWN_ONLY, S.DEPARTMENT), ["C-own", "C-peer"]),
        ((S.APPROVER_QUEUE,), []),  # Customer không có hàng đợi duyệt: không scope nào mở
        ((S.COMPANY_ALL,), ["C-far", "C-ghost", "C-own", "C-peer"]),
    ],
)
def test_list_customers_applies_each_data_scope(
    core: Any, fake_frappe: Any, scopes: tuple[S, ...], expected: list[str]
) -> None:
    _customers(fake_frappe)
    grant(core, "mod_crm", "read", *scopes)
    ws = svc("crm.services.workspace_service")
    assert sorted(r["name"] for r in ws.list_customers("")) == expected
    assert all("owner" not in r for r in ws.list_customers(""))  # không lộ cột nội bộ


def test_list_customers_without_read_grant_is_denied(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    ws = svc("crm.services.workspace_service")
    with pytest.raises(PermissionDeniedError):
        ws.list_customers("")


def test_list_customers_counts_only_visible_open_deals(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    for n, owner in (("D-1", "me@x"), ("D-2", "far@x"), ("D-3", "far@x")):
        fake_frappe.put("Vita Deal", n, customer="C-own", status="Open", is_deleted=0, owner=owner,
                        department="D1" if owner == "me@x" else "D9", branch=None)  # fmt: skip
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    ws = svc("crm.services.workspace_service")
    assert [r["open_deals"] for r in ws.list_customers("")] == [1]


def test_converted_customer_is_visible_to_the_converter_only(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    fake_frappe.put("Vita CRM Conversion", "CV-1", customer="C-far", lead="L1", owner="me@x",
                    department="D1", branch="B1")  # fmt: skip
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    ws = svc("crm.services.workspace_service")
    assert sorted(r["name"] for r in ws.list_customers("")) == ["C-far", "C-own"]
    fake_frappe.put("Vita CRM Conversion", "CV-1", customer="C-far", lead="L1", owner="far@x",
                    department="D9", branch="B9")  # fmt: skip
    assert sorted(r["name"] for r in ws.list_customers("")) == ["C-own"]


def test_customer_360_denies_other_owners_customer_with_403(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    crm = svc("crm.services.crm_service")
    with pytest.raises(PermissionDeniedError):
        crm.customer_360("C-far")
    assert fake_frappe.local.response["http_status_code"] == 403
    with pytest.raises(NotFoundError):
        crm.customer_360("C-none")


def test_customer_tabs_denies_other_owners_customer(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    ws = svc("crm.services.workspace_service")
    with pytest.raises(PermissionDeniedError):
        ws.customer_tabs("C-far")
    assert ws.customer_tabs("C-own")["contacts"] == []


def test_list_contacts_filters_each_contact_by_scope(core: Any, fake_frappe: Any) -> None:
    _customers(fake_frappe)
    for n, owner, dept in (("K-1", "me@x", "D1"), ("K-2", "peer@x", "D1"), ("K-3", "far@x", "D9")):
        fake_frappe.put("Vita CRM Contact", n, customer="C-own", first_name=n, phone="09", email="",
                        owner=owner, department=dept, branch=None)  # fmt: skip
    ws = svc("crm.services.workspace_service")
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    assert [c["name"] for c in ws.list_contacts("")] == ["K-1"]
    grant(core, "mod_crm", "read", S.DEPARTMENT)
    assert [c["name"] for c in ws.list_contacts("")] == ["K-1", "K-2"]
    grant(core, "mod_crm", "read", S.COMPANY_ALL)
    rows = ws.list_contacts("")
    assert [c["name"] for c in rows] == ["K-1", "K-2", "K-3"]
    assert all(set(c) == {"name", "customer", "first_name", "phone", "email"} for c in rows)


def test_apply_data_scope_guest_and_module_off_return_nothing(core: Any, fake_frappe: Any) -> None:
    rows = [{"name": "A", "owner": "me@x"}]
    grant(core, "mod_crm", "read", S.COMPANY_ALL)
    assert core.apply_data_scope("mod_crm", "read", rows) == rows
    core.state["modules"]["mod_crm"] = False
    assert core.apply_data_scope("mod_crm", "read", rows) == []
    core.state["modules"]["mod_crm"] = True
    fake_frappe.session.user = "Guest"
    assert core.apply_data_scope("mod_crm", "read", rows) == []


# ============================================================================ 2. webchat guest
def test_token_bucket_burst_refill_and_retry_after() -> None:
    cfg = rl.BucketConfig(rate_per_min=30, burst=10)
    state: rl.BucketState | None = None
    for i in range(10):
        d = rl.take(cfg, state, 1_000)
        assert d.allowed, i
        state = d.state
    blocked = rl.take(cfg, state, 1_000)
    assert not blocked.allowed and blocked.retry_after == 2  # 0,5 token/giây -> 2 giây cho 1 token
    assert rl.take(cfg, blocked.state, 1_000 + 1_999).allowed is False
    assert rl.take(cfg, blocked.state, 1_000 + 2_000).allowed is True
    # nghỉ rất lâu: đầy đúng `burst`, không hơn
    idle = rl.take(cfg, blocked.state, 1_000 + 3_600_000)
    assert idle.allowed and idle.remaining == 9


def test_token_bucket_clock_going_backwards_never_refills() -> None:
    cfg = rl.BucketConfig(rate_per_min=60, burst=1)
    first = rl.take(cfg, None, 10_000)
    assert first.allowed
    back = rl.take(cfg, first.state, 5_000)
    assert not back.allowed and back.state.ts_ms == 10_000


def test_token_bucket_rejects_bad_config() -> None:
    for rate, burst in ((0, 5), (5, 0), (-1, 5)):
        with pytest.raises(Exception, match="dương"):
            rl.BucketConfig(rate, burst)
    with pytest.raises(Exception, match="cost"):
        rl.take(rl.BucketConfig(1, 1), None, 0, cost=2)


@given(
    rate=st.integers(1, 600),
    burst=st.integers(1, 50),
    gaps=st.lists(st.integers(0, 120_000), min_size=1, max_size=60),
)
def test_token_bucket_never_exceeds_burst_plus_rate(rate: int, burst: int, gaps: list[int]) -> None:
    """Số yêu cầu được phép trong mọi chuỗi <= burst + rate * thời gian (không bao giờ vượt hạn mức)."""
    cfg = rl.BucketConfig(rate, burst)
    state: rl.BucketState | None = None
    now, allowed = 0, 0
    for gap in gaps:
        now += gap
        d = rl.take(cfg, state, now)
        state = d.state
        allowed += d.allowed
        assert 0 <= d.state.units <= cfg.capacity
    assert allowed <= burst + rate * now / 60_000 + 1e-9


def test_token_bucket_exact_numbers() -> None:
    cfg = rl.BucketConfig(rate_per_min=30, burst=10)
    assert cfg.capacity == 10 * rl.SCALE == 600_000
    assert cfg.ttl_seconds == 80
    assert rl.BucketConfig(7, 3).ttl_seconds == 86
    first = rl.take(cfg, None, 5_000)
    assert (first.allowed, first.retry_after, first.remaining) == (True, 0, 9)
    assert first.state == rl.BucketState(9 * rl.SCALE, 5_000)
    # nạp lại: 1_000 ms * 30 đơn vị/ms = 30_000 đơn vị = 0,5 token
    half = rl.take(cfg, rl.BucketState(0, 5_000), 6_000)
    assert not half.allowed and half.state == rl.BucketState(30_000, 6_000)
    assert half.remaining == 0 and half.retry_after == 1  # còn thiếu 30_000 đơn vị = 1000 ms
    near = rl.take(cfg, rl.BucketState(0, 0), 0)
    assert near.retry_after == 2 and near.state == rl.BucketState(0, 0)
    exact = rl.take(cfg, rl.BucketState(0, 0), 2_000)
    assert exact.allowed and exact.state == rl.BucketState(0, 2_000) and exact.remaining == 0
    # nhịp lẻ: thiếu 1 đơn vị vẫn phải chờ >= 1 giây, không được phép sớm
    short = rl.take(cfg, rl.BucketState(rl.SCALE - 1, 0), 0)
    assert not short.allowed and short.retry_after == 1 and short.remaining == 0
    assert rl.take(cfg, rl.BucketState(rl.SCALE, 0), 0).allowed  # đúng 1 token: được phép


def test_token_bucket_cost_boundaries() -> None:
    cfg = rl.BucketConfig(60, 5)
    assert rl.take(cfg, None, 0, cost=5).remaining == 0  # cost == burst: hợp lệ
    assert not rl.take(cfg, rl.BucketState(4 * rl.SCALE, 0), 0, cost=5).allowed
    for bad in (0, -1, 6):
        with pytest.raises(Exception, match="cost"):
            rl.take(cfg, None, 0, cost=bad)
    with pytest.raises(Exception, match="dương"):
        rl.BucketConfig(1, 0)
    with pytest.raises(Exception, match="dương"):
        rl.BucketConfig(0, 1)
    assert rl.BucketConfig(1, 1).burst == 1  # biên nhỏ nhất hợp lệ


def test_token_bucket_idle_caps_at_capacity_not_above() -> None:
    cfg = rl.BucketConfig(30, 10)
    d = rl.take(cfg, rl.BucketState(0, 0), 10**9)
    assert d.state.units == cfg.capacity - rl.SCALE and d.remaining == 9
    d2 = rl.take(cfg, rl.BucketState(cfg.capacity, 100), 100)
    assert d2.state == rl.BucketState(cfg.capacity - rl.SCALE, 100)


def test_payload_limit_is_64kb() -> None:
    guard.require_payload_size(guard.MAX_PAYLOAD_BYTES)
    guard.require_payload_size(None)
    with pytest.raises(PayloadTooLargeError):
        guard.require_payload_size(guard.MAX_PAYLOAD_BYTES + 1)
    assert PayloadTooLargeError.http_status == 413


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("https://Shop.Example.com", "https://shop.example.com"),
        ("https://shop.example.com:443/", "https://shop.example.com"),
        ("http://shop.example.com:8080", "http://shop.example.com:8080"),
        ("null", None),
        ("*", None),
        ("https://user@shop.example.com", None),
        ("https://shop.example.com/path", None),
        ("javascript:alert(1)", None),
        ("", None),
    ],
)
def test_normalize_origin(raw: str, want: str | None) -> None:
    assert guard.normalize_origin(raw) == want


def test_wildcard_origin_in_config_never_opens_the_gate() -> None:
    allowed = guard.parse_origins("*, https://ok.example.com ,null")
    assert allowed == {"https://ok.example.com"}
    assert not guard.origin_allowed("https://evil.example.com", allowed)


@pytest.mark.parametrize(
    ("origin", "token", "origins", "expected", "ok"),
    [
        (None, None, set(), "", False),  # chưa cấu hình gì: fail-closed
        ("https://a.com", "t", set(), "", False),
        (None, "tok", set(), "tok", True),
        (None, "bad", set(), "tok", False),
        (None, None, set(), "tok", False),
        ("https://a.com", "tok", {"https://a.com"}, "tok", True),
        ("https://evil.com", "tok", {"https://a.com"}, "tok", False),
        ("https://a.com", "bad", {"https://a.com"}, "tok", False),
        ("https://a.com", None, {"https://a.com"}, "", True),  # chỉ cấu hình origin
        (
            None,
            None,
            {"https://a.com"},
            "",
            False,
        ),  # chỉ origin mà không có Origin: không xác minh được
        (
            None,
            "tok",
            {"https://a.com"},
            "tok",
            False,
        ),  # M-10: có danh sách origin thì bắt buộc Origin
    ],
)
def test_webchat_authorized_matrix(
    origin: str | None, token: str | None, origins: set[str], expected: str, ok: bool
) -> None:
    assert (
        guard.webchat_authorized(
            origin=origin,
            widget_token=token,
            allowed_origins=origins,
            expected_widget_token=expected,
        )
        is ok
    )


def test_guest_session_id_and_rate_key() -> None:
    tok = "a" * 20
    assert guard.guest_session_id(json.dumps({"token": tok}).encode()) == tok
    for raw in (b"", b"[]", b"{}", json.dumps({"token": "short"}).encode(), b"\xff\xfe"):
        assert guard.guest_session_id(raw) == guard.ANON_SESSION
    k1, k2 = guard.rate_key("sess", "1.1.1.1", tok), guard.rate_key("sess", "1.1.1.2", tok)
    assert k1 != k2 and len(k1) == len(k2) and "1.1.1.1" not in k1


@pytest.fixture
def omni(core: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Dịch vụ omnichannel trên frappe giả, đồng hồ chỉnh tay, cấu hình webchat đầy đủ."""
    fake_frappe.conf.update(
        {
            "webchat_widget_token": "wt-secret",
            "omni_webchat_allowed_origins": "https://shop.example.com",
        }
    )
    fake_frappe.local.request_ip = "9.9.9.9"
    mod = svc("omnichannel.services")
    gg = svc("omnichannel.services.guest_guard")
    gg.MEMORY.clear()
    clock = {"ms": 1_000_000}
    monkeypatch.setattr(gg, "_now_ms", lambda: clock["ms"])
    mod.clock = clock  # type: ignore[attr-defined]
    return mod


def _chat(token: str = "s" * 20, mid: str = "m1", text: str = "xin chào") -> bytes:
    return json.dumps({"token": token, "message_id": mid, "text": text}).encode()


_OK_HEADERS = {"Origin": "https://shop.example.com", "X-Vita-Widget-Token": "wt-secret"}


def test_webchat_webhook_happy_path_persists_once(omni: Any, fake_frappe: Any) -> None:
    out = omni.handle_webhook("webchat", _OK_HEADERS, _chat())
    assert out == {"received": 1, "created": 1, "duplicates": 0}
    assert omni.handle_webhook("webchat", _OK_HEADERS, _chat())["duplicates"] == 1


def test_webchat_without_any_guest_config_is_closed(omni: Any, fake_frappe: Any) -> None:
    fake_frappe.conf.clear()
    with pytest.raises(WebchatForbiddenError):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat())


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://shop.example.com"},
        {"Origin": "https://evil.example.com", "X-Vita-Widget-Token": "wt-secret"},
        {"Origin": "https://shop.example.com", "X-Vita-Widget-Token": "wrong"},
    ],
)
def test_webchat_rejects_missing_or_wrong_origin_and_token(
    omni: Any, headers: dict[str, str]
) -> None:
    with pytest.raises(WebchatForbiddenError):
        omni.handle_webhook("webchat", headers, _chat())


def test_webchat_rate_limit_burst_then_429_with_retry_after_then_recovers(
    omni: Any, fake_frappe: Any
) -> None:
    for i in range(10):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid=f"m{i}"))
    with pytest.raises(RateLimitedError) as err:
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="m-over"))
    assert err.value.retry_after >= 1 and RateLimitedError.http_status == 429
    omni.clock["ms"] += 2_000  # 30/phút = 1 token / 2 giây
    omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="m-after"))
    # trạng thái bucket nằm ở cache có hạn (Redis): có TTL
    assert fake_frappe.cache().ttls and all(t and t > 0 for t in fake_frappe.cache().ttls.values())


def test_webchat_rate_limit_is_per_ip_and_session(omni: Any, fake_frappe: Any) -> None:
    for i in range(10):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid=f"a{i}"))
    with pytest.raises(RateLimitedError):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="a-over"))
    omni.handle_webhook("webchat", _OK_HEADERS, _chat(token="t" * 20, mid="b0"))  # phiên khác
    fake_frappe.local.request_ip = "8.8.8.8"  # IP khác, cùng phiên
    omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="c0"))


def test_webchat_ip_wide_bucket_stops_session_rotation(omni: Any, fake_frappe: Any) -> None:
    """Đổi phiên liên tục để né giới hạn theo phiên vẫn bị chặn theo IP (burst 40)."""
    sent, blocked = 0, False
    for i in range(60):
        try:
            omni.handle_webhook("webchat", _OK_HEADERS, _chat(token=f"{i:020d}", mid=f"r{i}"))
            sent += 1
        except RateLimitedError:
            blocked = True
            break
    assert blocked and sent == guard.IP_BURST


def test_webchat_rate_limit_falls_back_to_memory_when_cache_breaks(
    omni: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise ConnectionError("redis down")

    monkeypatch.setattr(fake_frappe.cache(), "get_value", boom)
    monkeypatch.setattr(fake_frappe.cache(), "set_value", boom)
    for i in range(10):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid=f"f{i}"))
    with pytest.raises(RateLimitedError):
        omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="f-over"))
    omni.clock["ms"] += 10 * 60_000  # sau hạn TTL, trạng thái trong bộ nhớ hết hạn và nạp lại đầy
    omni.handle_webhook("webchat", _OK_HEADERS, _chat(mid="f-again"))


def test_oversize_payload_is_413_before_any_parsing(omni: Any) -> None:
    big = _chat(text="x" * 70_000)
    with pytest.raises(PayloadTooLargeError):
        omni.handle_webhook("webchat", _OK_HEADERS, big)
    with pytest.raises(PayloadTooLargeError):  # mọi kênh, kể cả khi chữ ký sai
        omni.handle_webhook("zalo", {}, big)


def test_webhook_api_413_and_429_status_and_retry_after_header(
    omni: Any, core: Any, fake_frappe: Any
) -> None:
    api = svc("omnichannel.api")
    body = _chat()
    fake_frappe.request = SimpleNamespace(
        headers=dict(_OK_HEADERS), get_data=lambda: body, content_length=len(body)
    )
    for i in range(10):
        fake_frappe.request.get_data = lambda i=i: _chat(mid=f"h{i}")
        api.webhook("webchat")
    fake_frappe.request.get_data = lambda: _chat(mid="h-over")
    with pytest.raises(fake_frappe.ValidationError):
        api.webhook("webchat")
    assert fake_frappe.local.response["http_status_code"] == 429
    assert fake_frappe.local.vita_retry_after >= 1
    # Content-Length khai báo quá lớn bị từ chối trước khi đọc body
    fake_frappe.request.content_length = 10 * 1024 * 1024
    with pytest.raises(fake_frappe.ValidationError):
        api.webhook("webchat")
    assert fake_frappe.local.response["http_status_code"] == 413


def test_after_request_adds_retry_after_only_for_429(fake_frappe: Any) -> None:
    rc = importlib.import_module("vita_erp.vita_core.request_context")
    try:
        fake_frappe.local.vita_retry_after = 7
        r429 = SimpleNamespace(headers={}, status_code=429)
        rc.after_request(response=r429)
        assert r429.headers["Retry-After"] == "7"
        r200 = SimpleNamespace(headers={}, status_code=200)
        rc.after_request(response=r200)
        assert "Retry-After" not in r200.headers
        fake_frappe.local.vita_retry_after = None
        r429b = SimpleNamespace(headers={}, status_code=429)
        rc.after_request(response=r429b)
        assert "Retry-After" not in r429b.headers
    finally:
        sys.modules.pop("vita_erp.vita_core.request_context", None)


# ============================================================================ 3. token Mini App
SECRET = "portal-signing-secret"
IDENT = za.ZaloIdentity("8800112233", "Khách A")


@pytest.fixture
def portal(fake_frappe: Any) -> Any:
    fake_frappe.conf.update({"portal_token_secret": SECRET})
    fake_frappe.local.request_ip = "7.7.7.7"
    return svc("portal_miniapp.services")


def _adapter(fake_frappe: Any, adapter: Any) -> None:
    fake_frappe.conf["vita_zalo_miniapp_auth_adapter"] = "x.factory"
    fake_frappe.attrs["x.factory"] = lambda **_k: adapter


def test_miniapp_token_requires_zalo_proof_raw_zalo_id_gets_nothing(
    portal: Any, fake_frappe: Any
) -> None:
    fake = za.FakeZaloAuthAdapter()
    _adapter(fake_frappe, fake)
    with pytest.raises(InvalidTokenError):
        portal.issue_miniapp_token()  # không token, không code
    assert fake.calls == []
    import inspect

    api = svc("portal_miniapp.api")
    params = inspect.signature(inspect.unwrap(api.miniapp_token)).parameters
    assert "zalo_id" not in params  # API không còn nhận zalo_id trần
    assert set(params) == {"zalo_access_token", "oauth_code", "code_verifier"}


def test_miniapp_token_issued_only_after_zalo_verified_with_audience_and_exp(
    portal: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _adapter(fake_frappe, za.FakeZaloAuthAdapter({"zalo-ok": IDENT}))
    monkeypatch.setattr(portal, "_now", lambda: 5_000)
    out = portal.issue_miniapp_token("zalo-ok")
    assert (
        out["audience"] == "miniapp_customer" and out["expires_in"] == za.TOKEN_TTL_SECONDS <= 900
    )
    claims = gw.verify_token(SECRET, out["token"], 5_001, "miniapp_customer")
    assert claims.subject == "zalo:8800112233" and claims.expires_at == 5_000 + za.TOKEN_TTL_SECONDS
    assert claims.audience == "miniapp_customer" and claims.scope == (gw.SCOPE_CUSTOMER,)
    with pytest.raises(InvalidTokenError):  # hết hạn
        gw.verify_token(SECRET, out["token"], 5_000 + za.TOKEN_TTL_SECONDS)
    with pytest.raises(InvalidTokenError):  # sai audience
        gw.verify_token(SECRET, out["token"], 5_001, "portal_staff")


def test_miniapp_token_rejected_when_zalo_rejects(portal: Any, fake_frappe: Any) -> None:
    _adapter(fake_frappe, za.FakeZaloAuthAdapter({"zalo-ok": IDENT}))
    for bad in ("zalo-forged", "8800112233", "zalo-ok "[:-1] + "x"):
        with pytest.raises(InvalidTokenError):
            portal.issue_miniapp_token(bad)


def test_miniapp_token_oauth_code_with_pkce(portal: Any, fake_frappe: Any) -> None:
    verifier = "v" * 43
    _adapter(fake_frappe, za.FakeZaloAuthAdapter(codes={("code-1", verifier): IDENT}))
    out = portal.issue_miniapp_token("", "code-1", verifier)
    assert gw.verify_token(SECRET, out["token"], portal._now() + 1).subject == "zalo:8800112233"
    with pytest.raises(InvalidTokenError):
        portal.issue_miniapp_token("", "code-1", "w" * 43)
    with pytest.raises(InvalidTokenError):  # verifier sai định dạng PKCE
        portal.issue_miniapp_token("", "code-1", "short")
    with pytest.raises(InvalidTokenError):  # code không có verifier
        portal.issue_miniapp_token("", "code-1", "")
    with pytest.raises(InvalidTokenError):  # trộn hai cách xác thực
        portal.issue_miniapp_token("zalo-ok", "code-1", verifier)


def test_miniapp_token_closed_without_adapter_or_signing_secret(
    portal: Any, fake_frappe: Any
) -> None:
    with pytest.raises(ZaloAuthUnavailableError):  # chưa cấu hình adapter: Null adapter đóng (503)
        portal.issue_miniapp_token("anything")
    assert ZaloAuthUnavailableError.http_status == 503
    fake = za.FakeZaloAuthAdapter({"zalo-ok": IDENT})
    _adapter(fake_frappe, fake)
    fake_frappe.conf.pop("portal_token_secret")
    with pytest.raises(InvalidTokenError):
        portal.issue_miniapp_token("zalo-ok")
    assert fake.calls == []  # không gọi Zalo khi chưa thể ký


def test_miniapp_token_endpoint_is_rate_limited_per_ip(portal: Any, fake_frappe: Any) -> None:
    _adapter(fake_frappe, za.FakeZaloAuthAdapter({"zalo-ok": IDENT}))
    for _ in range(30):
        portal.issue_miniapp_token("zalo-ok")
    from vita_erp.modules.portal_miniapp.domain.errors import RateLimitedError as PortalRate

    with pytest.raises(PortalRate):
        portal.issue_miniapp_token("zalo-ok")


def test_zalo_auth_exact_limits_and_constants() -> None:
    assert (za.ACCESS_TOKEN_MAX, za.OAUTH_CODE_MAX, za.TOKEN_TTL_SECONDS) == (2048, 512, 900)
    assert za.AUDIENCE == "miniapp_customer"
    t_ok, t_big = "t" * 2048, "t" * 2049
    verifier = "v" * 43
    c_ok, c_big = "c" * 512, "c" * 513
    adapter = za.FakeZaloAuthAdapter(
        {t_ok: IDENT, t_big: IDENT}, {(c_ok, verifier): IDENT, (c_big, verifier): IDENT}
    )
    assert za.authenticate(adapter, zalo_access_token=t_ok) == IDENT  # đúng biên: qua
    with pytest.raises(InvalidTokenError):
        za.authenticate(adapter, zalo_access_token=t_big)  # quá biên: chặn dù adapter chấp nhận
    assert za.authenticate(adapter, oauth_code=c_ok, code_verifier=verifier) == IDENT
    with pytest.raises(InvalidTokenError):
        za.authenticate(adapter, oauth_code=c_big, code_verifier=verifier)
    assert adapter.calls[-1] != ("code", c_big, verifier)


def test_zalo_auth_pkce_verifier_length_and_charset_boundaries() -> None:
    def codes_for(v: str) -> za.FakeZaloAuthAdapter:
        return za.FakeZaloAuthAdapter(codes={("c", v): IDENT})

    for good in ("a" * 43, "a" * 128, "Aa0-._~" * 7):
        assert za.authenticate(codes_for(good), oauth_code="c", code_verifier=good) == IDENT
    for bad in ("a" * 42, "a" * 129, "a" * 42 + "!", "a" * 42 + " "[:0] + "é", ""):
        with pytest.raises(InvalidTokenError):
            za.authenticate(codes_for(bad), oauth_code="c", code_verifier=bad)
    with pytest.raises(InvalidTokenError):  # chỉ verifier, không code
        za.authenticate(codes_for("a" * 43), code_verifier="a" * 43)
    with pytest.raises(InvalidTokenError):  # chỉ code, không verifier
        za.authenticate(codes_for("a" * 43), oauth_code="c")


def test_zalo_auth_mixed_methods_never_call_the_adapter() -> None:
    fake = za.FakeZaloAuthAdapter({"tok": IDENT}, {("c", "v" * 43): IDENT})
    for kw in (
        {"zalo_access_token": "tok", "oauth_code": "c"},
        {"zalo_access_token": "tok", "code_verifier": "v" * 43},
        {"zalo_access_token": "tok", "oauth_code": "c", "code_verifier": "v" * 43},
        {},
        {"zalo_access_token": "   "},
    ):
        with pytest.raises(InvalidTokenError):
            za.authenticate(fake, **kw)
    assert fake.calls == []
    assert za.authenticate(fake, zalo_access_token="  tok  ") == IDENT  # đã strip


def test_zalo_id_format_boundaries_and_subject() -> None:
    assert za.may_issue_token(za.ZaloIdentity("a" * 64)) is True
    assert za.may_issue_token(za.ZaloIdentity("a" * 65)) is False
    assert za.may_issue_token(za.ZaloIdentity("")) is False
    assert za.may_issue_token(za.ZaloIdentity("ab cd")) is False
    assert za.may_issue_token(za.ZaloIdentity("a-b_9")) is True
    assert za.may_issue_token(None) is False
    assert za.token_subject(IDENT) == "zalo:8800112233"
    fake = za.FakeZaloAuthAdapter({"t": za.ZaloIdentity("bad id!")})
    with pytest.raises(InvalidTokenError):  # adapter trả id sai định dạng: không cấp
        za.authenticate(fake, zalo_access_token="t")


def test_null_adapter_always_unavailable_never_identity() -> None:
    null = za.NullZaloAuthAdapter()
    with pytest.raises(ZaloAuthUnavailableError):
        null.verify_access_token("x")
    with pytest.raises(ZaloAuthUnavailableError):
        null.exchange_oauth_code("c", "v" * 43)
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(null, zalo_access_token="x")
    assert isinstance(null, za.ZaloMiniAppAuthAdapter)


def test_old_tokens_without_audience_are_rejected() -> None:
    import base64
    import hashlib
    import hmac

    body = {"sub": "zalo:1", "scp": [gw.SCOPE_CUSTOMER], "exp": 9_999_999_999, "knd": "portal"}
    payload = (
        base64.urlsafe_b64encode(json.dumps(body, sort_keys=True).encode()).rstrip(b"=").decode()
    )
    mac = (
        base64.urlsafe_b64encode(
            hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).digest()
        )
        .rstrip(b"=")
        .decode()
    )
    with pytest.raises(InvalidTokenError):
        gw.verify_token(SECRET, f"{payload}.{mac}", 1)


@given(
    zid=st.text(max_size=70),
    has_identity=st.booleans(),
)
def test_may_issue_token_only_for_verified_wellformed_identity(
    zid: str, has_identity: bool
) -> None:
    ident = za.ZaloIdentity(zid) if has_identity else None
    assert za.may_issue_token(ident) == (has_identity and za.ZALO_ID_RE.match(zid) is not None)


# ============================================================================ 4. check_conflicts
def _ev(
    fake: Any, name: str, *, org: str, vis: str, att: list[str], room: str = "", title: str = "t"
) -> None:
    fake.put("Vita Calendar Event", name, title=title, organizer=org, owner=org,
             starts_at=datetime(2026, 12, 20, 9, 0), ends_at=datetime(2026, 12, 20, 10, 0),
             visibility=vis, attendees_json=json.dumps(att), room=room, status="CONFIRMED",
             kind="MEETING", recurrence="NONE", recur_until=None, remind_minutes=15)  # fmt: skip


def _ask(c: Any, att: list[str], room: str = "R1") -> list[dict[str, Any]]:
    return c.check_conflicts("2026-12-20T09:30:00", "2026-12-20T10:30:00", att, room)  # type: ignore[no-any-return]


def test_check_conflicts_masks_private_events_from_outsiders(core: Any, fake_frappe: Any) -> None:
    grant(core, "mod_collab", "read", S.OWN_ONLY)
    _ev(
        fake_frappe,
        "EV-SECRET",
        org="boss@x",
        vis="PRIVATE",
        att=["bob@x"],
        room="R1",
        title="Sa thải anh Nam",
    )
    out = _ask(svc("collab.services.collab_service"), ["bob@x"])
    assert out, "vẫn phải báo bận để không đặt trùng"
    for c in out:
        assert c["event_id"] is None and c["other_id"] is None
        assert c["status"] == "BUSY" and c["is_private"] is True
        assert c["start"].startswith("2026-12-20T09:00") and c["end"].startswith("2026-12-20T10:00")
    dumped = json.dumps(out, ensure_ascii=False)
    for secret in ("EV-SECRET", "Sa thải", "boss@x"):
        assert secret not in dumped


def test_check_conflicts_shows_details_to_organizer_and_invitees(
    core: Any, fake_frappe: Any
) -> None:
    grant(core, "mod_collab", "read", S.OWN_ONLY)
    _ev(fake_frappe, "EV-1", org="boss@x", vis="PRIVATE", att=["me@x"], room="R1")
    out = _ask(svc("collab.services.collab_service"), ["me@x"], room="R1")
    assert out and all(
        c["event_id"] == "EV-1" and c["is_private"] is True and c["status"] == "CONFLICT"
        for c in out
    )
    fake_frappe.session.user = "boss@x"
    core.state["user"] = rbac.User("boss@x", frozenset({"P"}))
    assert all(
        c["event_id"] == "EV-1" for c in _ask(svc("collab.services.collab_service"), [], room="R1")
    )


def test_check_conflicts_public_events_keep_their_id(core: Any, fake_frappe: Any) -> None:
    grant(core, "mod_collab", "read", S.OWN_ONLY)
    _ev(fake_frappe, "EV-PUB", org="boss@x", vis="PUBLIC", att=[], room="R1")
    out = _ask(svc("collab.services.collab_service"), [])
    assert [c["other_id"] for c in out] == ["EV-PUB"] and out[0]["is_private"] is False


def test_create_event_conflicts_are_masked_too(core: Any, fake_frappe: Any) -> None:
    grant(core, "mod_collab", "read", S.OWN_ONLY)
    grant(core, "mod_collab", "create", S.OWN_ONLY)
    _ev(fake_frappe, "EV-SECRET", org="boss@x", vis="PRIVATE", att=[], room="R1", title="Bí mật")
    res = svc("collab.services.collab_service").create_event(
        "Họp", "2026-12-20T09:30:00", "2026-12-20T10:30:00", room="R1"
    )
    assert res["created"] is False
    assert "EV-SECRET" not in json.dumps(res) and "Bí mật" not in json.dumps(res)


def _meeting(fake: Any, parts: dict[str, str]) -> None:
    fake.put("Vita Meeting", "M-1", title="Họp", organizer="boss@x", owner="boss@x", department="D1",
             branch=None, starts_at=datetime(2026, 12, 21, 9), ends_at=datetime(2026, 12, 21, 10),
             room="", status="DRAFT", participants_json=json.dumps(parts), agenda_json="[]",
             minutes="", action_items_json=json.dumps({"items": [], "created": {}}))  # fmt: skip


def test_meeting_record_never_treats_invitee_as_owner(core: Any, fake_frappe: Any) -> None:
    _meeting(fake_frappe, {"me@x": "ATTENDEE"})
    collab = svc("collab.services.collab_service")
    rec = collab._meeting_record(fake_frappe.get_doc("Vita Meeting", "M-1"))
    assert rec.owner == "boss@x"


def test_meeting_read_invitee_ok_outsider_denied_by_scope(core: Any, fake_frappe: Any) -> None:
    _meeting(fake_frappe, {"me@x": "ATTENDEE"})
    grant(core, "mod_collab", "read", S.OWN_ONLY)
    collab = svc("collab.services.collab_service")
    assert collab.simulate_finalize("M-1", "", []) == {
        "would_create": []
    }  # người được mời đọc được
    fake_frappe.row("Vita Meeting", "M-1")["participants_json"] = json.dumps({"x@x": "ATTENDEE"})
    with pytest.raises(PermissionDeniedError):  # không được mời + OWN_ONLY: ngoài scope
        collab.simulate_finalize("M-1", "", [])


def test_finalize_needs_chair_or_secretary_and_attendee_is_not_owner(
    core: Any, fake_frappe: Any
) -> None:
    grant(core, "mod_collab", "write", S.OWN_ONLY)
    collab = svc("collab.services.collab_service")
    _meeting(fake_frappe, {"me@x": "ATTENDEE"})
    with pytest.raises(PermissionDeniedError):
        collab.finalize_minutes("M-1", "bb", [])
    _meeting(fake_frappe, {"me@x": "SECRETARY"})
    assert collab.finalize_minutes("M-1", "bb", [])["name"] == "M-1"


# ============================================================================ 5. post_note / comment
def _deal(fake: Any, owner: str = "me@x", dept: str = "D1") -> None:
    fake.put("Vita Deal", "DL-1", title="Deal", customer="C", owner=owner, department=dept, branch=None,
             is_deleted=0)  # fmt: skip


def test_comment_is_a_known_action_and_read_alone_does_not_imply_it() -> None:
    assert "comment" in rbac.ACTIONS and len(rbac.ACTIONS) == 15
    low = rbac.User("a", frozenset({"low"}), frozenset({"D1"}))
    high = rbac.User("b", frozenset({"high"}), frozenset({"D1"}))
    matrix: rbac.Matrix = {
        "low": (rbac.Grant("mod_crm", "read", frozenset({S.COMPANY_ALL})),
                rbac.Grant("mod_crm", "comment", frozenset({S.OWN_ONLY}))),
        "high": (rbac.Grant("mod_crm", "comment", frozenset({S.DEPARTMENT})),),
    }  # fmt: skip
    mods = {"mod_crm": True}
    rec = rbac.Record(owner="other", department="D1")
    assert rbac.decide(low, matrix, mods, "mod_crm", "read", rec).allowed
    assert rbac.decide(low, matrix, mods, "mod_crm", "comment", rec).reason == "OUT_OF_SCOPE"
    assert rbac.decide(low, matrix, mods, "mod_crm", "comment", rbac.Record(owner="a")).allowed
    assert rbac.decide(high, matrix, mods, "mod_crm", "comment", rec).allowed
    assert rbac.decide(high, matrix, mods, "mod_crm", "read", rec).reason == "NO_PERMISSION"
    assert (
        rbac.decide(low, matrix, {"mod_crm": False}, "mod_crm", "comment").reason
        == "ERR_MODULE_DISABLED"
    )


def test_post_note_with_read_only_is_403_and_writes_nothing(
    core: Any, shell: Any, fake_frappe: Any
) -> None:
    _deal(fake_frappe)
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    with pytest.raises(PermissionDeniedError):
        shell.post_note("Vita Deal", "DL-1", "xin chào")
    assert not fake_frappe.store.get("Comment")
    assert fake_frappe.local.response["http_status_code"] == 403


def test_post_note_with_comment_grant_in_scope_works(
    core: Any, shell: Any, fake_frappe: Any
) -> None:
    _deal(fake_frappe)
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    grant(core, "mod_crm", "comment", S.OWN_ONLY)
    out = shell.post_note("Vita Deal", "DL-1", "ghi chú hợp lệ")
    assert out["content"] == "ghi chú hợp lệ" and out["mine"] is True
    assert len(fake_frappe.store["Comment"]) == 1


def test_post_note_parent_outside_data_scope_is_denied(
    core: Any, shell: Any, fake_frappe: Any
) -> None:
    _deal(fake_frappe, owner="far@x", dept="D9")
    grant(core, "mod_crm", "read", S.COMPANY_ALL)
    grant(core, "mod_crm", "comment", S.OWN_ONLY)  # được comment nhưng chỉ trên bản ghi của mình
    with pytest.raises(PermissionDeniedError):
        shell.post_note("Vita Deal", "DL-1", "lén")
    grant(core, "mod_crm", "comment", S.COMPANY_ALL)
    assert shell.post_note("Vita Deal", "DL-1", "được rồi")["content"] == "được rồi"


def test_comment_grant_without_read_still_cannot_post(
    core: Any, shell: Any, fake_frappe: Any
) -> None:
    _deal(fake_frappe)
    grant(core, "mod_crm", "comment", S.COMPANY_ALL)
    with pytest.raises(PermissionDeniedError):
        shell.post_note("Vita Deal", "DL-1", "x")


def test_edit_and_delete_note_also_need_comment(core: Any, shell: Any, fake_frappe: Any) -> None:
    _deal(fake_frappe)
    grant(core, "mod_crm", "read", S.OWN_ONLY)
    grant(core, "mod_crm", "comment", S.OWN_ONLY)
    name = shell.post_note("Vita Deal", "DL-1", "gốc")["name"]
    fake_frappe.store["Comment"][name].update(comment_type="Comment", owner="me@x",
                                              reference_doctype="Vita Deal", reference_name="DL-1")  # fmt: skip
    core.state["matrix"]["P"] = tuple(g for g in core.state["matrix"]["P"] if g.action != "comment")
    with pytest.raises(PermissionDeniedError):
        shell.edit_note(name, "sửa")
    with pytest.raises(PermissionDeniedError):
        shell.delete_note(name)
    assert fake_frappe.store["Comment"][name]["content"] == "gốc"


def test_projects_comment_apis_need_comment_action(core: Any, fake_frappe: Any) -> None:
    fake_frappe.put("Vita Work Item", "WI-1", title="t", owner="me@x", assignee="me@x", department="D1",
                    branch=None, status="Open")  # fmt: skip
    grant(core, "mod_projects", "read", S.OWN_ONLY)
    ts = svc("projects.services.task_service")
    with pytest.raises(PermissionDeniedError):
        ts.add_comment("WI-1", "bình luận")
    with pytest.raises(PermissionDeniedError):
        ts.edit_comment("C-1", "sửa")
    with pytest.raises(PermissionDeniedError):
        ts.delete_comment("C-1")
    assert not fake_frappe.store.get("Comment")


def _work_item(fake_frappe: Any, name: str, **over: Any) -> Any:
    vals: dict[str, Any] = dict(title="t", owner="admin@x", assigned_by="admin@x", assignee="", co_workers_json="[]",
                                watchers_json="[]", department="D1", branch=None, status="Open", project=None)  # fmt: skip
    vals.update(over)
    fake_frappe.put("Vita Work Item", name, **vals)
    return fake_frappe.get_doc("Vita Work Item", name)


@pytest.mark.parametrize(
    "over", [{"assignee": "me@x"}, {"assigned_by": "me@x"}, {"co_workers_json": '["me@x"]'}]
)
def test_project_move_scope_covers_assigner_assignee_and_coworker(
    core: Any, fake_frappe: Any, over: dict[str, Any]
) -> None:
    """OWN_ONLY: người giao/nhận/hỗ trợ việc không phải `owner` bản ghi vẫn qua kiểm quyền ghi (move_item)."""
    grant(core, "mod_projects", "write", S.OWN_ONLY)
    ps = svc("projects.services.project_service")
    doc = _work_item(fake_frappe, "WI-9", **over)
    ps.check("mod_projects", "write", ps._record(doc))  # không ném


def test_project_move_scope_denies_unrelated_user(core: Any, fake_frappe: Any) -> None:
    grant(core, "mod_projects", "write", S.OWN_ONLY)
    ps = svc("projects.services.project_service")
    doc = _work_item(fake_frappe, "WI-10", assignee="other@x", co_workers_json='["x@x"]')
    with pytest.raises(PermissionDeniedError):
        ps.check("mod_projects", "write", ps._record(doc))


# ---------------------------------------------------------------------------- vá ma trận khi thêm `comment`
def _pr(pos: str, mod: str, act: str, scopes: str) -> ma.PositionRow:
    return ma.PositionRow(pos, mod, act, scopes)


def test_plan_comment_backfill_grants_only_where_write_exists() -> None:
    rows = [
        _pr("A", "mod_crm", "read", "COMPANY_ALL"),  # chỉ read: không cấp
        _pr("B", "mod_crm", "write", "OWN_ONLY,DEPARTMENT"),
        _pr("B", "mod_crm", "read", "OWN_ONLY"),
        _pr("C", "mod_crm", "write", "OWN_ONLY"),
        _pr("C", "mod_crm", "comment", "OWN_ONLY"),  # đã có: giữ nguyên
        _pr("D", "mod_sales", "write", " DEPARTMENT , OWN_ONLY "),
    ]
    plan = ma.plan_comment_backfill(rows)
    assert plan == (
        _pr("B", "mod_crm", "comment", "DEPARTMENT,OWN_ONLY"),
        _pr("D", "mod_sales", "comment", "DEPARTMENT,OWN_ONLY"),
    )
    assert ma.plan_comment_backfill([*rows, *plan]) == ()  # idempotent
    assert ma.plan_comment_backfill([_pr("E", "mod_crm", "write", "")]) == ()  # phạm vi rỗng: bỏ


def test_matrix_validation_accepts_comment_and_rejects_unknown_action() -> None:
    ok = ma.validate_grants(
        json.dumps([{"module": "mod_crm", "action": "comment", "scopes": ["OWN_ONLY"]}])
    )
    assert ok[0].action == "comment"
    with pytest.raises(Exception, match="known action"):
        ma.validate_grants(
            json.dumps([{"module": "mod_crm", "action": "comments", "scopes": ["OWN_ONLY"]}])
        )


def test_default_keeper_template_includes_comment_with_same_scope_as_write() -> None:
    from vita_erp.vita_core import default_matrix

    rows = default_matrix.warehouse_keeper()
    by = {(r["module"], r["action"]): set(r["scopes"]) for r in rows}
    for (mod, act), scopes in by.items():
        if act == "write" and mod in ("mod_inventory", "mod_inventory_ops"):
            assert by[(mod, "comment")] == scopes


# ---------------------------------------------------------------------------- domain: conflict_view
def _dt(h: int) -> datetime:
    return datetime(2026, 12, 20, h)


@given(
    viewer=st.sampled_from(["org", "att", "out"]),
    private=st.booleans(),
)
def test_conflict_view_leaks_nothing_unless_participant_or_public(
    viewer: str, private: bool
) -> None:
    ev = cal.Event("EV-X", "Tiêu đề kín", "org", _dt(9), _dt(10),
                   cal.Visibility.PRIVATE if private else cal.Visibility.PUBLIC, frozenset({"att"}), "R1")  # fmt: skip
    conflict = cal.Conflict("room", "R1", "EV-X")
    v = cal.conflict_view(conflict, ev, viewer)
    if private and viewer == "out":
        assert v["event_id"] is None and v["other_id"] is None and v["status"] == "BUSY"
        assert "Tiêu đề kín" not in json.dumps(v, ensure_ascii=False) and "org" not in json.dumps(v)
    else:
        assert v["event_id"] == "EV-X" and v["other_id"] == "EV-X"
    assert v["start"] == _dt(9).isoformat() and v["end"] == _dt(10).isoformat()
    assert cal.conflict_views([conflict], [], "out") == []  # id lạ không gây KeyError
    _ = timedelta
