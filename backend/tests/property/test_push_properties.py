"""Hypothesis cho logic Web Push thuần: payload không lộ dữ liệu nhạy cảm, quyết định theo mã HTTP, backoff."""

from __future__ import annotations

import json
import re

from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.vita_core import push_logic as pl

text = st.text(max_size=600)
digits = st.integers(min_value=10**8, max_value=10**18).map(str)


@settings(max_examples=300, deadline=None)
@given(title=text, body=text, url=text)
def test_payload_is_bounded_single_line_and_internal(title: str, body: str, url: str) -> None:
    data = json.loads(pl.build_payload(title, body, url))
    assert set(data) == {"title", "body", "url"}
    assert 1 <= len(data["title"]) <= pl.MAX_TITLE and len(data["body"]) <= pl.MAX_BODY
    for k in ("title", "body"):
        assert not re.search(r"[\x00-\x1f\x7f]", data[k])
    assert data["url"] == "/vita" or data["url"].startswith(("/vita/", "/vita?", "/vita#"))
    assert "\\" not in data["url"] and not data["url"].startswith("//")


@settings(max_examples=200, deadline=None)
@given(prefix=st.text(max_size=20), num=digits, suffix=st.text(max_size=20))
def test_long_digit_runs_never_leave_the_server(prefix: str, num: str, suffix: str) -> None:
    out = pl.scrub_text(f"{prefix} {num} {suffix}", 10_000)
    assert not re.search(r"\d{9,}", out)


@settings(max_examples=200, deadline=None)
@given(
    local=st.from_regex(r"[a-z0-9]{1,10}", fullmatch=True),
    dom=st.from_regex(r"[a-z]{2,8}", fullmatch=True),
)
def test_emails_are_masked(local: str, dom: str) -> None:
    addr = f"{local}@{dom}.vn"
    assert addr not in pl.scrub_text(f"gửi {addr} nhé", 500)


@settings(max_examples=300, deadline=None)
@given(status=st.one_of(st.none(), st.integers(min_value=100, max_value=599)))
def test_classify_status_is_total_and_consistent(status: int | None) -> None:
    out = pl.classify_status(status)
    assert out in ("sent", "remove", "retry", "drop")
    if status is None:
        assert out == "retry"
    elif 200 <= status < 300:
        assert out == "sent"
    elif status in (404, 410):
        assert out == "remove"  # chỉ hai mã này xoá thiết bị
    else:
        assert out != "remove" and (out == "retry") == (status == 429 or status >= 500)


@settings(max_examples=300, deadline=None)
@given(
    attempt=st.integers(min_value=-5, max_value=50),
    ra=st.one_of(st.none(), st.text(max_size=12), st.integers(0, 10**7).map(str)),
)
def test_retry_delay_bounded_and_monotone_in_attempt(attempt: int, ra: str | None) -> None:
    d = pl.retry_delay(attempt, ra)
    assert 1 <= d <= pl.MAX_RETRY_DELAY
    assert pl.retry_delay(attempt, None) <= pl.retry_delay(attempt + 1, None)


@settings(max_examples=200, deadline=None)
@given(count=st.integers(0, 500), limit=st.integers(1, 50))
def test_overflow_keeps_exactly_the_limit(count: int, limit: int) -> None:
    drop = pl.subscriptions_overflow(count, limit)
    assert drop >= 0 and count - drop <= max(count, 0) and (count - drop == min(count, limit))


@settings(max_examples=200, deadline=None)
@given(
    host=st.sampled_from(sorted(pl.LOCAL_HOSTS)),
    port=st.integers(1, 65535),
    path=st.from_regex(r"/[a-z0-9/]{0,20}", fullmatch=True),
)
def test_loopback_only_with_dev_flag(host: str, port: int, path: str) -> None:
    h = f"[{host}]" if ":" in host else host
    ep = f"http://{h}:{port}{path}"
    assert pl.endpoint_allowed(ep, allow_local=True)
    assert not pl.endpoint_allowed(ep)  # production: luôn chặn
    assert not pl.endpoint_allowed(ep.replace("http://", "https://"))


@settings(max_examples=200, deadline=None)
@given(a=st.integers(0, 255), b=st.integers(0, 255), c=st.integers(0, 255), d=st.integers(0, 255))
def test_no_ip_literal_is_allowed_even_in_dev_except_loopback(
    a: int, b: int, c: int, d: int
) -> None:
    ip = f"{a}.{b}.{c}.{d}"
    ok = pl.endpoint_allowed(f"https://{ip}/x", allow_local=True)
    assert ok == (ip == "127.0.0.1")
    assert not pl.endpoint_allowed(f"https://{ip}/x")
