"""redact() cứng hơn, X-Request-ID, metrics, canary, health/metrics endpoint (frappe giả)."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.vita_core import canary, metrics
from vita_erp.vita_core.observability import (
    REDACTED,
    JsonFormatter,
    aggregate_health,
    redact,
    sanitize_request_id,
    set_request_id,
)

# ---------------- redact: ví dụ cụ thể ----------------


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("password=hunter2", "hunter2"),
        ("PASSWD: hunter2", "hunter2"),
        ('{"password":"hun ter2"}', "hun ter2"),
        ("{'token': 'abc.def'}", "abc.def"),
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ("authorization=Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("Cookie: sid=abc123; theme=dark", "abc123"),
        ("Set-Cookie: sid=abc123; Path=/; HttpOnly", "abc123"),
        ("GET /x?api_key=k-123&a=1", "k-123"),
        ("apikey: k-123", "k-123"),
        ("API-KEY = k-123", "k-123"),
        ("secret=s3cr3t!", "s3cr3t!"),
        ("csrf_token=zzz999", "zzz999"),
        ("X-CSRF-Token: zzz999", "zzz999"),
        ("session id: q-77", "q-77"),
        ("session_id=q-77", "q-77"),
        ('db_password = "a b c"', "a b c"),
        ('password="unterminated', "unterminated"),
        ("token: Bearer abc", "abc"),
    ],
)
def test_free_text_secret_is_masked(text: str, secret: str) -> None:
    out = redact(text)
    assert secret not in out and REDACTED in out


def test_non_sensitive_text_keeps_shape() -> None:
    assert redact("không có gì nhạy cảm, n=5") == "không có gì nhạy cảm, n=5"
    assert redact('{"cookie": "a=1; b=2", "other": 1}') == f'{{"cookie": "{REDACTED}", "other": 1}}'
    assert redact("password=a&x=1") == f"password={REDACTED}&x=1"


def test_header_line_does_not_swallow_next_line() -> None:
    out = redact("Cookie: a=1; b=2\nstatus=ok")
    assert out == f"Cookie: {REDACTED}\nstatus=ok"


def test_redact_is_idempotent_and_does_not_leave_brackets() -> None:
    once = redact("Authorization: Bearer abc")
    assert once == f"Authorization: {REDACTED}" and redact(once) == once
    assert redact('db_password = "a b c"') == f'db_password = "{REDACTED}"'


def test_nested_structures_and_keys() -> None:
    data = {
        "Cookie": "a=1",
        "Set-Cookie": "b=2",
        "SessionId": "q",
        "sid": "q",
        "X-CSRF-Token": "z",
        "api-key": "k",
        "ok": "fine",
        "n": [{"secret": 1}, "password=x", ("token=t",)],
        "msg": "call with Authorization: Bearer zzz",
        "set": {"password=p"},
        "raw": b"password=bytes1",
    }
    out = redact(data)
    dump = json.dumps(out)
    for leaked in ("a=1", "b=2", "zzz", "password=x", "token=t", "=p", "bytes1"):
        assert leaked not in dump
    assert out["ok"] == "fine"
    assert out["Cookie"] == out["Set-Cookie"] == out["SessionId"] == out["sid"] == REDACTED


_KEYS = [
    "password",
    "passwd",
    "token",
    "api_key",
    "apikey",
    "secret",
    "authorization",
    "cookie",
    "csrf",
    "session id",
    "session_id",
    "Password",
    "TOKEN",
    "Api-Key",
    "X-CSRF-Token",
    "db_password",
]
_SECRET = st.text(
    alphabet=st.characters(min_codepoint=48, max_codepoint=122, categories=("Ll", "Lu", "Nd")),
    min_size=6,
    max_size=24,
).map(lambda s: "zq" + s)


@given(
    key=st.sampled_from(_KEYS),
    secret=_SECRET,
    fmt=st.sampled_from(
        ["{k}={v}", "{k}: {v}", '"{k}":"{v}"', "'{k}': '{v}'", '{k} = "{v}"', "?{k}={v}&x=1"]
    ),
    prefix=st.sampled_from(["", "login failed ", "req: "]),
)
def test_no_secret_survives_free_text(key: str, secret: str, fmt: str, prefix: str) -> None:
    text = prefix + fmt.format(k=key, v=secret)
    assert secret not in redact(text)
    assert secret not in redact({"msg": text, "nested": [text, {"deep": text}]}).__repr__()


@given(secret=_SECRET)
def test_no_secret_survives_headers_and_dict_keys(secret: str) -> None:
    for text in (
        f"Authorization: Bearer {secret}",
        f"Authorization: Basic {secret}",
        f"Cookie: a={secret}; b=2",
        f"Set-Cookie: sid={secret}; Path=/",
    ):
        assert secret not in redact(text)
    for key in ("Authorization", "cookie", "Set-Cookie", "session_id", "csrf", "password"):
        assert secret not in repr(redact({"x": {key: secret, "l": [{key: [secret]}]}}))


# ---------------- X-Request-ID ----------------


@pytest.mark.parametrize(
    "good", ["abc", "A1-b2_c3.d4", "x" * 64, "123e4567-e89b-12d3-a456-426614174000"]
)
def test_request_id_kept_when_valid(good: str) -> None:
    assert sanitize_request_id(good) == good


@pytest.mark.parametrize(
    "bad", ["", "x" * 65, "a b", "a\nb", "a\r\nX-Evil: 1", "a/b", "tiếng việt", "ok\n", None]
)
def test_request_id_replaced_when_invalid(bad: str | None) -> None:
    out = sanitize_request_id(bad)
    assert out != bad and len(out) == 36 and out.count("-") == 4


@given(st.text(max_size=100))
def test_sanitized_request_id_is_always_safe(raw: str) -> None:
    out = sanitize_request_id(raw)
    assert 1 <= len(out) <= 64 and all(c.isascii() and (c.isalnum() or c in "._-") for c in out)


def test_formatter_uses_context_request_id_and_extra_wins() -> None:
    rec = logging.LogRecord("vita", logging.INFO, "f", 1, "login password=abc", (), None)
    set_request_id("ctx-1")
    try:
        assert json.loads(JsonFormatter().format(rec))["request_id"] == "ctx-1"
        rec.request_id = "extra-2"
        data = json.loads(JsonFormatter().format(rec))
        assert data["request_id"] == "extra-2" and "abc" not in data["msg"]
    finally:
        set_request_id(None)
    rec2 = logging.LogRecord("vita", logging.INFO, "f", 1, "x", (), None)
    assert json.loads(JsonFormatter().format(rec2))["request_id"] is None


def test_aggregate_health_canary_is_additive() -> None:
    assert "canary" not in aggregate_health({"db": True}, [])
    out = aggregate_health({"db": True}, ["mod_core"], {"percent": 10})
    assert out["canary"] == {"percent": 10} and out["status"] == "ok"


# ---------------- metrics thuần ----------------


def test_status_class() -> None:
    assert [metrics.status_class(s) for s in (200, 204, 301, 404, 499, 500, 503, 100)] == [
        "2xx",
        "2xx",
        "other",
        "4xx",
        "4xx",
        "5xx",
        "5xx",
        "other",
    ]


def test_percentile_nearest_rank() -> None:
    vals = [float(i) for i in range(1, 101)]
    assert metrics.percentile(vals, 50) == 50.0
    assert metrics.percentile(vals, 95) == 95.0
    assert metrics.percentile(vals, 100) == 100.0
    assert metrics.percentile([7.0], 95) == 7.0
    assert metrics.percentile([], 50) is None


def test_aggregate_counts_and_latency() -> None:
    samples = [metrics.Sample(0, 200, 10), metrics.Sample(0, 404, 20), metrics.Sample(0, 500, 30)]
    out = metrics.aggregate(samples)
    assert out["requests"] == {"total": 3, "2xx": 1, "4xx": 1, "5xx": 1, "other": 0}
    assert out["latency_ms"] == {"p50": 20, "p95": 30}
    empty = metrics.aggregate([])
    assert empty["requests"]["total"] == 0 and empty["latency_ms"] == {"p50": None, "p95": None}


@given(st.lists(st.tuples(st.integers(100, 599), st.floats(0, 1e6, allow_nan=False)), max_size=200))
def test_aggregate_invariants(rows: list[tuple[int, float]]) -> None:
    samples = [metrics.Sample(0, s, ms) for s, ms in rows]
    out = metrics.aggregate(samples)
    r = out["requests"]
    assert r["total"] == len(rows) == r["2xx"] + r["4xx"] + r["5xx"] + r["other"]
    if rows:
        p50, p95 = out["latency_ms"]["p50"], out["latency_ms"]["p95"]
        assert 0 <= p50 <= p95 <= max(ms for _, ms in rows) + 1e-3


def test_rolling_window_is_bounded_and_ages_out() -> None:
    w = metrics.RollingWindow(max_samples=3, window_seconds=10)
    for i in range(10):
        w.record(200, 1.0, ts=100.0 + i)
    assert len(w) == 3  # giới hạn số mẫu
    assert [s.ts for s in w.snapshot(now=109.0)] == [107.0, 108.0, 109.0]
    assert [s.ts for s in w.snapshot(now=118.5)] == [109.0]
    assert w.snapshot(now=200.0) == []  # quá tuổi cửa sổ
    with pytest.raises(ValueError):
        metrics.RollingWindow(max_samples=0)


@given(st.integers(1, 50), st.integers(0, 200))
def test_rolling_window_never_exceeds_max(max_samples: int, n: int) -> None:
    w = metrics.RollingWindow(max_samples=max_samples, window_seconds=1e9)
    for i in range(n):
        w.record(200, 1.0, ts=float(i))
    assert len(w) == min(n, max_samples)


def test_token_matches_empty_expected_denies() -> None:
    assert metrics.token_matches("abc", "abc") is True
    assert metrics.token_matches("abd", "abc") is False
    assert metrics.token_matches("", "") is False
    assert metrics.token_matches("abc", "") is False
    assert metrics.token_matches("abc", None) is False
    assert metrics.token_matches(None, "abc") is False
    assert metrics.token_matches("tiếng", "tiếng") is True


@given(st.text(max_size=30), st.text(max_size=30))
def test_token_matches_equals_equality_when_nonempty(a: str, b: str) -> None:
    assert metrics.token_matches(a, b) == (bool(a) and bool(b) and a == b)


# ---------------- canary thuần ----------------


def test_canary_extremes() -> None:
    users = [f"u{i}@x" for i in range(200)]
    assert not any(canary.in_canary(u, 0) for u in users)
    assert all(canary.in_canary(u, 100) for u in users)
    assert all(0 <= canary.bucket(u) <= 99 for u in users)
    assert canary.bucket("a@x") == canary.bucket("a@x")
    salted = {canary.bucket(f"u{i}", "other") != canary.bucket(f"u{i}", "vita") for i in range(50)}
    assert True in salted  # đổi salt làm đổi băng


@given(st.text(max_size=30), st.integers(0, 100), st.integers(0, 100))
def test_canary_monotone_in_percent(user: str, p1: int, p2: int) -> None:
    lo, hi = sorted((p1, p2))
    if canary.in_canary(user, lo):
        assert canary.in_canary(user, hi)


@given(st.text(max_size=30), st.integers(0, 100))
def test_canary_bucket_rule(user: str, p: int) -> None:
    assert canary.in_canary(user, p) == (canary.bucket(user) < p)


def test_canary_roughly_uniform() -> None:
    n = 5000
    users = [f"user{i}@novamed.vn" for i in range(n)]
    for pct in (10, 25, 50, 90):
        share = sum(canary.in_canary(u, pct) for u in users) / n
        assert abs(share - pct / 100) < 0.04  # ~6 sigma cho n=5000
    counts = [0] * 100
    for u in users:
        counts[canary.bucket(u)] += 1
    assert max(counts) < 100 and min(counts) > 20  # kỳ vọng 50/băng


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        (None, 100),
        ("", 100),
        ("abc", 100),
        (True, 100),
        (-1, 100),
        (101, 100),
        (50.5, 100),
        ("-5", 100),
        ([], 100),
        (0, 0),
        ("0", 0),
        (" 25 ", 25),
        (25, 25),
        (25.0, 25),
        ("100", 100),
        ("٣٠", 100),  # chữ số không phải ASCII
    ],
)
def test_parse_percent_invalid_falls_back_to_100(raw: Any, want: int) -> None:
    assert canary.parse_percent(raw) == want


def test_describe_and_payload() -> None:
    assert canary.describe(None) == {"percent": 100, "valid": True, "gating": False}
    assert canary.describe("abc") == {"percent": 100, "valid": False, "gating": False}
    assert canary.describe("10") == {"percent": 10, "valid": True, "gating": True}
    p = canary.canary_payload("u@x", "0")
    assert p == {"percent": 0, "in_canary": False}
    assert canary.canary_payload("u@x", None) == {"percent": 100, "in_canary": True}


# ---------------- request_context + endpoint (frappe giả) ----------------


class _Resp:
    def __init__(self, status: int) -> None:
        self.status_code = status
        self.headers: dict[str, str] = {}


def test_request_context_hooks(fake_frappe: Any) -> None:
    from vita_erp.vita_core import request_context as rc

    fake_frappe.headers["X-Request-ID"] = "client-id-1"
    rc.before_request()
    assert fake_frappe.local.vita_request_id == "client-id-1"
    resp = _Resp(503)
    rc.after_request(response=resp, request=None)
    assert resp.headers["X-Request-ID"] == "client-id-1"
    assert (
        len(rc.WINDOW) == 1 and rc.WINDOW.snapshot(now=__import__("time").time())[0].status == 503
    )

    fake_frappe.headers["X-Request-ID"] = "bad id\r\nX: y"
    rc.before_request()
    assert fake_frappe.local.vita_request_id != "bad id\r\nX: y"
    assert len(fake_frappe.local.vita_request_id) == 36
    r2 = _Resp(200)
    rc.after_request(response=r2)
    assert r2.headers["X-Request-ID"] == fake_frappe.local.vita_request_id


def test_request_context_never_raises(fake_frappe: Any) -> None:
    from vita_erp.vita_core import request_context as rc

    rc.after_request(response=object())  # không có headers: bị nuốt
    rc.after_request(response=None)
    rc.before_request()


def _enable_all(fake: Any) -> None:
    fake.put("Vita Module Config", "c-inv", module_id="mod_inventory", enabled=1)


def test_metrics_endpoint_auth(fake_frappe: Any) -> None:
    from vita_erp.vita_core import frappe_api as api
    from vita_erp.vita_core import request_context as rc

    rc.WINDOW.record(200, 12.0, ts=__import__("time").time())
    rc.WINDOW.record(500, 40.0, ts=__import__("time").time())
    # Guest không token, token cấu hình rỗng -> từ chối
    fake_frappe.session.user = "Guest"
    fake_frappe.roles = ["Guest"]
    fake_frappe.headers["X-Vita-Metrics-Token"] = ""
    with pytest.raises(fake_frappe.PermissionError):
        api.metrics()
    assert fake_frappe.local.response["http_status_code"] == 403
    # Token rỗng khớp token rỗng vẫn từ chối
    fake_frappe.conf["vita_metrics_token"] = ""
    with pytest.raises(fake_frappe.PermissionError):
        api.metrics()
    # Token sai
    fake_frappe.conf["vita_metrics_token"] = "s3cret-token"  # noqa: S105
    fake_frappe.headers["X-Vita-Metrics-Token"] = "wrong"
    with pytest.raises(fake_frappe.PermissionError):
        api.metrics()
    # Token đúng
    fake_frappe.headers["X-Vita-Metrics-Token"] = "s3cret-token"
    out = api.metrics()
    assert out["requests"]["total"] >= 2 and out["requests"]["5xx"] >= 1
    assert "mod_core" in out["active_modules"] and out["scope"] == "worker"
    # System Manager đăng nhập, không cần token
    fake_frappe.conf["vita_metrics_token"] = ""
    fake_frappe.session.user = "admin@x"
    fake_frappe.roles = ["System Manager"]
    fake_frappe.headers.clear()
    assert api.metrics()["requests"]["total"] >= 2
    # User thường (không System Manager) không token -> từ chối
    fake_frappe.roles = ["Sales User"]
    with pytest.raises(fake_frappe.PermissionError):
        api.metrics()


def test_health_reports_registry_and_canary(fake_frappe: Any) -> None:
    from vita_erp.vita_core import frappe_api as api

    fake_frappe.session.user = "admin@x"
    out = api.health()
    assert out["status"] == "ok" and out["checks"]["module_registry"] is True
    assert out["canary"] == {"percent": 100, "valid": True, "gating": False}
    fake_frappe.conf["vita_canary_percent"] = "20"
    assert api.health()["canary"]["gating"] is True
    fake_frappe.conf["vita_canary_percent"] = "oops"
    bad = api.health()
    assert bad["canary"]["valid"] is False and bad["canary"]["percent"] == 100
    assert bad["status"] == "ok"  # cấu hình canary sai chỉ cảnh báo
    fake_frappe.session.user = "Guest"
    assert api.health() == {"status": "ok"}


def test_bootstrap_has_additive_canary(fake_frappe: Any) -> None:
    from vita_erp.vita_core import frappe_api as api

    fake_frappe.session.user = "u1@x"
    base = api.bootstrap()
    assert base["canary"] == {"percent": 100, "in_canary": True}
    assert {"modules", "permissions", "request_id", "user", "position", "settings"} <= base.keys()
    fake_frappe.conf["vita_canary_percent"] = "0"
    assert api.bootstrap()["canary"] == {"percent": 0, "in_canary": False}
    fake_frappe.conf["vita_canary_percent"] = "garbage"
    assert api.bootstrap()["canary"] == {"percent": 100, "in_canary": True}


def test_hooks_register_request_hooks_and_routes() -> None:
    from vita_erp import hooks

    assert hooks.before_request == ["vita_erp.vita_core.request_context.before_request"]
    assert hooks.after_request == ["vita_erp.vita_core.request_context.after_request"]
    rules = {r["from_route"]: r["to_route"] for r in hooks.website_route_rules}
    assert rules["/api/vita/health"] == "api/method/vita_erp.vita_core.frappe_api.health"
    assert rules["/api/vita/metrics"] == "api/method/vita_erp.vita_core.frappe_api.metrics"
    assert rules["/vita/<path:app_path>"] == "vita"
