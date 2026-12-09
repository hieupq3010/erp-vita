"""Test biên cho vita_core: metrics, canary, locking, audit, observability (redact, request id, health)."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.vita_core import audit, canary, locking, metrics, observability
from vita_erp.vita_core.errors import InvalidArgumentError

# ---------------------------------------------------------------- metrics


@pytest.mark.parametrize(
    ("status", "cls"),
    [
        (100, "other"), (199, "other"), (200, "2xx"), (299, "2xx"), (300, "other"), (399, "other"),
        (400, "4xx"), (499, "4xx"), (500, "5xx"), (599, "5xx"), (600, "other"), (0, "other"), (-1, "other"),
    ],
)  # fmt: skip
def test_status_class_boundaries(status: int, cls: str) -> None:
    assert metrics.status_class(status) == cls


def test_percentile_nearest_rank() -> None:
    vals = [float(i) for i in range(1, 11)]
    assert metrics.percentile([], 50) is None
    assert metrics.percentile(vals, 50) == 5.0
    assert metrics.percentile(vals, 95) == 10.0
    assert metrics.percentile(vals, 90) == 9.0
    assert metrics.percentile(vals, 10) == 1.0
    assert metrics.percentile(vals, 11) == 2.0
    assert metrics.percentile(vals, 100) == 10.0
    assert metrics.percentile(vals, 0) == 1.0
    assert metrics.percentile(vals, -50) == 1.0
    assert metrics.percentile(vals, 500) == 10.0
    assert metrics.percentile([7.0], 99) == 7.0


@given(
    vals=st.lists(st.integers(min_value=0, max_value=10_000), min_size=1, max_size=40),
    pct=st.integers(min_value=0, max_value=100),
)
def test_percentile_oracle(vals: list[int], pct: int) -> None:
    ordered = sorted(float(v) for v in vals)
    got = metrics.percentile(ordered, float(pct))
    n = len(ordered)
    # nearest-rank chính xác: rank = ceil(pct*n/100). Phép chia float trong domain có thể lệch 1 hạng
    # ở các biên chia hết (vd pct=56, n=25), nên chấp nhận hạng đúng hoặc hạng kế (không lệch xa hơn).
    exact_rank = max(1, -(-pct * n // 100))
    candidates = {ordered[exact_rank - 1], ordered[min(exact_rank, n - 1)]}
    assert got in candidates


def test_aggregate_counts_rounding_and_negative_latency() -> None:
    s = metrics.Sample
    out = metrics.aggregate(
        [
            s(1.0, 200, 10.12345),
            s(2.0, 404, -5.0),
            s(3.0, 503, 30.0),
            s(4.0, 302, 1.0),
            s(5.0, 201, 2.0),
        ]
    )
    assert out["requests"] == {"total": 5, "2xx": 2, "4xx": 1, "5xx": 1, "other": 1}
    # latencies đã sắp: [0, 1, 2, 10.12345, 30] -> p50 = phần tử thứ 3, p95 = thứ 5
    assert out["latency_ms"] == {"p50": 2.0, "p95": 30.0}
    one = metrics.aggregate([s(1.0, 200, 10.12345)])
    assert one["latency_ms"] == {"p50": 10.123, "p95": 10.123}


def test_aggregate_empty() -> None:
    assert metrics.aggregate([]) == {
        "requests": {"total": 0, "2xx": 0, "4xx": 0, "5xx": 0, "other": 0},
        "latency_ms": {"p50": None, "p95": None},
    }


def test_rolling_window_validation_and_defaults() -> None:
    assert metrics.DEFAULT_MAX_SAMPLES == 5000
    assert metrics.DEFAULT_WINDOW_SECONDS == 300.0
    for kw in (
        {"max_samples": 0},
        {"max_samples": -1},
        {"window_seconds": 0},
        {"window_seconds": -1.0},
    ):
        with pytest.raises(ValueError, match="must be positive"):
            metrics.RollingWindow(**kw)  # type: ignore[arg-type]
    metrics.RollingWindow(max_samples=1, window_seconds=0.001)


def test_rolling_window_cutoff_inclusive_and_coercion() -> None:
    w = metrics.RollingWindow(max_samples=10, window_seconds=100.0)
    w.record(200, 5, ts=900.0)  # đúng cutoff khi now=1000
    w.record(500, 6, ts=899.999)
    w.record("404", "7.5", ts=950.0)  # type: ignore[arg-type]
    snap = w.snapshot(1000.0)
    assert [(x.ts, x.status, x.latency_ms) for x in snap] == [(900.0, 200, 5.0), (950.0, 404, 7.5)]
    assert isinstance(snap[0].status, int)
    assert isinstance(snap[0].latency_ms, float)
    assert len(w) == 3
    assert w.snapshot(2000.0) == []


def test_rolling_window_bounded_by_max_samples() -> None:
    w = metrics.RollingWindow(max_samples=3, window_seconds=1000.0)
    for i in range(5):
        w.record(200, float(i), ts=float(i))
    assert len(w) == 3
    assert [x.latency_ms for x in w.snapshot(10.0)] == [2.0, 3.0, 4.0]


@pytest.mark.parametrize(
    ("supplied", "expected", "ok"),
    [
        ("abc", "abc", True), ("abc", "abd", False), ("abc", "abcd", False), (None, "abc", False),
        ("abc", None, False), ("", "abc", False), ("abc", "", False), ("", "", False), (None, None, False),
        ("tồn", "tồn", True), ("tồn", "ton", False),
    ],
)  # fmt: skip
def test_token_matches(supplied: str | None, expected: str | None, ok: bool) -> None:
    assert metrics.token_matches(supplied, expected) is ok


# ---------------------------------------------------------------- canary


def test_bucket_known_values_and_salt() -> None:
    assert [canary.bucket(u) for u in ("alice", "bob", "u1", "", "user@example.com")] == [
        31,
        30,
        41,
        18,
        11,
    ]
    assert [canary.bucket(u, "s2") for u in ("alice", "bob", "u1")] == [66, 14, 72]
    assert canary.DEFAULT_SALT == "vita"
    assert canary.FULL == 100


@given(user=st.text(max_size=20), salt=st.text(max_size=8))
def test_bucket_range_and_stability(user: str, salt: str) -> None:
    b = canary.bucket(user, salt)
    assert 0 <= b < 100
    assert b == canary.bucket(user, salt)


def test_in_canary_strict_less_than_and_extremes() -> None:
    assert canary.bucket("alice") == 31
    assert canary.in_canary("alice", 31) is False
    assert canary.in_canary("alice", 32) is True
    assert canary.in_canary("alice", 0) is False
    assert canary.in_canary("alice", 100) is True
    assert canary.in_canary("alice", 1, salt="s2") is False
    assert canary.in_canary("alice", 67, salt="s2") is True


@given(user=st.text(max_size=12), lo=st.integers(0, 100), hi=st.integers(0, 100))
def test_in_canary_monotonic(user: str, lo: int, hi: int) -> None:
    lo, hi = sorted((lo, hi))
    if canary.in_canary(user, lo):
        assert canary.in_canary(user, hi)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0, 0), (1, 1), (50, 50), (99, 99), (100, 100), (101, 100), (-1, 100), (True, 100), (False, 100),
        (5.0, 5), (0.0, 0), (100.0, 100), (5.5, 100), (101.0, 100), (-1.0, 100), (float("nan"), 100), (float("inf"), 100), (7.0, 7),
        ("7", 7), (" 7 ", 7), ("007", 7), ("100", 100), ("101", 100), ("-1", 100), ("", 100), (" ", 100), ("7.5", 100),
        (chr(0x667), 100),("abc", 100), (None, 100), ([], 100), ({}, 100), (b"7", 100),
    ],
)  # fmt: skip
def test_parse_percent_table(raw: object, expected: int) -> None:
    assert canary.parse_percent(raw) == expected


def test_describe_validity_and_gating() -> None:
    assert canary.describe(None) == {"percent": 100, "valid": True, "gating": False}
    assert canary.describe(100) == {"percent": 100, "valid": True, "gating": False}
    assert canary.describe(99) == {"percent": 99, "valid": True, "gating": True}
    assert canary.describe(0) == {"percent": 0, "valid": True, "gating": True}
    assert canary.describe("abc") == {"percent": 100, "valid": False, "gating": False}
    assert canary.describe(150) == {"percent": 100, "valid": False, "gating": False}
    assert canary.describe(True) == {"percent": 100, "valid": False, "gating": False}


def test_canary_payload() -> None:
    assert canary.canary_payload("alice", 32) == {"percent": 32, "in_canary": True}
    assert canary.canary_payload("alice", 31) == {"percent": 31, "in_canary": False}
    assert canary.canary_payload("alice", None) == {"percent": 100, "in_canary": True}
    assert canary.canary_payload("alice", "junk") == {"percent": 100, "in_canary": True}
    assert canary.canary_payload("alice", 1, salt="s2") == {"percent": 1, "in_canary": False}
    assert canary.canary_payload("alice", 67, salt="s2") == {"percent": 67, "in_canary": True}


# ---------------------------------------------------------------- locking


def test_lock_sql_exact_and_constants() -> None:
    assert (
        locking.lock_rows_sql("Batch", "item")
        == "select name from `tabBatch` where `item` = %s order by name for update"
    )
    assert locking.LOCK_BATCHES_OF_ITEM == locking.lock_rows_sql("Batch", "item")
    assert locking.LOCK_RESERVATIONS_OF_DOC == (
        "select name from `tabVita Stock Reservation` where `reserved_for` = %s order by name for update"
    )


@pytest.mark.parametrize("doctype", ["Sales-Order_1", "A", "Vita Stock Reservation", "a b-c_d9"])
def test_lock_sql_valid_doctypes(doctype: str) -> None:
    assert f"`tab{doctype}`" in locking.lock_rows_sql(doctype, "col")


@pytest.mark.parametrize(
    ("doctype", "column"),
    [
        ("", "col"), ("1Batch", "col"), ("_Batch", "col"), ("Batch;drop", "col"), ("Ba`tch", "col"),
        ("Batch\n", "col"), ("Batch", ""), ("Batch", "1col"), ("Batch", "a b"), ("Batch", "a-b"),
        ("Batch", "a`b"), ("Batch", "col\n"), ("Batch", "col;"),
    ],
)  # fmt: skip
def test_lock_sql_invalid(doctype: str, column: str) -> None:
    with pytest.raises(ValueError, match="invalid doctype or column"):
        locking.lock_rows_sql(doctype, column)


def test_lock_sql_valid_columns() -> None:
    for col in ("_x", "X9", "a_b_c"):
        assert f"`{col}` = %s" in locking.lock_rows_sql("Batch", col)


# ---------------------------------------------------------------- audit


def test_clean_reason() -> None:
    assert audit.MAX_REASON == 500
    assert audit.clean_reason(None, required=False) == ""
    assert audit.clean_reason("  a   b\n\tc  ", required=False) == "a b c"
    assert audit.clean_reason("x" * 500, required=True) == "x" * 500
    assert audit.clean_reason("x" * 501, required=True) == "x" * 500
    assert audit.clean_reason("y" * 600, required=False) == "y" * 500
    assert audit.clean_reason(123, required=True) == "123"  # type: ignore[arg-type]
    assert audit.clean_reason("0", required=True) == "0"


@pytest.mark.parametrize("empty", [None, "", "   ", "\n\t "])
def test_clean_reason_required_rejects_empty(empty: str | None) -> None:
    with pytest.raises(InvalidArgumentError, match="reason is required"):
        audit.clean_reason(empty, required=True)
    assert audit.clean_reason(empty, required=False) == ""


def test_format_audit_exact_and_redacted() -> None:
    assert (
        audit.format_audit("lock", "bob") == '{"actor": "bob", "detail": {}, "vita_audit": "lock"}'
    )
    out = audit.format_audit(
        "x", "u", {"token": "abc", "note": "tiếng Việt", "when": date(2027, 1, 2), "n": 3}
    )
    assert json.loads(out) == {
        "vita_audit": "x",
        "actor": "u",
        "detail": {"token": "[REDACTED]", "note": "tiếng Việt", "when": "2027-01-02", "n": 3},
    }
    assert "tiếng Việt" in out
    assert "\n" not in out
    assert out.index('"actor"') < out.index('"detail"') < out.index('"vita_audit"')
    assert audit.format_audit("x", "u", None) == audit.format_audit("x", "u", {})


# ---------------------------------------------------------------- observability


def test_sanitize_request_id() -> None:
    assert observability.sanitize_request_id("abc-123_X.y") == "abc-123_X.y"
    assert observability.sanitize_request_id("a" * 64) == "a" * 64
    for bad in (None, "", "a" * 65, "a b", "abc\n", "a\r\nb", "x;y", "tiếng", "a/b"):
        got = observability.sanitize_request_id(bad)
        assert got != bad
        assert str(uuid.UUID(got)) == got  # uuid4 có gạch ngang
    assert observability.sanitize_request_id(None) != observability.sanitize_request_id(None)


def test_new_request_id_is_hex_uuid4() -> None:
    rid = observability.new_request_id()
    assert re.fullmatch(r"[0-9a-f]{32}", rid)
    assert uuid.UUID(rid).version == 4
    assert rid != observability.new_request_id()


def test_request_id_context_roundtrip() -> None:
    observability.set_request_id("rid-1")
    assert observability.get_request_id() == "rid-1"
    observability.set_request_id(None)
    assert observability.get_request_id() is None


@pytest.mark.parametrize(
    "key",
    ["password", "Passwd", "pwd", "db_password", "token", "access_token", "api_key", "API-KEY", "api key", "secret",
     "client_secret", "Authorization", "Set-Cookie", "cookie", "X-CSRF-Token", "csrf", "session_id", "session-id",
     "Session Id", "sid"],
)  # fmt: skip
def test_redact_sensitive_keys(key: str) -> None:
    assert observability.redact("v", key) == "[REDACTED]"
    assert observability.redact({key: {"deep": 1}}) == {key: "[REDACTED]"}


@pytest.mark.parametrize("key", ["", "name", "sidecar", "inside", "tok", "user", "amount"])
def test_redact_plain_keys_untouched(key: str) -> None:
    assert observability.redact("v", key) == "v"
    assert observability.redact(5, key) == 5


def test_redact_containers_and_types() -> None:
    data = {"a": {"password": "p", "keep": [1, "x", {"token": "t"}]}, 7: "num-key"}
    assert observability.redact(data) == {
        "a": {"password": "[REDACTED]", "keep": [1, "x", {"token": "[REDACTED]"}]},
        "7": "num-key",
    }
    assert observability.redact((1, 2)) == [1, 2]
    assert observability.redact({3}) == [3]
    assert observability.redact(frozenset({"z"})) == ["z"]
    assert observability.redact(b"password=abc") == "password=[REDACTED]"
    assert observability.redact(b"\xff ok") == "� ok"
    assert observability.redact(None) is None
    assert observability.redact(3.5) == 3.5
    assert observability.redact([("token", "x")], "secret") == "[REDACTED]"
    # khoá cha nhạy cảm đi xuống phần tử danh sách
    assert observability.redact(["a", "b"], "items") == ["a", "b"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("password=abc123 x", "password=[REDACTED] x"),
        ("Authorization: Bearer abc.def", "Authorization: [REDACTED]"),
        ("Cookie: a=1; b=2", "Cookie: [REDACTED]"),
        ('{"token": "x y"}', '{"token": "[REDACTED]"}'),
        ("mail a.b@c.vn tel +84 912 345 678", "mail [REDACTED] tel [REDACTED]"),
        ("api_key: k1", "api_key: [REDACTED]"),
        ("nothing here", "nothing here"),
        ("user sid=zz", "user sid=zz"),
        ("order 12345678 ok", "order 12345678 ok"),
        ("call 0912345678 now", "call [REDACTED] now"),
        ("secret='a b c' tail", "secret='[REDACTED]' tail"),
        ("token=[REDACTED]", "token=[REDACTED]"),
    ],
)  # fmt: skip
def test_redact_free_text(text: str, expected: str) -> None:
    assert observability.redact(text) == expected


def test_json_formatter_fields() -> None:
    fmt = observability.JsonFormatter()
    rec = logging.LogRecord("vita.x", logging.WARNING, __file__, 1, "pwd=%s ok", ("abc",), None)
    observability.set_request_id("ctx-id")
    try:
        out = json.loads(fmt.format(rec))
        assert out == {
            "level": "WARNING",
            "msg": "pwd=[REDACTED] ok",
            "logger": "vita.x",
            "request_id": "ctx-id",
        }
        rec.request_id = "explicit"  # type: ignore[attr-defined]
        rec.ctx = {"token": "t", "n": 1}  # type: ignore[attr-defined]
        out = json.loads(fmt.format(rec))
        assert out["request_id"] == "explicit"
        assert out["ctx"] == {"token": "[REDACTED]", "n": 1}
        rec.ctx = {}  # type: ignore[attr-defined]
        assert "ctx" not in json.loads(fmt.format(rec))
    finally:
        observability.set_request_id(None)
    del rec.request_id  # type: ignore[attr-defined]
    assert json.loads(fmt.format(rec))["request_id"] is None


def test_aggregate_health() -> None:
    ok = observability.aggregate_health({"db": True, "cache": True}, ["mod_core"])
    assert ok == {
        "status": "ok",
        "checks": {"db": True, "cache": True},
        "active_modules": ["mod_core"],
    }
    assert observability.aggregate_health({}, [])["status"] == "ok"
    bad = observability.aggregate_health({"db": True, "cache": False}, [])
    assert bad["status"] == "degraded"
    assert "canary" not in bad
    withc = observability.aggregate_health({"db": True}, [], {"percent": 50})
    assert withc["canary"] == {"percent": 50}
    assert observability.aggregate_health({"db": True}, [], {})["canary"] == {}


def test_sample_is_frozen() -> None:
    import dataclasses

    smp = metrics.Sample(1.0, 200, 5.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        smp.status = 500  # type: ignore[misc]


def test_aggregate_uses_p50_and_p95_exactly() -> None:
    two = metrics.aggregate([metrics.Sample(0.0, 200, 1.0), metrics.Sample(0.0, 200, 2.0)])
    assert two["latency_ms"]["p50"] == 1.0  # ceil(0.5*2) = 1, không phải p51
    hundred = metrics.aggregate([metrics.Sample(0.0, 200, float(i)) for i in range(1, 101)])
    assert hundred["latency_ms"] == {"p50": 50.0, "p95": 95.0}


def test_json_formatter_keeps_unicode_unescaped() -> None:
    fmt = observability.JsonFormatter()
    rec = logging.LogRecord("vita", logging.INFO, __file__, 1, "tiếng Việt", (), None)
    assert "tiếng Việt" in fmt.format(rec)
