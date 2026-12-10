"""Contract test cho 4 adapter HTTP thật (Zalo, Meta, PayOS, Vietinvoice) + client dùng chung.

Mọi yêu cầu bị chặn ở tầng transport của `requests` bằng `responses`: KHÔNG có mạng thật, KHÔNG có
credential thật (toàn giá trị giả). Kiểm: URL/header/body đúng, chữ ký đúng (vector tự tính), parse
phản hồi/lỗi, retry/backoff, redact không lộ secret, khoá chống đua khi làm mới token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import responses
from vita_erp.modules.einvoice.domain import lifecycle as lc
from vita_erp.modules.einvoice.domain.provider import ProviderError
from vita_erp.modules.einvoice.integrations.vietinvoice_http import VietinvoiceHttpProvider
from vita_erp.modules.omnichannel.domain import zalo_oa as zo
from vita_erp.modules.omnichannel.domain.errors import SignatureError
from vita_erp.modules.omnichannel.integrations.meta_graph import MetaChannelAdapter, MetaGraphClient
from vita_erp.modules.omnichannel.integrations.zalo_oa import (
    MemoryTokenStore,
    ZaloOAChannelAdapter,
    ZaloOAClient,
)
from vita_erp.modules.portal_miniapp.domain import zalo_auth as za
from vita_erp.modules.portal_miniapp.domain.errors import (
    InvalidTokenError,
    ZaloAuthUnavailableError,
)
from vita_erp.modules.portal_miniapp.integrations.zalo_miniapp import HttpZaloMiniAppAuthAdapter
from vita_erp.modules.treasury.domain import payos
from vita_erp.modules.treasury.integrations.payos_http import PayOSClient
from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    HttpClient,
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationNetworkError,
    IntegrationNotConfiguredError,
    IntegrationRateLimitedError,
    IntegrationRejectedError,
    IntegrationUpstreamError,
)

SECRET = "S3CR3T-never-log-me"


@pytest.fixture
def mocked() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


def cfg_for(spec: pol.ProviderSpec, **values: str) -> pol.ResolvedConfig:
    lookup = {pol.env_name(f, pol.SANDBOX): values.get(f.name, "") for f in spec.fields}
    return pol.resolve_config(spec, pol.SANDBOX, lambda n: lookup.get(n))


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def hmac_hex(key: str, text: str) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


# ===================================================================== HttpClient


def test_client_rejects_insecure_or_invalid_base_url() -> None:
    for url in ("http://api.example.com", "", "ftp://x", "https://u:p@x.com"):
        with pytest.raises(IntegrationNotConfiguredError):
            HttpClient("t", url)
    assert HttpClient("t", "http://127.0.0.1:9", mode=pol.SANDBOX).base_url == "http://127.0.0.1:9"
    with pytest.raises(IntegrationNotConfiguredError):  # localhost http chỉ ở SANDBOX
        HttpClient("t", "http://127.0.0.1:9", mode=pol.PRODUCTION)


def test_client_sends_correlation_id_and_returns_it(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://api.example.com/v1/x", json={"ok": 1})
    c = HttpClient("t", "https://api.example.com")
    r = c.request("GET", "/v1/x", correlation_id="abc-123", headers={"X-Key": "v"})
    sent = mocked.calls[0].request
    assert sent.headers["X-Request-ID"] == "abc-123" and sent.headers["X-Key"] == "v"
    assert r.correlation_id == "abc-123" and r.json() == {"ok": 1} and r.status == 200
    r2 = c.request("GET", "/v1/x", correlation_id="bad id\r\n")  # bị làm sạch
    assert (
        mocked.calls[1].request.headers["X-Request-ID"] == "badid" and r2.correlation_id == "badid"
    )


def test_client_get_retries_503_with_backoff_then_succeeds(mocked: responses.RequestsMock) -> None:
    url = "https://api.example.com/x"
    mocked.add(responses.GET, url, status=503)
    mocked.add(responses.GET, url, status=502)
    mocked.add(responses.GET, url, json={"ok": True})
    sleeps: list[float] = []
    c = HttpClient("t", "https://api.example.com", sleep=sleeps.append, max_retries=2)
    assert c.request("GET", "/x").json() == {"ok": True}
    assert len(mocked.calls) == 3 and sleeps == [0.5, 1.0]


def test_client_retry_is_bounded_then_raises_upstream(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://api.example.com/x", status=503, json={"secret": SECRET})
    sleeps: list[float] = []
    c = HttpClient("t", "https://api.example.com", sleep=sleeps.append, max_retries=2)
    with pytest.raises(IntegrationUpstreamError) as ei:
        c.request("GET", "/x", correlation_id="cid-9")
    assert len(mocked.calls) == 3 and len(sleeps) == 2
    assert ei.value.correlation_id == "cid-9" and ei.value.upstream_status == 503
    assert SECRET not in str(ei.value)  # không đưa body phản hồi vào thông điệp lỗi


def test_client_max_retries_is_capped() -> None:
    assert HttpClient("t", "https://a.com", max_retries=99).max_retries == 5
    assert HttpClient("t", "https://a.com", max_retries=-3).max_retries == 0


def test_client_post_is_not_retried_on_5xx(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, "https://api.example.com/pay", status=503)
    c = HttpClient("t", "https://api.example.com", sleep=lambda _s: None)
    with pytest.raises(IntegrationUpstreamError):
        c.request("POST", "/pay", json_body={"a": 1})  # có thể đã xử lý: tuyệt đối không gửi lại
    assert len(mocked.calls) == 1
    mocked.add(responses.POST, "https://api.example.com/safe", status=503)
    mocked.add(responses.POST, "https://api.example.com/safe", json={"ok": 1})
    assert c.request("POST", "/safe", json_body={}, idempotent=True).json() == {"ok": 1}


def test_client_429_honours_retry_after_even_for_post(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST, "https://api.example.com/p", status=429, headers={"Retry-After": "3"}
    )
    mocked.add(responses.POST, "https://api.example.com/p", json={"ok": 1})
    sleeps: list[float] = []
    c = HttpClient("t", "https://api.example.com", sleep=sleeps.append)
    assert c.request("POST", "/p", json_body={}).json() == {"ok": 1}
    assert sleeps == [3.0]
    mocked.add(responses.GET, "https://api.example.com/g", status=429)
    with pytest.raises(IntegrationRateLimitedError):
        HttpClient("t", "https://api.example.com", sleep=lambda _s: None, max_retries=1).request(
            "GET", "/g"
        )


def test_client_network_errors(mocked: responses.RequestsMock) -> None:
    sleeps: list[float] = []
    c = HttpClient("t", "https://api.example.com", sleep=sleeps.append, max_retries=1)
    mocked.add(
        responses.GET, "https://api.example.com/a", body=requests.exceptions.ConnectTimeout()
    )
    mocked.add(responses.GET, "https://api.example.com/a", json={"ok": 1})
    assert c.request("GET", "/a").json() == {"ok": 1} and len(sleeps) == 1
    # POST: connect timeout (chưa gửi) được retry; read timeout (có thể đã xử lý) thì KHÔNG
    mocked.add(
        responses.POST, "https://api.example.com/b", body=requests.exceptions.ConnectTimeout()
    )
    mocked.add(responses.POST, "https://api.example.com/b", json={"ok": 2})
    assert c.request("POST", "/b", json_body={}).json() == {"ok": 2}
    mocked.add(responses.POST, "https://api.example.com/c", body=requests.exceptions.ReadTimeout())
    calls_before = len(mocked.calls)
    with pytest.raises(IntegrationNetworkError):
        c.request("POST", "/c", json_body={})
    assert len(mocked.calls) == calls_before + 1
    mocked.add(
        responses.GET, "https://api.example.com/d", body=requests.exceptions.ConnectionError()
    )
    with pytest.raises(IntegrationNetworkError) as ei:
        c.request("GET", "/d", correlation_id="net-1")
    assert ei.value.correlation_id == "net-1"


def test_client_status_mapping(mocked: responses.RequestsMock) -> None:
    c = HttpClient("t", "https://api.example.com", sleep=lambda _s: None)
    for status, exc in (
        (401, IntegrationAuthError),
        (403, IntegrationAuthError),
        (400, IntegrationRejectedError),
        (404, IntegrationRejectedError),
    ):
        mocked.add(responses.GET, f"https://api.example.com/s{status}", status=status)
        with pytest.raises(exc):
            c.request("GET", f"/s{status}")
    mocked.add(responses.GET, "https://api.example.com/raw", status=404, body="nf")
    assert c.request("GET", "/raw", raise_for_status=False).status == 404


def test_client_blocks_redirects_and_foreign_hosts(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.GET,
        "https://api.example.com/r",
        status=302,
        headers={"Location": "https://evil.example.com/steal"},
    )
    c = HttpClient("t", "https://api.example.com")
    with pytest.raises(IntegrationRejectedError, match="chuyển hướng"):
        c.request("GET", "/r")
    assert len(mocked.calls) == 1  # không đi theo redirect
    for url in (
        "https://evil.example.com/x",
        "https://api.example.com.evil.com/x",
        "http://api.example.com/x",
    ):
        with pytest.raises(IntegrationRejectedError, match="ngoài phạm vi"):
            c.request("GET", url)


def test_client_response_size_cap_and_non_json(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://api.example.com/big", body=b"x" * 5000)
    c = HttpClient("t", "https://api.example.com", max_bytes=1000)
    with pytest.raises(IntegrationBadResponseError, match="kích thước"):
        c.request("GET", "/big")
    assert len(c.request("GET", "/big", max_bytes=10_000).body) == 5000
    mocked.add(responses.GET, "https://api.example.com/html", body="<html>oops " + SECRET)
    r = HttpClient("t", "https://api.example.com").request("GET", "/html")
    with pytest.raises(IntegrationBadResponseError) as ei:
        r.json("t")
    assert SECRET not in str(ei.value)


def test_client_logs_never_contain_secrets(
    mocked: responses.RequestsMock, caplog: pytest.LogCaptureFixture
) -> None:
    mocked.add(responses.GET, "https://api.example.com/v1/x", json={"ok": 1})
    mocked.add(responses.GET, "https://api.example.com/v1/y", status=503)
    mocked.add(responses.GET, "https://api.example.com/v1/y", json={"ok": 1})
    c = HttpClient("t", "https://api.example.com", sleep=lambda _s: None)
    with caplog.at_level(logging.DEBUG, logger="vita.integration"):
        c.request(
            "GET",
            "/v1/x",
            params={"access_token": SECRET, "appsecret_proof": SECRET},
            headers={"x-api-key": SECRET},
        )
        c.request("GET", "/v1/y", params={"access_token": SECRET})
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "integration t GET" in text and "retry 1" in text
    assert SECRET not in text


# ===================================================================== Zalo OA


def zalo_cfg(**over: str) -> pol.ResolvedConfig:
    base = {
        "ZALO_APP_ID": "app1", "ZALO_APP_SECRET": "appsec", "ZALO_OA_SECRET": "oasec",
        "ZALO_OA_REFRESH_TOKEN": "seed-refresh",
    }  # fmt: skip
    return cfg_for(pol.ZALO, **{**base, **over})


def new_zalo(store: MemoryTokenStore, now: list[int], **over: str) -> ZaloOAClient:
    return ZaloOAClient(zalo_cfg(**over), store, clock=lambda: float(now[0]))


def test_zalo_send_uses_v3_endpoint_and_access_token_header(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://openapi.zalo.me/v3.0/oa/message/cs",
        json={"error": 0, "data": {"message_id": "mid-1", "user_id": "u1"}},
    )
    now = [1000]
    store = MemoryTokenStore(zo.TokenSet("AT", "RT", 100_000))
    res = new_zalo(store, now).send_text("u1", "xin chào")
    req = mocked.calls[0].request
    assert res.ok and res.external_id == "mid-1"
    assert req.headers["access_token"] == "AT" and "Bearer" not in str(req.headers)
    assert json.loads(req.body) == {"recipient": {"user_id": "u1"}, "message": {"text": "xin chào"}}
    assert len(mocked.calls) == 1  # token còn hạn: không gọi refresh


def test_zalo_refreshes_expired_token_with_secret_header_and_form(
    mocked: responses.RequestsMock,
) -> None:
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"access_token": "NEW-AT", "refresh_token": "NEW-RT", "expires_in": "90000"},
    )
    mocked.add(
        responses.POST,
        "https://openapi.zalo.me/v3.0/oa/message/cs",
        json={"error": 0, "data": {"message_id": "m"}},
    )
    now = [1000]
    store = MemoryTokenStore(zo.TokenSet("OLD", "OLD-RT", 1100))  # còn 100s < skew 300
    new_zalo(store, now).send_text("u1", "hi")
    refresh = mocked.calls[0].request
    form = parse_qs(refresh.body)
    assert form == {
        "refresh_token": ["OLD-RT"],
        "app_id": ["app1"],
        "grant_type": ["refresh_token"],
    }
    assert refresh.headers["secret_key"] == "appsec"
    assert mocked.calls[1].request.headers["access_token"] == "NEW-AT"
    assert store.load() == zo.TokenSet("NEW-AT", "NEW-RT", 1000 + 90000) and store.saves == 1


def test_zalo_seed_refresh_token_used_only_when_store_empty(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"access_token": "A1", "refresh_token": "R1", "expires_in": "90000"},
    )
    mocked.add(
        responses.GET,
        "https://openapi.zalo.me/v2.0/oa/getoa",
        json={"error": 0, "data": {"name": "OA Vita", "oa_id": "9"}},
    )
    now = [10]
    store = MemoryTokenStore(None)
    client = new_zalo(store, now)
    assert client.oa_info()["name"] == "OA Vita"
    assert parse_qs(mocked.calls[0].request.body)["refresh_token"] == ["seed-refresh"]
    client.oa_info()  # lần hai dùng token trong kho, KHÔNG refresh lại bằng seed (đã tiêu thụ)
    refreshes = [c for c in mocked.calls if "oauth.zaloapp.com" in c.request.url]
    assert len(refreshes) == 1 and store.load() is not None and store.load().refresh_token == "R1"  # type: ignore[union-attr]


def test_zalo_token_error_triggers_exactly_one_refresh_and_retry(
    mocked: responses.RequestsMock,
) -> None:
    send = "https://openapi.zalo.me/v3.0/oa/message/cs"
    mocked.add(responses.POST, send, json={"error": -216, "message": "Access token is invalid"})
    mocked.add(responses.POST, send, json={"error": 0, "data": {"message_id": "m2"}})
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"access_token": "FRESH", "refresh_token": "R2", "expires_in": "90000"},
    )
    now = [1000]
    store = MemoryTokenStore(zo.TokenSet("STALE", "R1", 999_999))  # chưa hết hạn nhưng Zalo từ chối
    assert new_zalo(store, now).send_text("u1", "hi").external_id == "m2"
    tokens_used = [
        c.request.headers.get("access_token") for c in mocked.calls if "openapi" in c.request.url
    ]
    assert tokens_used == ["STALE", "FRESH"]
    # nếu token mới vẫn bị từ chối: lỗi xác thực, không lặp vô hạn
    mocked.reset()
    mocked.add(responses.POST, send, json={"error": -216, "message": "bad"})
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"access_token": "F2", "refresh_token": "R3", "expires_in": "90000"},
    )
    with pytest.raises(IntegrationAuthError):
        new_zalo(MemoryTokenStore(zo.TokenSet("S", "R", 999_999)), now).send_text("u1", "hi")
    assert len([c for c in mocked.calls if "oauth" in c.request.url]) == 1


def test_zalo_refresh_failure_and_missing_refresh_token(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"error": -14014, "error_reason": "refresh token invalid"},
    )
    now = [1000]
    with pytest.raises(IntegrationAuthError):
        new_zalo(MemoryTokenStore(zo.TokenSet("", "RT", 0)), now).access_token()
    with pytest.raises(IntegrationNotConfiguredError):
        new_zalo(MemoryTokenStore(None), now, ZALO_OA_REFRESH_TOKEN="").access_token()


def test_zalo_concurrent_workers_refresh_only_once(mocked: responses.RequestsMock) -> None:
    """Hai worker cùng thấy token hết hạn: chỉ MỘT lần gọi refresh (refresh token dùng một lần)."""
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/oa/access_token",
        json={"access_token": "A", "refresh_token": "R2", "expires_in": "90000"},
    )
    now = [1000]
    store = MemoryTokenStore(zo.TokenSet("OLD", "R1", 0))
    clients = [new_zalo(store, now) for _ in range(8)]
    out: list[str] = []
    barrier = threading.Barrier(len(clients))

    def work(c: ZaloOAClient) -> None:
        barrier.wait()
        out.append(c.access_token())

    threads = [threading.Thread(target=work, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    refreshes = [c for c in mocked.calls if "oauth.zaloapp.com" in c.request.url]
    assert len(refreshes) == 1 and set(out) == {"A"} and store.saves == 1


def test_zalo_forced_refresh_skips_if_other_worker_already_rotated(
    mocked: responses.RequestsMock,
) -> None:
    now = [1000]
    store = MemoryTokenStore(zo.TokenSet("ROTATED", "R", 999_999))
    client = new_zalo(store, now)
    # token cũ `STALE` bị từ chối, nhưng kho đã có token khác (worker khác vừa làm mới): dùng luôn
    assert client.access_token(force=True, stale="STALE") == "ROTATED"
    assert not mocked.calls


def test_zalo_poll_parses_recent_chat(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://openapi.zalo.me/v2.0/oa/listrecentchat", json={"error": 0, "data": [
        {"message_id": "m1", "src": 1, "time": 5000, "type": "text", "message": "alo", "from_id": "u1", "from_display_name": "An"},
        {"message_id": "m0", "src": 1, "time": 10, "type": "text", "message": "cũ", "from_id": "u1"},
    ]})  # fmt: skip
    now = [1000]
    adapter = ZaloOAChannelAdapter(
        zalo_cfg(), new_zalo(MemoryTokenStore(zo.TokenSet("AT", "RT", 999_999)), now)
    )
    msgs = adapter.poll(since=100)
    assert [m.message_id for m in msgs] == ["m1"] and msgs[0].account_id == "app1"
    req = mocked.calls[0].request
    assert json.loads(parse_qs(urlsplit(req.url).query)["data"][0]) == {"offset": 0, "count": 20}


def test_zalo_adapter_send_failure_returns_result_not_raise(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://openapi.zalo.me/v3.0/oa/message/cs",
        json={"error": -201, "message": "param"},
    )
    now = [1000]
    adapter = ZaloOAChannelAdapter(
        zalo_cfg(), new_zalo(MemoryTokenStore(zo.TokenSet("AT", "RT", 999_999)), now)
    )
    res = adapter.send("u1", "hi")
    assert not res.ok and res.error.startswith("ERR_INTEGRATION_REJECTED:")


def test_zalo_webhook_signature_mac_vector() -> None:
    body = json.dumps(
        {
            "app_id": "app1",
            "event_name": "user_send_text",
            "timestamp": "1700000000",
            "sender": {"id": "u1"},
            "message": {"msg_id": "m", "text": "hi"},
        }
    ).encode()
    mac = sha256_hex("app1" + body.decode() + "1700000000" + "oasec")
    adapter = ZaloOAChannelAdapter(zalo_cfg(), new_zalo(MemoryTokenStore(None), [0]))
    assert adapter.verify({"X-ZEvent-Signature": "mac=" + mac}, body)
    assert adapter.verify({"x-zevent-signature": mac}, body)  # không có tiền tố cũng được
    assert not adapter.verify({"X-ZEvent-Signature": "mac=" + "0" * 64}, body)
    assert not adapter.verify({"X-ZEvent-Signature": "mac=" + mac}, body + b" ")  # sửa body
    assert not adapter.verify({}, body)
    from vita_erp.modules.omnichannel.domain import adapters as ad

    with pytest.raises(SignatureError):
        ad.receive_webhook(adapter, {"X-ZEvent-Signature": "mac=bad"}, body, {"zalo"})
    assert (
        ad.receive_webhook(adapter, {"X-ZEvent-Signature": "mac=" + mac}, body, {"zalo"})[
            0
        ].message_id
        == "m"
    )


# ===================================================================== Meta Graph


def meta_cfg(**over: str) -> pol.ResolvedConfig:
    base = {
        "META_APP_ID": "111", "META_APP_SECRET": "metasec", "META_VERIFY_TOKEN": "vt",
        "META_PAGE_ID": "PAGE1", "META_PAGE_ACCESS_TOKEN": "PAGETOKEN", "META_AD_ACCOUNT_ID": "999000",
    }  # fmt: skip
    return cfg_for(pol.META, **{**base, **over})


def test_meta_every_call_carries_appsecret_proof(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.GET,
        "https://graph.facebook.com/v23.0/PAGE1",
        json={"id": "PAGE1", "name": "Vita Page"},
    )
    info = MetaGraphClient(meta_cfg()).page_info()
    assert info == {"id": "PAGE1", "name": "Vita Page"}
    q = parse_qs(urlsplit(mocked.calls[0].request.url).query)
    assert q["access_token"] == ["PAGETOKEN"] and q["fields"] == ["id,name"]
    assert q["appsecret_proof"] == [hmac_hex("metasec", "PAGETOKEN")]


def test_meta_posts_follow_same_origin_paging_only(mocked: responses.RequestsMock) -> None:
    first = "https://graph.facebook.com/v23.0/PAGE1/posts"
    nxt = "https://graph.facebook.com/v23.0/PAGE1/posts?after=CUR2&access_token=PAGETOKEN"
    mocked.add(
        responses.GET, first, json={"data": [{"id": "P1", "message": "a"}], "paging": {"next": nxt}}
    )
    mocked.add(
        responses.GET,
        nxt,
        json={
            "data": [{"id": "P2", "message": "b"}],
            "paging": {"next": "https://evil.example.com/x"},
        },
    )
    posts = MetaGraphClient(meta_cfg()).posts()
    assert [p.post_id for p in posts] == ["P1", "P2"]
    assert not any("evil.example.com" in c.request.url for c in mocked.calls)


def test_meta_error_body_with_http_200_and_400(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.GET,
        "https://graph.facebook.com/v23.0/PAGE1",
        status=400,
        json={"error": {"code": 190, "message": "expired", "fbtrace_id": "T"}},
    )
    with pytest.raises(
        IntegrationRejectedError
    ):  # HTTP 400 không phải 401: HttpClient báo REJECTED
        MetaGraphClient(meta_cfg()).page_info()
    mocked.reset()
    mocked.add(
        responses.GET,
        "https://graph.facebook.com/v23.0/PAGE1",
        json={"error": {"code": 190, "message": "expired"}},
    )
    with pytest.raises(IntegrationAuthError):
        MetaGraphClient(meta_cfg()).page_info()
    mocked.reset()
    mocked.add(responses.GET, "https://graph.facebook.com/v23.0/PAGE1", json={"error": {"code": 4}})
    with pytest.raises(IntegrationRateLimitedError):
        MetaGraphClient(meta_cfg()).page_info()


def test_meta_inbox_and_comments_to_inbound(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://graph.facebook.com/v23.0/PAGE1/conversations", json={"data": [{"id": "t1", "messages": {"data": [
        {"id": "m1", "message": "chào", "from": {"id": "u1", "name": "An"}, "created_time": "2026-12-10T08:30:00+0000"},
        {"id": "m2", "message": "trả lời", "from": {"id": "PAGE1"}, "created_time": "2026-12-10T08:31:00+0000"},
    ]}}]})  # fmt: skip
    mocked.add(
        responses.GET,
        "https://graph.facebook.com/v23.0/PAGE1/posts",
        json={"data": [{"id": "P1", "message": "x"}]},
    )
    mocked.add(responses.GET, "https://graph.facebook.com/v23.0/P1/comments", json={"data": [
        {"id": "c1", "message": "giá?", "from": {"id": "u9", "name": "Bo"}, "created_time": "2026-12-10T09:00:00+0000"},
    ]})  # fmt: skip
    adapter = MetaChannelAdapter(meta_cfg(), MetaGraphClient(meta_cfg()))
    msgs = adapter.poll(since=0)
    assert sorted(m.message_id for m in msgs) == ["c1", "m1"]
    assert {m.channel for m in msgs} == {"facebook"}


def test_meta_ads_insights_decimal(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://graph.facebook.com/v23.0/act_999000/insights", json={"data": [
        {"campaign_id": "c1", "campaign_name": "Tết", "impressions": "1000", "clicks": "12", "reach": "800", "spend": "250000.50", "date_start": "2026-12-01", "date_stop": "2026-12-07"},
    ]})  # fmt: skip
    out = MetaGraphClient(meta_cfg()).insights("last_7d", "campaign")
    assert str(out[0].spend) == "250000.50"
    q = parse_qs(urlsplit(mocked.calls[0].request.url).query)
    assert q["date_preset"] == ["last_7d"] and q["level"] == ["campaign"]
    with pytest.raises(IntegrationRejectedError):
        MetaGraphClient(meta_cfg()).insights("last_year", "campaign")
    with pytest.raises(IntegrationRejectedError):
        MetaGraphClient(meta_cfg(META_AD_ACCOUNT_ID="")).insights()


def test_meta_send_message_body(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://graph.facebook.com/v23.0/PAGE1/messages",
        json={"recipient_id": "u1", "message_id": "m.abc"},
    )
    adapter = MetaChannelAdapter(meta_cfg(), MetaGraphClient(meta_cfg()))
    res = adapter.send("u1", "cảm ơn")
    assert res.ok and res.external_id == "m.abc"
    req = mocked.calls[0].request
    assert json.loads(req.body) == {
        "recipient": {"id": "u1"},
        "messaging_type": "RESPONSE",
        "message": {"text": "cảm ơn"},
    }
    assert parse_qs(urlsplit(req.url).query)["appsecret_proof"] == [
        hmac_hex("metasec", "PAGETOKEN")
    ]
    mocked.add(
        responses.POST,
        "https://graph.facebook.com/v23.0/PAGE1/messages",
        json={"error": {"code": 10}},
    )
    assert not adapter.send("u1", "x").ok


def test_meta_config_rejects_bad_version_and_page() -> None:
    with pytest.raises(IntegrationRejectedError):
        MetaGraphClient(meta_cfg(META_GRAPH_VERSION="latest"))
    with pytest.raises(IntegrationRejectedError):
        MetaGraphClient(meta_cfg(META_PAGE_ID="../me"))


def test_meta_webhook_signature_and_challenge() -> None:
    from vita_erp.modules.omnichannel.domain import adapters as ad
    from vita_erp.modules.omnichannel.domain import security as sec

    body = json.dumps({"object": "page", "entry": [{"id": "PAGE1", "messaging": [
        {"sender": {"id": "u1"}, "timestamp": 1, "message": {"mid": "m1", "text": "hi"}},
    ], "changes": [
        {"field": "feed", "value": {"item": "comment", "verb": "add", "comment_id": "c1", "from": {"id": "u2", "name": "Bo"}, "message": "giá", "created_time": 5}},
        {"field": "feed", "value": {"item": "comment", "verb": "add", "comment_id": "c2", "from": {"id": "PAGE1"}, "message": "page tự trả lời"}},
        {"field": "feed", "value": {"item": "comment", "verb": "remove", "comment_id": "c3", "from": {"id": "u3"}}},
        {"field": "other", "value": {}},
    ]}]}).encode()  # fmt: skip
    sig = "sha256=" + hmac_hex("metasec", body.decode())
    adapter = MetaChannelAdapter(meta_cfg(), MetaGraphClient(meta_cfg()))
    assert adapter.verify({"X-Hub-Signature-256": sig}, body)
    assert not adapter.verify({"X-Hub-Signature-256": "sha256=" + "0" * 64}, body)
    assert not adapter.verify({}, body)
    with pytest.raises(SignatureError):
        ad.receive_webhook(adapter, {"X-Hub-Signature-256": "sha256=bad"}, body, {"facebook"})
    got = ad.receive_webhook(adapter, {"x-hub-signature-256": sig}, body, {"facebook"})
    assert sorted(m.message_id for m in got) == ["c1", "m1"]
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="vt", expected_token="vt", challenge="CH")
        == "CH"
    )
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="x", expected_token="vt", challenge="CH")
        is None
    )
    assert (
        sec.verify_meta_challenge(
            mode="unsubscribe", token="vt", expected_token="vt", challenge="CH"
        )
        is None
    )
    assert (
        sec.verify_meta_challenge(mode="subscribe", token="", expected_token="", challenge="CH")
        is None
    )


# ===================================================================== Zalo Mini App


def miniapp_adapter(**over: str) -> HttpZaloMiniAppAuthAdapter:
    return HttpZaloMiniAppAuthAdapter(zalo_cfg(**over))


def test_miniapp_token_is_verified_server_side_with_appsecret_proof(
    mocked: responses.RequestsMock,
) -> None:
    mocked.add(
        responses.GET,
        "https://graph.zalo.me/v2.0/me",
        json={"id": "z-777", "name": "An", "error": 0},
    )
    ident = za.authenticate(miniapp_adapter(), zalo_access_token="client-token")
    assert ident.zalo_id == "z-777" and za.token_subject(ident) == "zalo:z-777"
    req = mocked.calls[0].request
    assert req.headers["access_token"] == "client-token"
    assert req.headers["appsecret_proof"] == hmac_hex("appsec", "client-token")
    assert parse_qs(urlsplit(req.url).query)["fields"] == ["id,name"]


def test_miniapp_rejected_token_never_issues_identity(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.GET, "https://graph.zalo.me/v2.0/me", json={"error": -216, "message": "invalid"}
    )
    with pytest.raises(InvalidTokenError):
        za.authenticate(miniapp_adapter(), zalo_access_token="forged")
    mocked.reset()
    mocked.add(responses.GET, "https://graph.zalo.me/v2.0/me", status=401)
    with pytest.raises(InvalidTokenError):
        za.authenticate(miniapp_adapter(), zalo_access_token="forged")
    mocked.reset()
    mocked.add(
        responses.GET, "https://graph.zalo.me/v2.0/me", json={"error": 0}
    )  # 200 nhưng không có id
    with pytest.raises(InvalidTokenError):
        za.authenticate(miniapp_adapter(), zalo_access_token="x")


def test_miniapp_fail_closed_when_zalo_down_or_unconfigured(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.GET, "https://graph.zalo.me/v2.0/me", status=503)
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(miniapp_adapter(), zalo_access_token="t")
    mocked.reset()
    mocked.add(
        responses.GET, "https://graph.zalo.me/v2.0/me", body=requests.exceptions.ReadTimeout()
    )
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(miniapp_adapter(), zalo_access_token="t")
    mocked.reset()
    mocked.add(responses.GET, "https://graph.zalo.me/v2.0/me", body="<html>not json</html>")
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(miniapp_adapter(), zalo_access_token="t")
    mocked.reset()
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(miniapp_adapter(ZALO_APP_SECRET=""), zalo_access_token="t")
    assert not mocked.calls


def test_miniapp_oauth_code_with_pkce(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/access_token",
        json={"access_token": "ZAT", "refresh_token": "r", "expires_in": "3600"},
    )
    mocked.add(responses.GET, "https://graph.zalo.me/v2.0/me", json={"id": "z-1", "name": "Bo"})
    verifier = "v" * 43
    ident = za.authenticate(miniapp_adapter(), oauth_code="CODE1", code_verifier=verifier)
    assert ident.zalo_id == "z-1"
    ex = mocked.calls[0].request
    assert parse_qs(ex.body) == {
        "code": ["CODE1"],
        "app_id": ["app1"],
        "grant_type": ["authorization_code"],
        "code_verifier": [verifier],
    }
    assert ex.headers["secret_key"] == "appsec"
    assert mocked.calls[1].request.headers["access_token"] == "ZAT"
    mocked.reset()
    mocked.add(
        responses.POST,
        "https://oauth.zaloapp.com/v4/access_token",
        json={"error": -14014, "error_reason": "bad code"},
    )
    with pytest.raises(InvalidTokenError):
        za.authenticate(miniapp_adapter(), oauth_code="BAD", code_verifier=verifier)
    mocked.reset()
    mocked.add(responses.POST, "https://oauth.zaloapp.com/v4/access_token", status=400)
    with pytest.raises(InvalidTokenError):
        za.authenticate(miniapp_adapter(), oauth_code="BAD", code_verifier=verifier)
    mocked.reset()
    mocked.add(responses.POST, "https://oauth.zaloapp.com/v4/access_token", status=500)
    with pytest.raises(ZaloAuthUnavailableError):
        za.authenticate(miniapp_adapter(), oauth_code="C", code_verifier=verifier)


def test_miniapp_client_cannot_supply_zalo_id() -> None:
    import inspect

    assert "zalo_id" not in inspect.signature(za.authenticate).parameters
    assert (
        "zalo_id"
        not in inspect.signature(HttpZaloMiniAppAuthAdapter.verify_access_token).parameters
    )


# ===================================================================== PayOS


def payos_cfg(**over: str) -> pol.ResolvedConfig:
    base = {
        "VITA_PAYOS_CLIENT_ID": "cid-1", "VITA_PAYOS_API_KEY": "apikey-1", "VITA_PAYOS_CHECKSUM_KEY": "chk-1",
        "VITA_PAYOS_RETURN_URL": "https://erp.example.com/pay/ok", "VITA_PAYOS_CANCEL_URL": "https://erp.example.com/pay/cancel",
    }  # fmt: skip
    return cfg_for(pol.PAYOS, **{**base, **over})


def signed(data: dict[str, Any], key: str = "chk-1") -> dict[str, Any]:
    return {
        "code": "00",
        "desc": "success",
        "data": data,
        "signature": payos.sign_webhook_data(data, key),
    }


def test_payos_create_link_request_and_response(mocked: responses.RequestsMock) -> None:
    req = payos.LinkRequest(
        amount=125000, description="SO-0001", order_code=555001, expired_at=1_800_000_000
    )
    mocked.add(responses.POST, "https://api-merchant.payos.vn/v2/payment-requests", json=signed({
        "orderCode": 555001, "amount": 125000, "paymentLinkId": "pl-9", "checkoutUrl": "https://pay.payos.vn/web/pl-9", "qrCode": "00020101", "status": "PENDING",
    }))  # fmt: skip
    link = PayOSClient(payos_cfg()).create_payment_link(req)
    assert (link.checkout_url, link.qr_code, link.payment_link_id) == (
        "https://pay.payos.vn/web/pl-9",
        "00020101",
        "pl-9",
    )
    sent = mocked.calls[0].request
    body = json.loads(sent.body)
    assert sent.headers["x-client-id"] == "cid-1" and sent.headers["x-api-key"] == "apikey-1"
    want = hmac_hex(
        "chk-1",
        "amount=125000&cancelUrl=https://erp.example.com/pay/cancel&description=SO-0001&orderCode=555001&returnUrl=https://erp.example.com/pay/ok",
    )
    assert body["signature"] == want and body["amount"] == 125000 and body["orderCode"] == 555001


def test_payos_create_link_errors(mocked: responses.RequestsMock) -> None:
    url = "https://api-merchant.payos.vn/v2/payment-requests"
    req = payos.LinkRequest(1000, "d", 7, 1)
    mocked.add(responses.POST, url, json={"code": "231", "desc": "Đơn hàng đã tồn tại"})
    with pytest.raises(IntegrationRejectedError):
        PayOSClient(payos_cfg()).create_payment_link(req)
    mocked.reset()
    mocked.add(responses.POST, url, json={"code": "401", "desc": "invalid key"})
    with pytest.raises(IntegrationAuthError):
        PayOSClient(payos_cfg()).create_payment_link(req)
    mocked.reset()
    mocked.add(
        responses.POST,
        url,
        json=signed(
            {"orderCode": 7, "amount": 1000, "paymentLinkId": "p", "checkoutUrl": "https://x/y"},
            key="WRONG",
        ),
    )
    with pytest.raises(IntegrationBadResponseError):  # chữ ký phản hồi sai: không tin dữ liệu
        PayOSClient(payos_cfg()).create_payment_link(req)
    mocked.reset()
    mocked.add(responses.POST, url, status=503)
    with pytest.raises(IntegrationUpstreamError):
        PayOSClient(payos_cfg()).create_payment_link(req)
    assert len(mocked.calls) == 1  # POST tạo lệnh không bao giờ gửi lại sau khi đã gửi


def test_payos_requires_configuration() -> None:
    with pytest.raises(IntegrationNotConfiguredError, match="VITA_PAYOS_API_KEY_SANDBOX"):
        PayOSClient(payos_cfg(VITA_PAYOS_API_KEY=""))


def test_payos_get_status_and_cancel(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.GET,
        "https://api-merchant.payos.vn/v2/payment-requests/555001",
        json={
            "code": "00",
            "data": {
                "orderCode": 555001,
                "status": "PAID",
                "amount": 1000,
                "amountPaid": 1000,
                "transactions": [{"reference": "R"}],
            },
        },
    )
    st = PayOSClient(payos_cfg()).get_status("555001")
    assert (st.status, st.amount_paid, st.transactions) == ("PAID", 1000, 1)
    for bad in ("", "1/2", "1?x", "a b"):
        with pytest.raises(IntegrationNotConfiguredError):
            PayOSClient(payos_cfg()).get_status(bad)
    mocked.add(
        responses.POST,
        "https://api-merchant.payos.vn/v2/payment-requests/555001/cancel",
        json={"code": "00", "data": {"orderCode": 555001, "status": "CANCELLED", "amount": 1000}},
    )
    assert PayOSClient(payos_cfg()).cancel(555001, "khách đổi ý").status == "CANCELLED"
    assert json.loads(mocked.calls[-1].request.body) == {"cancellationReason": "khách đổi ý"}


def test_payos_confirm_webhook(mocked: responses.RequestsMock) -> None:
    mocked.add(
        responses.POST,
        "https://api-merchant.payos.vn/confirm-webhook",
        json={
            "code": "00",
            "desc": "success",
            "data": {"webhookUrl": "https://erp.example.com/hook"},
        },
    )
    assert PayOSClient(payos_cfg()).confirm_webhook("https://erp.example.com/hook") is True
    assert json.loads(mocked.calls[0].request.body) == {
        "webhookUrl": "https://erp.example.com/hook"
    }


def test_payos_webhook_bad_signature_and_replay() -> None:
    from vita_erp.modules.treasury.domain.errors import SignatureError as PayosSigError

    data = {
        "orderCode": 555001,
        "amount": 125000,
        "reference": "FT1",
        "paymentLinkId": "pl-9",
        "description": "d",
    }
    body = {"code": "00", "data": data, "signature": payos.sign_webhook_data(data, "chk-1")}
    # vector chữ ký tự tính: chuỗi k=v nối & theo khoá A-Z
    canon = "amount=125000&description=d&orderCode=555001&paymentLinkId=pl-9&reference=FT1"
    assert body["signature"] == hmac_hex("chk-1", canon)
    ok = payos.process_webhook(
        body, "chk-1", frozenset({555001}), frozenset(), {555001: payos.Decimal(125000)}
    )
    assert ok.action == payos.RECORD and ok.txn == "payos-FT1-555001"
    replay = payos.process_webhook(
        body, "chk-1", frozenset({555001}), frozenset({ok.txn}), {555001: payos.Decimal(125000)}
    )
    assert replay.action == payos.DUPLICATE
    with pytest.raises(PayosSigError):
        payos.process_webhook(
            {**body, "signature": "0" * 64}, "chk-1", frozenset({555001}), frozenset()
        )
    with pytest.raises(PayosSigError):
        payos.process_webhook(body, "wrong-key", frozenset({555001}), frozenset())
    with pytest.raises(PayosSigError):
        payos.process_webhook(body, "", frozenset({555001}), frozenset())


# ===================================================================== Vietinvoice


VBASE = "https://vi.example.com/api"


def vi_cfg(**over: str) -> pol.ResolvedConfig:
    base = {
        "VITA_EINVOICE_BASE_URL": VBASE, "VITA_EINVOICE_TAX_CODE": "0100000001",
        "VITA_EINVOICE_USERNAME": "kt@vita.vn", "VITA_EINVOICE_PASSWORD": "pw-1", "VITA_EINVOICE_SERIES": "C26TAA",
    }  # fmt: skip
    return cfg_for(pol.VIETINVOICE, **{**base, **over})


def vi_provider(now: list[int] | None = None, **kw: Any) -> VietinvoiceHttpProvider:
    clock = now if now is not None else [1000]
    return VietinvoiceHttpProvider(vi_cfg(), clock=lambda: float(clock[0]), **kw)


def test_vietinvoice_signs_in_once_and_reuses_token(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "TOK-1", "expiresIn": 3600})
    mocked.add(
        responses.POST,
        f"{VBASE}/invoice/create-and-sign-hsm",
        json={"invoiceId": "INV-1", "series": "C26TAA", "number": "0000001", "lookupCode": "LK1"},
    )
    p = vi_provider()
    r1 = p.issue({"buyer": "A"}, "idem-1")
    r2 = p.issue({"buyer": "B"}, "idem-2")
    assert (r1.invoice_id, r1.series, r1.number, r1.lookup_code) == (
        "INV-1",
        "C26TAA",
        "0000001",
        "LK1",
    ) and r2.invoice_id == "INV-1"
    signins = [c for c in mocked.calls if c.request.url.endswith("/sign-in")]
    assert len(signins) == 1
    assert json.loads(signins[0].request.body) == {
        "taxCode": "0100000001",
        "email": "kt@vita.vn",
        "password": "pw-1",
    }
    issue = next(c for c in mocked.calls if "create-and-sign" in c.request.url).request
    assert (
        issue.headers["Authorization"] == "Bearer TOK-1"
        and issue.headers["Idempotency-Key"] == "idem-1"
    )
    assert json.loads(issue.body) == {"buyer": "A", "idempotencyKey": "idem-1", "series": "C26TAA"}


def test_vietinvoice_draft_uses_unsigned_endpoint(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(responses.POST, f"{VBASE}/invoice/create", json={"invoiceId": "D1"})
    assert vi_provider(signed=False).issue({}, "k").invoice_id == "D1"


def test_vietinvoice_relogin_on_expiry_and_on_401(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T1", "expiresIn": 100})
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T2", "expiresIn": 3600})
    mocked.add(
        responses.GET, f"{VBASE}/invoice/find-by-id", json={"invoiceId": "I1", "number": "1"}
    )
    now = [1000]
    p = vi_provider(now)
    p.lookup("I1")
    now[0] = 1100  # còn 0s < skew: đăng nhập lại
    p.lookup("I1")
    assert [
        c.request.headers.get("Authorization")
        for c in mocked.calls
        if "find-by-id" in c.request.url
    ] == ["Bearer T1", "Bearer T2"]
    # token bị server từ chối (401) giữa chừng: đăng nhập lại và thử lại đúng một lần
    mocked.reset()
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "A", "expiresIn": 3600})
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "B", "expiresIn": 3600})
    mocked.add(responses.GET, f"{VBASE}/invoice/find-by-id", status=401)
    mocked.add(responses.GET, f"{VBASE}/invoice/find-by-id", json={"invoiceId": "I2"})
    assert vi_provider().lookup("I2").invoice_id == "I2"
    assert len([c for c in mocked.calls if c.request.url.endswith("/sign-in")]) == 2


def test_vietinvoice_cancel_adjust_replace_lookup_requests(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(responses.POST, f"{VBASE}/invoice/cancel", json={"success": True})
    mocked.add(
        responses.POST,
        f"{VBASE}/invoice/create-and-sign-hsm",
        json={"invoiceId": "NEW", "number": "9"},
    )
    mocked.add(
        responses.GET,
        f"{VBASE}/invoice/find-by-id",
        json={
            "data": {
                "invoiceId": "I1",
                "series": "S",
                "number": "7",
                "lookupCode": "L",
                "pdfUrl": f"{VBASE}/f/1.pdf",
                "xmlUrl": f"{VBASE}/f/1.xml",
            }
        },
    )
    p = vi_provider()
    assert p.cancel("I1", "sai MST", "2026-12-10").invoice_id == "I1"
    c = next(x for x in mocked.calls if "/invoice/cancel" in x.request.url).request
    assert parse_qs(urlsplit(c.url).query) == {"invoiceId": ["I1"]}
    assert json.loads(c.body) == {"errAnnouceReason": "sai MST", "cancelDate": "2026-12-10"}
    p.adjust("I1", {"note": "n"}, "k-adj")
    p.replace("I1", {"note": "n"}, "k-rep")
    bodies = [
        json.loads(x.request.body) for x in mocked.calls if "create-and-sign" in x.request.url
    ]
    assert bodies[0]["adjustedInvoiceId"] == "I1" and bodies[1]["replacedInvoiceId"] == "I1"
    r = p.lookup("I1")
    assert (r.series, r.number, r.lookup_code, r.pdf_url) == ("S", "7", "L", f"{VBASE}/f/1.pdf")


def test_vietinvoice_downloads_pdf_xml_same_origin_only(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(
        responses.GET,
        f"{VBASE}/invoice/find-by-id",
        json={
            "invoiceId": "I1",
            "pdfUrl": f"{VBASE}/f/1.pdf",
            "xmlUrl": "https://evil.example.com/steal.xml",
        },
    )
    mocked.add(
        responses.GET, f"{VBASE}/f/1.pdf", body=b"%PDF-1.7 fake", content_type="application/pdf"
    )
    p = vi_provider()
    assert p.download("I1", "pdf") == b"%PDF-1.7 fake"
    pdf_req = next(c for c in mocked.calls if c.request.url.endswith("1.pdf")).request
    assert (
        pdf_req.headers["Authorization"] == "Bearer T"
        and pdf_req.headers["Accept"] == "application/pdf"
    )
    with pytest.raises(ProviderError):  # URL khác origin: không gửi token tới host lạ
        p.download("I1", "xml")
    assert not any("evil.example.com" in c.request.url for c in mocked.calls)
    with pytest.raises(ProviderError):
        p.download("I1", "docx")


def test_vietinvoice_errors_are_provider_errors_with_correlation(
    mocked: responses.RequestsMock,
) -> None:
    mocked.add(
        responses.POST, f"{VBASE}/sign-in", json={"success": False, "message": "sai mật khẩu"}
    )
    with pytest.raises(ProviderError) as ei:
        vi_provider().issue({}, "k")
    assert "ERR_INTEGRATION" in str(ei.value) and "pw-1" not in str(ei.value)
    mocked.reset()
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(responses.POST, f"{VBASE}/invoice/create-and-sign-hsm", status=500)
    with pytest.raises(ProviderError):
        vi_provider().issue({}, "k")
    with pytest.raises(ProviderError):
        VietinvoiceHttpProvider(vi_cfg(VITA_EINVOICE_PASSWORD=""))
    with pytest.raises(ProviderError):
        vi_provider().lookup("")


def test_vietinvoice_check_only_logs_in(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    vi_provider().check()
    assert [c.request.method for c in mocked.calls] == ["POST"] and mocked.calls[
        0
    ].request.url.endswith("/sign-in")
    mocked.reset()
    mocked.add(responses.POST, f"{VBASE}/sign-in", status=401)
    with pytest.raises(IntegrationAuthError):
        vi_provider().check()


def test_vietinvoice_maps_into_lifecycle(mocked: responses.RequestsMock) -> None:
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(
        responses.POST,
        f"{VBASE}/invoice/create-and-sign-hsm",
        json={"invoiceId": "INV-7", "series": "C26TAA", "number": "0000007", "lookupCode": "LK"},
    )
    mocked.add(responses.POST, f"{VBASE}/invoice/cancel", json={"success": True})
    p = vi_provider()
    inv = lc.Invoice(source_doc="SO-1")
    issued = lc.issue(inv, p, {"buyer": "A"}, "kt", "idem-1")
    assert (
        issued.status == lc.ISSUED
        and issued.number == "0000007"
        and issued.provider_invoice_id == "INV-7"
    )
    again = lc.issue(issued, p, {"buyer": "A"}, "kt", "idem-1")  # phát lại: KHÔNG tạo hóa đơn trùng
    assert again is issued
    assert len([c for c in mocked.calls if "create-and-sign" in c.request.url]) == 1
    cancelled = lc.cancel_with_minutes(issued, p, "sai thông tin", "2026-12-10", "BB-01", "kt")
    assert cancelled.status == lc.CANCELLED
    # lỗi nhà cung cấp khi phát hành: hóa đơn nháp -> ERROR (không phải ISSUED)
    mocked.reset()
    mocked.add(responses.POST, f"{VBASE}/sign-in", json={"accessToken": "T", "expiresIn": 3600})
    mocked.add(responses.POST, f"{VBASE}/invoice/create-and-sign-hsm", status=500)
    failed = lc.issue(lc.Invoice(source_doc="SO-2"), vi_provider(), {}, "kt", "idem-2")
    assert failed.status == lc.ERROR and "ERR_INTEGRATION_UPSTREAM" in failed.error
