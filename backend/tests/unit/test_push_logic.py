"""Ví dụ cụ thể cho logic Web Push thuần (tiền tố của các thuộc tính ở tests/property)."""

from __future__ import annotations

import json

import pytest
from vita_erp.vita_core import push_logic as pl


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        (None, "retry"),
        (200, "sent"),
        (201, "sent"),
        (202, "sent"),
        (404, "remove"),
        (410, "remove"),
        (429, "retry"),
        (500, "retry"),
        (503, "retry"),
        (400, "drop"),
        (401, "drop"),
        (403, "drop"),
        (413, "drop"),
        (301, "drop"),
    ],
)
def test_classify_status(status: int | None, outcome: str) -> None:
    assert pl.classify_status(status) == outcome


def test_retry_delay_exponential_capped_and_retry_after() -> None:
    assert [pl.retry_delay(n) for n in (1, 2, 3, 4, 5, 6)] == [2, 4, 8, 16, 30, 30]
    assert pl.retry_delay(1, "7") == 7
    assert pl.retry_delay(1, "9999") == pl.MAX_RETRY_DELAY  # không để dịch vụ đẩy giữ worker lâu
    assert pl.retry_delay(2, "Wed, 21 Oct 2015 07:28:00 GMT") == 4  # ngày HTTP: dùng backoff
    assert pl.retry_delay(3, "-5") == 8
    assert [pl.should_retry(n) for n in (1, 2, 3, 4, 5)] == [True, True, True, False, False]


def test_overflow() -> None:
    assert pl.subscriptions_overflow(10) == 0 and pl.subscriptions_overflow(11) == 1
    assert pl.subscriptions_overflow(14, 10) == 4


def test_payload_masks_sensitive_values_and_routes() -> None:
    data = json.loads(
        pl.build_payload(
            "TK 123456789012 hết hạn", "Gửi a.b+c@congty.vn hoặc 0912345678, 5.000.000đ", "/vita/x"
        )
    )
    assert data["title"] == "TK *** hết hạn"
    assert data["body"] == "Gửi *** hoặc ***, 5.000.000đ"  # số tiền có dấu chấm giữ nguyên
    for bad in (
        "/other",
        "//evil.com",
        "https://x.y",
        "/vita/../admin",
        "/vita\\x",
        "/vitality",
        "",
        "/vita/\x00x",
    ):
        assert json.loads(pl.build_payload("t", "", bad))["url"] == "/vita"
    for ok in ("/vita", "/vita/hrm/leave", "/vita/approvals?tab=mine"):
        assert json.loads(pl.build_payload("t", "", ok))["url"] == ok


def test_endpoint_allowlist_with_dev_flag() -> None:
    assert pl.endpoint_allowed("https://fcm.googleapis.com/fcm/send/x")
    assert pl.endpoint_allowed("https://web.push.apple.com/x")
    assert pl.endpoint_allowed("https://wns2-par02p.notify.windows.com/x")
    for ep in (
        "http://127.0.0.1:1/x",
        "https://localhost/x",
        "https://[::1]/x",
        "http://[::1]:5/x",
    ):
        assert not pl.endpoint_allowed(ep)
    assert pl.endpoint_allowed("http://127.0.0.1:1/x", allow_local=True)
    assert pl.endpoint_allowed("http://[::1]:5/x", allow_local=True)
    for ep in (
        "http://10.0.0.5/x",
        "http://192.168.1.1/x",
        "http://169.254.169.254/x",
        "http://127.0.0.1.evil.com/x",
        "ftp://127.0.0.1/x",
        "http://user@127.0.0.1/x",
    ):
        assert not pl.endpoint_allowed(ep, allow_local=True)
