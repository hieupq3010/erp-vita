"""Logic thuần của 4 tích hợp ngoài (không mạng, không frappe): chính sách, Zalo OA, Meta Graph, Zalo Open
API, PayOS, Vietinvoice. Vector chữ ký tự tính bằng hmac/hashlib trong test (không dùng lại hàm đang kiểm)."""

from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.einvoice.domain import vietinvoice as vi
from vita_erp.modules.einvoice.domain.provider import ProviderResult
from vita_erp.modules.omnichannel.domain import meta_graph as mg
from vita_erp.modules.omnichannel.domain import zalo_oa as zo
from vita_erp.modules.portal_miniapp.domain import zalo_openapi as zopen
from vita_erp.modules.portal_miniapp.domain.errors import ZaloAuthUnavailableError
from vita_erp.modules.treasury.domain import payos
from vita_erp.modules.treasury.domain import payos_api as pa
from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationRateLimitedError,
    IntegrationRejectedError,
    IntegrationUpstreamError,
)

# ----------------------------------------------------------------------------- chính sách


def test_parse_mode_defaults_to_sandbox() -> None:
    assert pol.parse_mode("PRODUCTION") == pol.PRODUCTION
    assert pol.parse_mode(" production ") == pol.PRODUCTION
    for raw in (None, "", "prod", "live", "SANDBOX", 1, "PRODUCTIONS"):
        assert pol.parse_mode(raw) == pol.SANDBOX


def test_env_name_by_mode() -> None:
    f = pol.FieldSpec("ZALO_APP_ID", "App")
    assert pol.env_name(f, pol.PRODUCTION) == "ZALO_APP_ID"
    assert pol.env_name(f, pol.SANDBOX) == "ZALO_APP_ID_SANDBOX"


def test_resolve_config_reports_missing_names_only() -> None:
    spec = pol.PAYOS
    cfg = pol.resolve_config(spec, pol.SANDBOX, lambda _n: None)
    assert not cfg.configured
    assert set(cfg.missing) == {
        "VITA_PAYOS_CLIENT_ID_SANDBOX",
        "VITA_PAYOS_API_KEY_SANDBOX",
        "VITA_PAYOS_CHECKSUM_KEY_SANDBOX",
    }
    # mặc định công khai vẫn có giá trị
    assert cfg.get("VITA_PAYOS_BASE_URL") == "https://api-merchant.payos.vn"
    assert cfg.get("NOPE") == ""


def test_resolve_config_modes_use_separate_keys() -> None:
    store = {
        "VITA_PAYOS_CLIENT_ID": " prod-id ",
        "VITA_PAYOS_API_KEY": "prod-key",
        "VITA_PAYOS_CHECKSUM_KEY": "prod-ck",
        "VITA_PAYOS_CLIENT_ID_SANDBOX": "sb-id",
    }
    prod = pol.resolve_config(pol.PAYOS, pol.PRODUCTION, store.get)
    assert prod.configured and prod.get("VITA_PAYOS_CLIENT_ID") == "prod-id"  # đã strip
    sb = pol.resolve_config(pol.PAYOS, pol.SANDBOX, store.get)
    assert not sb.configured  # SANDBOX không đọc khoá production
    assert sb.get("VITA_PAYOS_CLIENT_ID") == "sb-id"
    assert "VITA_PAYOS_API_KEY_SANDBOX" in sb.missing


def test_optional_fields_never_missing() -> None:
    spec = pol.ProviderSpec(
        "x", "X", (), (pol.FieldSpec("A", "a", required=False), pol.FieldSpec("B", "b"))
    )
    cfg = pol.resolve_config(spec, pol.PRODUCTION, lambda n: "v" if n == "B" else "")
    assert cfg.configured and cfg.missing == ()


def test_provider_mode_override() -> None:
    plain = pol.ProviderSpec("x", "X", (), ())
    with_key = pol.ProviderSpec("x", "X", (), (), mode_key="vita_x_mode")
    assert pol.provider_mode(plain, "PRODUCTION", "SANDBOX") == pol.PRODUCTION
    assert pol.provider_mode(with_key, "PRODUCTION", "SANDBOX") == pol.SANDBOX
    assert pol.provider_mode(with_key, "PRODUCTION", "") == pol.PRODUCTION
    assert pol.provider_mode(with_key, "PRODUCTION", None) == pol.PRODUCTION
    assert pol.provider_mode(with_key, None, "production") == pol.PRODUCTION


@pytest.mark.parametrize(
    ("url", "mode", "ok"),
    [
        ("https://api.example.com/", pol.PRODUCTION, True),
        ("https://api.example.com/v1", pol.SANDBOX, True),
        ("http://api.example.com", pol.SANDBOX, False),
        ("http://localhost:9000", pol.SANDBOX, True),
        ("http://127.0.0.1:9000/", pol.SANDBOX, True),
        ("http://localhost:9000", pol.PRODUCTION, False),
        ("https://user:pw@api.example.com", pol.PRODUCTION, False),
        ("ftp://api.example.com", pol.SANDBOX, False),
        ("", pol.SANDBOX, False),
        ("https://", pol.SANDBOX, False),
        ("api.example.com", pol.SANDBOX, False),
    ],
)
def test_validate_base_url(url: str, mode: str, ok: bool) -> None:
    if ok:
        assert pol.validate_base_url(url, mode) == url.rstrip("/")
    else:
        with pytest.raises(ValueError, match="base url"):
            pol.validate_base_url(url, mode)


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (200, pol.K_OK),
        (204, pol.K_OK),
        (299, pol.K_OK),
        (199, pol.K_REJECTED),
        (301, pol.K_REJECTED),
        (400, pol.K_REJECTED),
        (401, pol.K_AUTH),
        (403, pol.K_AUTH),
        (404, pol.K_REJECTED),
        (429, pol.K_RATE),
        (499, pol.K_REJECTED),
        (500, pol.K_UPSTREAM),
        (503, pol.K_UPSTREAM),
    ],
)
def test_classify_status(status: int, kind: str) -> None:
    assert pol.classify_status(status) == kind


def test_is_retryable_matrix() -> None:
    assert pol.is_retryable(status=None, idempotent=True, connect_failure=True)
    assert pol.is_retryable(status=None, idempotent=False, connect_failure=True)
    assert not pol.is_retryable(status=None, idempotent=True)
    assert pol.is_retryable(status=429, idempotent=False)  # chưa xử lý: an toàn
    assert pol.is_retryable(status=429, idempotent=True)
    for st_ in (502, 503, 504):
        assert pol.is_retryable(status=st_, idempotent=True)
        assert not pol.is_retryable(status=st_, idempotent=False)  # có thể đã xử lý một phần
    assert not pol.is_retryable(status=500, idempotent=True)
    assert not pol.is_retryable(status=400, idempotent=True)
    assert not pol.is_retryable(status=200, idempotent=True)


def test_backoff_delay_exponential_capped() -> None:
    assert pol.backoff_delay(0) == 0.5
    assert pol.backoff_delay(1) == 1.0
    assert pol.backoff_delay(2) == 2.0
    assert pol.backoff_delay(10) == 8.0  # trần
    assert pol.backoff_delay(3, base=1.0, cap=100.0) == 8.0
    assert pol.backoff_delay(2, jitter=0.5) == 1.0
    assert pol.backoff_delay(2, jitter=5.0) == 2.0  # jitter bị kẹp về 1
    assert pol.backoff_delay(1, jitter=-1.0) == 0.0
    with pytest.raises(ValueError, match="attempt"):
        pol.backoff_delay(-1)


def test_backoff_honours_retry_after_with_cap() -> None:
    assert pol.backoff_delay(0, retry_after=3.0) == 3.0
    assert pol.backoff_delay(2, retry_after=1.0) == 2.0  # backoff lớn hơn Retry-After
    assert pol.backoff_delay(0, retry_after=9999.0) == pol.RETRY_AFTER_CAP_SECONDS
    assert pol.backoff_delay(0, retry_after=0.0) == 0.5
    assert pol.backoff_delay(0, retry_after=None) == 0.5


def test_parse_retry_after() -> None:
    assert pol.parse_retry_after("5") == 5.0
    assert pol.parse_retry_after(" 12 ") == 12.0
    assert pol.parse_retry_after("0") == 0.0
    assert pol.parse_retry_after(None) is None
    assert pol.parse_retry_after("Wed, 21 Oct 2026 07:28:00 GMT") is None
    assert pol.parse_retry_after("-1") is None
    assert pol.parse_retry_after("") is None


def test_safe_correlation_id() -> None:
    assert pol.safe_correlation_id("abc-1.2_3", "fb") == "abc-1.2_3"
    assert pol.safe_correlation_id("a b\r\nc", "fb") == "abc"
    assert pol.safe_correlation_id(None, "fb") == "fb"
    assert pol.safe_correlation_id("\r\n", "fb") == "fb"
    assert len(pol.safe_correlation_id("x" * 200, "fb")) == 64


def test_redact_url_hides_token_and_userinfo() -> None:
    out = pol.redact_url(
        "https://u:p@graph.example.com:8443/v1/me?access_token=ABC123&fields=id&appsecret_proof=ff00"
    )
    assert "ABC123" not in out and "ff00" not in out and "u:p" not in out
    assert out.startswith("https://graph.example.com:8443/v1/me?")
    assert "fields=id" in out
    assert pol.redact_url("https://a.com/x") == "https://a.com/x"


def test_redact_headers() -> None:
    out = pol.redact_headers(
        {"x-api-key": "S3CR3T", "Accept": "json", "Authorization": "Bearer abc"}
    )
    assert out["x-api-key"] == "[REDACTED]" and out["Authorization"] == "[REDACTED]"
    assert out["Accept"] == "json"


def test_connection_report_is_redacted_and_truncated() -> None:
    r = pol.ConnectionReport(
        "payos", pol.SANDBOX, pol.ST_ERROR, False, "lỗi access_token=SECRET123 " + "x" * 400,
        latency_ms=12, missing=("A",), correlation_id="cid", checked=("probe",),
    )  # fmt: skip
    d = r.to_dict()
    assert "SECRET123" not in d["reason"] and len(d["reason"]) <= 300
    assert d["missing"] == ["A"] and d["checked"] == ["probe"] and d["latency_ms"] == 12
    assert d["ok"] is False and d["status"] == pol.ST_ERROR and d["correlation_id"] == "cid"
    assert d["provider"] == "payos" and d["mode"] == pol.SANDBOX


def test_not_configured_report_lists_names_not_values() -> None:
    cfg = pol.resolve_config(pol.VIETINVOICE, pol.PRODUCTION, lambda _n: None)
    r = pol.not_configured_report(cfg, "cid-1")
    assert r.status == pol.ST_NOT_CONFIGURED and not r.ok
    assert "VITA_EINVOICE_BASE_URL" in r.reason and "PRODUCTION" in r.reason
    assert r.correlation_id == "cid-1" and r.missing == cfg.missing


def test_kind_to_status() -> None:
    assert pol.kind_to_status(pol.K_AUTH) == pol.ST_AUTH_FAILED
    assert pol.kind_to_status(pol.K_RATE) == pol.ST_RATE_LIMITED
    assert pol.kind_to_status(pol.K_NETWORK) == pol.ST_UNREACHABLE
    assert pol.kind_to_status(pol.K_UPSTREAM) == pol.ST_ERROR
    assert pol.kind_to_status(pol.K_REJECTED) == pol.ST_ERROR
    assert pol.kind_to_status("???") == pol.ST_ERROR
    assert set(pol.STATUSES) >= {pol.kind_to_status(k) for k in (pol.K_AUTH, pol.K_RATE)}


def test_provider_specs() -> None:
    ids = [p.id for p in pol.PROVIDERS]
    assert ids == ["zalo", "meta", "payos", "vietinvoice"] and len(set(ids)) == 4
    assert pol.get_provider_spec("meta") is pol.META
    with pytest.raises(KeyError):
        pol.get_provider_spec("nope")
    secrets = {f.name for p in pol.PROVIDERS for f in p.fields if f.secret}
    assert {
        "ZALO_APP_SECRET",
        "META_APP_SECRET",
        "VITA_PAYOS_API_KEY",
        "VITA_EINVOICE_PASSWORD",
    } <= secrets
    assert "ZALO_APP_ID" not in secrets
    for p in pol.PROVIDERS:
        assert p.modules  # mỗi tích hợp gắn ít nhất một module


SPEC_SNAPSHOT = {
    "zalo": (
        "Zalo OA & Mini App",
        ("mod_omnichannel", "mod_portal_miniapp"),
        "Zalo OA API v3 (gửi/nhận tin, làm mới token) và xác minh Mini App.",
        "",
        (
            ("ZALO_APP_ID", "App ID", False, True, ""),
            ("ZALO_APP_SECRET", "App Secret", True, True, ""),
            ("ZALO_OA_SECRET", "OA Secret Key (xác thực webhook)", True, True, ""),
            ("ZALO_OA_REFRESH_TOKEN", "Refresh token OA (khởi tạo)", True, False, ""),
            ("ZALO_OA_ACCESS_TOKEN", "Access token OA (khởi tạo)", True, False, ""),
            ("ZALO_OA_API_BASE", "API gốc OA", False, False, "https://openapi.zalo.me"),
            ("ZALO_OAUTH_BASE", "API gốc OAuth", False, False, "https://oauth.zaloapp.com"),
            ("ZALO_GRAPH_BASE", "API gốc Open API", False, False, "https://graph.zalo.me"),
        ),
    ),
    "meta": (
        "Meta (Facebook)",
        ("mod_omnichannel",),
        "Graph API: Posts, Comments, Inbox, Ads insights; webhook hub.challenge + chữ ký X-Hub.",
        "",
        (
            ("META_APP_ID", "App ID", False, True, ""),
            ("META_APP_SECRET", "App Secret", True, True, ""),
            ("META_VERIFY_TOKEN", "Verify token webhook", True, True, ""),
            ("META_PAGE_ID", "Page ID", False, True, ""),
            ("META_PAGE_ACCESS_TOKEN", "Page access token", True, True, ""),
            ("META_AD_ACCOUNT_ID", "Ad account ID (Ads insights)", False, False, ""),
            ("META_GRAPH_VERSION", "Phiên bản Graph API", False, False, "v23.0"),
            ("META_GRAPH_BASE", "API gốc Graph", False, False, "https://graph.facebook.com"),
        ),
    ),
    "payos": (
        "PayOS",
        ("mod_treasury",),
        "Link thanh toán QR, tra cứu trạng thái, webhook HMAC-SHA256.",
        "",
        (
            ("VITA_PAYOS_CLIENT_ID", "Client ID", False, True, ""),
            ("VITA_PAYOS_API_KEY", "API Key", True, True, ""),
            ("VITA_PAYOS_CHECKSUM_KEY", "Checksum Key", True, True, ""),
            ("VITA_PAYOS_BASE_URL", "API gốc PayOS", False, False, "https://api-merchant.payos.vn"),
            ("VITA_PAYOS_RETURN_URL", "URL quay lại sau thanh toán", False, False, ""),
            ("VITA_PAYOS_CANCEL_URL", "URL khi huỷ thanh toán", False, False, ""),
        ),
    ),
    "vietinvoice": (
        "Vietinvoice",
        ("mod_einvoice",),
        "Đăng nhập lấy token, phát hành/điều chỉnh/thay thế/hủy, tải PDF/XML.",
        "",
        (
            ("VITA_EINVOICE_BASE_URL", "API gốc Vietinvoice", False, True, ""),
            ("VITA_EINVOICE_TAX_CODE", "Mã số thuế", False, True, ""),
            ("VITA_EINVOICE_USERNAME", "Tài khoản", True, True, ""),
            ("VITA_EINVOICE_PASSWORD", "Mật khẩu", True, True, ""),
            ("VITA_EINVOICE_SERIES", "Ký hiệu hóa đơn", False, False, ""),
        ),
    ),
}


def test_provider_spec_snapshot_pins_every_label_default_and_secret_flag() -> None:
    got = {
        s.id: (
            s.label, tuple(s.modules), s.doc, s.mode_key,
            tuple((f.name, f.label, f.secret, f.required, f.default) for f in s.fields),
        )
        for s in pol.PROVIDERS
    }  # fmt: skip
    assert got == SPEC_SNAPSHOT


def test_classify_status_boundaries_and_report_defaults() -> None:
    assert pol.classify_status(300) == pol.K_REJECTED
    assert pol.classify_status(299) == pol.K_OK
    r = pol.ConnectionReport("p", pol.SANDBOX, pol.ST_OK, True, "ok")
    assert (r.latency_ms, r.missing, r.correlation_id, r.checked) == (0, (), "", ())
    assert pol.ProviderSpec("x", "X", (), ()).mode_key == ""
    assert pol.FieldSpec("A", "a").secret is False and pol.FieldSpec("A", "a").required is True


def test_meta_error_message_format_and_truncation() -> None:
    with pytest.raises(IntegrationRejectedError) as ei:
        mg.raise_for_error({"error": {"code": 100, "message": "m" * 500, "fbtrace_id": "T" * 50}})
    text = str(ei.value)
    assert text.startswith("Meta lỗi 100: ") and text.endswith(" (fbtrace " + "T" * 32 + ")")
    assert len(text) == 200 + len(" (fbtrace " + "T" * 32 + ")")
    with pytest.raises(IntegrationRejectedError) as ei2:
        mg.raise_for_error({"error": {"code": 100, "message": "x"}})
    assert str(ei2.value) == "Meta lỗi 100: x"
    assert mg.MAX_PAGES == 5
    for code in (10, 200, 299):
        with pytest.raises(IntegrationRejectedError, match="thiếu quyền"):
            mg.raise_for_error({"error": {"code": code, "message": "p"}})
    with pytest.raises(IntegrationRejectedError) as ei3:
        mg.raise_for_error({"error": {"code": 100, "message": "p"}})
    assert "thiếu quyền" not in str(ei3.value)


def test_meta_since_boundary_is_exclusive() -> None:
    ts = mg.iso_to_epoch("2026-12-10T08:30:00+0000")
    cs = (mg.FbComment("c1", "p", "u1", "An", "hi", "2026-12-10T08:30:00+0000"),)
    assert mg.comments_to_inbound(cs, "PAGE", since=ts) == ()
    assert len(mg.comments_to_inbound(cs, "PAGE", since=ts - 1)) == 1
    data = {"data": [{"id": "t", "messages": {"data": [
        {"id": "m1", "message": "x", "from": {"id": "u1"}, "created_time": "2026-12-10T08:30:00+0000"},
    ]}}]}  # fmt: skip
    assert mg.parse_conversations(data, "PAGE", since=ts) == ()
    assert len(mg.parse_conversations(data, "PAGE", since=ts - 1)) == 1
    # người gửi rỗng / là chính Page / thiếu id: bỏ
    bad = {"data": [{"id": "t", "messages": {"data": [
        {"id": "m2", "from": {"id": "PAGE"}, "created_time": "2026-12-10T08:30:00+0000"},
        {"id": "", "from": {"id": "u1"}, "created_time": "2026-12-10T08:30:00+0000"},
        {"id": "m3", "from": {"id": ""}, "created_time": "2026-12-10T08:30:00+0000"},
    ]}}]}  # fmt: skip
    assert mg.parse_conversations(bad, "PAGE", since=0) == ()


def test_meta_numeric_parsers_and_send_result() -> None:
    out = mg.parse_insights(
        {"data": [{"campaign_id": "c", "impressions": 7, "clicks": "x", "reach": None, "spend": 5}]}
    )
    assert (out[0].impressions, out[0].clicks, out[0].reach, out[0].spend) == (7, 0, 0, Decimal(5))
    res = mg.parse_send_response({"message_id": "m1"})
    assert res.ok is True and res.external_id == "m1" and res.error == ""
    assert mg.parse_insights({"data": [{"campaign_id": "c", "spend": "0"}]})[0].spend == Decimal(0)


@given(st.integers(min_value=0, max_value=30), st.floats(min_value=0.0, max_value=1.0))
def test_backoff_never_exceeds_cap_property(attempt: int, jitter: float) -> None:
    d = pol.backoff_delay(attempt, base=0.5, cap=8.0, jitter=jitter)
    assert 0.0 <= d <= 8.0


@given(st.text(max_size=200))
def test_safe_correlation_id_property(raw: str) -> None:
    out = pol.safe_correlation_id(raw, "fallback")
    assert 1 <= len(out) <= 64
    assert all((c.isalnum() and c.isascii()) or c in "._-" for c in out)


# ----------------------------------------------------------------------------- Zalo OA


def test_zalo_needs_refresh() -> None:
    now = 1000
    ok = zo.TokenSet("a", "r", now + 301)
    assert not zo.needs_refresh(ok, now)
    assert zo.needs_refresh(zo.TokenSet("a", "r", now + 300), now)  # đúng ngưỡng skew: làm mới
    assert zo.needs_refresh(zo.TokenSet("a", "r", now - 5), now)
    assert zo.needs_refresh(None, now)
    assert zo.needs_refresh(zo.TokenSet("", "r", now + 9999), now)
    assert not zo.needs_refresh(zo.TokenSet("a", "r", now + 50), now, skew=10)
    assert zo.TokenSet("a", "r", 1).is_usable() and not zo.TokenSet("", "r", 1).is_usable()


def test_zalo_refresh_form_and_headers() -> None:
    assert zo.build_refresh_form("app1", "rt") == {
        "refresh_token": "rt", "app_id": "app1", "grant_type": "refresh_token",
    }  # fmt: skip
    for args in (("", "rt"), ("app1", "")):
        with pytest.raises(IntegrationRejectedError):
            zo.build_refresh_form(*args)
    h = zo.refresh_headers("sek")
    assert h["secret_key"] == "sek" and "form-urlencoded" in h["Content-Type"]
    assert zo.api_headers("tok")["access_token"] == "tok"


@pytest.mark.parametrize(
    ("code", "exc"),
    [
        (-216, IntegrationAuthError),
        (-124, IntegrationAuthError),
        (-32, IntegrationRateLimitedError),
        (-201, IntegrationRejectedError),
        (-1, IntegrationRejectedError),
    ],
)
def test_zalo_raise_for_error_classes(code: int, exc: type[Exception]) -> None:
    with pytest.raises(exc) as ei:
        zo.raise_for_error({"error": code, "message": "m"}, correlation_id="c1")
    assert type(ei.value) is exc
    assert ei.value.correlation_id == "c1" and ei.value.provider == "zalo"  # type: ignore[attr-defined]


def test_zalo_raise_for_error_ok_and_malformed() -> None:
    zo.raise_for_error({"error": 0})
    zo.raise_for_error({"data": {}})  # không có error = thành công
    for bad in ("x", None, [1], 5):
        with pytest.raises(IntegrationBadResponseError):
            zo.raise_for_error(bad)
    with pytest.raises(IntegrationRejectedError):
        zo.raise_for_error({"error": "abc"})
    assert zo.is_token_error(IntegrationAuthError("x"))
    assert not zo.is_token_error(IntegrationRejectedError("x"))


def test_zalo_parse_token_response() -> None:
    t = zo.parse_token_response(
        {"access_token": "A", "refresh_token": "R", "expires_in": "90000"}, now=100
    )
    assert t == zo.TokenSet("A", "R", 90100)
    assert (
        zo.parse_token_response(
            {"access_token": "A", "refresh_token": "R", "expires_in": 5}, 1
        ).expires_at
        == 6
    )
    for bad in (
        {"access_token": "", "refresh_token": "R", "expires_in": "5"},
        {"access_token": "A", "refresh_token": "", "expires_in": "5"},
        {"access_token": "A", "refresh_token": "R", "expires_in": "0"},
        {"access_token": "A", "refresh_token": "R", "expires_in": "abc"},
        {"access_token": "A", "refresh_token": "R"},
        [],
    ):
        with pytest.raises(IntegrationBadResponseError):
            zo.parse_token_response(bad, 0)
    with pytest.raises(IntegrationAuthError):
        zo.parse_token_response({"error": -14014, "error_reason": "bad"}, 0)
    # error = 0/"0" là thành công
    assert (
        zo.parse_token_response(
            {"error": 0, "access_token": "A", "refresh_token": "R", "expires_in": "1"}, 0
        ).access_token
        == "A"
    )
    assert (
        zo.parse_token_response(
            {"error": "0", "access_token": "A", "refresh_token": "R", "expires_in": "1"}, 0
        ).access_token
        == "A"
    )


def test_zalo_build_text_message() -> None:
    assert zo.build_text_message("u_1", "  xin chào ") == {
        "recipient": {"user_id": "u_1"}, "message": {"text": "xin chào"},
    }  # fmt: skip
    assert len(zo.build_text_message("u1", "x" * 5000)["message"]["text"]) == 2000
    for uid, text in (("u1", "  "), ("", "hi"), ("bad id", "hi"), ("a" * 65, "hi")):
        with pytest.raises(IntegrationRejectedError):
            zo.build_text_message(uid, text)


def test_zalo_parse_send_response() -> None:
    r = zo.parse_send_response({"error": 0, "data": {"message_id": "m1", "user_id": "u"}})
    assert r.ok and r.external_id == "m1"
    with pytest.raises(IntegrationBadResponseError):
        zo.parse_send_response({"error": 0, "data": {}})
    with pytest.raises(IntegrationBadResponseError):
        zo.parse_send_response({"error": 0})
    with pytest.raises(IntegrationAuthError):
        zo.parse_send_response({"error": -216, "message": "token"})


def test_zalo_recent_chat_params_clamped() -> None:
    assert zo.recent_chat_params(0, 20)["data"] == '{"offset":0,"count":20}'
    assert zo.recent_chat_params(-5, 0)["data"] == '{"offset":0,"count":1}'
    assert zo.recent_chat_params(3, 9999)["data"] == '{"offset":3,"count":50}'


def test_zalo_parse_recent_chat() -> None:
    rows = [
        {"message_id": "m1", "src": 1, "time": 2000, "type": "text", "message": "hi",
         "from_id": "u1", "from_display_name": "An"},
        {"message_id": "m2", "src": 0, "time": 3000, "type": "text", "message": "oa", "from_id": "oa"},
        {"message_id": "m3", "src": 1, "time": 1000, "type": "text", "message": "old", "from_id": "u1"},
        {"message_id": "m4", "src": 1, "time": 3000, "type": "image", "from_id": "u1"},
        {"message_id": "", "src": 1, "time": 3000, "type": "text", "from_id": "u1"},
        {"message_id": "m5", "src": 1, "time": 3000, "type": "text", "from_id": ""},
        {"message_id": "m6", "src": 1, "time": "x", "type": "text", "from_id": "u1"},
        {"message_id": "m7", "src": 1, "time": 2000, "message": "no type", "from_id": "u2"},
        "junk",
    ]  # fmt: skip
    out = zo.parse_recent_chat({"error": 0, "data": rows}, app_id="app9", since=1500)
    assert [m.message_id for m in out] == ["m1", "m7"]
    m = out[0]
    assert (m.channel, m.account_id, m.external_user_id, m.text, m.timestamp, m.contact_name) == (
        "zalo", "app9", "u1", "hi", 2000, "An",
    )  # fmt: skip
    assert zo.parse_recent_chat({"error": 0, "data": "x"}, app_id="a", since=0) == ()
    assert zo.parse_recent_chat({"error": 0}, app_id="a", since=0) == ()
    long = [
        {
            "message_id": "m",
            "src": 1,
            "time": 9,
            "type": "text",
            "message": "y" * 5000,
            "from_id": "u",
        }
    ]
    assert (
        len(zo.parse_recent_chat({"error": 0, "data": long}, app_id="a", since=0)[0].text) == 2000
    )
    with pytest.raises(IntegrationAuthError):
        zo.parse_recent_chat({"error": -216}, app_id="a", since=0)


# ----------------------------------------------------------------------------- Meta Graph


def test_meta_appsecret_proof_vector() -> None:
    expect = hmac.new(b"sec", b"tok", hashlib.sha256).hexdigest()
    assert mg.appsecret_proof("sec", "tok") == expect
    assert mg.auth_params("tok", "sec") == {"access_token": "tok", "appsecret_proof": expect}


def test_meta_check_helpers() -> None:
    assert mg.check_version("v23.0") == "v23.0"
    for bad in ("23.0", "v23", "v1.22", "v23.0/../x", ""):
        with pytest.raises(IntegrationRejectedError):
            mg.check_version(bad)
    assert mg.check_id("123_456") == "123_456"
    for bad in ("", "a b", "../x", "a" * 65, "x?y"):
        with pytest.raises(IntegrationRejectedError):
            mg.check_id(bad)


@pytest.mark.parametrize(
    ("code", "status", "exc"),
    [
        (190, 400, IntegrationAuthError),
        (102, 400, IntegrationAuthError),
        (999, 401, IntegrationAuthError),
        (4, 400, IntegrationRateLimitedError),
        (17, 400, IntegrationRateLimitedError),
        (32, 400, IntegrationRateLimitedError),
        (613, 400, IntegrationRateLimitedError),
        (1, 500, IntegrationUpstreamError),
        (2, 500, IntegrationUpstreamError),
        (10, 400, IntegrationRejectedError),
        (200, 400, IntegrationRejectedError),
        (100, 400, IntegrationRejectedError),
    ],
)
def test_meta_error_classes(code: int, status: int, exc: type[Exception]) -> None:
    with pytest.raises(exc) as ei:
        mg.raise_for_error(
            {"error": {"code": code, "message": "m", "fbtrace_id": "TRACE"}}, status=status
        )
    assert type(ei.value) is exc
    assert "TRACE" in str(ei.value)


def test_meta_error_permission_hint_and_malformed() -> None:
    with pytest.raises(IntegrationRejectedError, match="thiếu quyền"):
        mg.raise_for_error({"error": {"code": 200, "message": "perm"}})
    with pytest.raises(IntegrationRejectedError):
        mg.raise_for_error({"error": "weird"})
    with pytest.raises(IntegrationRejectedError):
        mg.raise_for_error({"error": {"code": "abc"}})
    mg.raise_for_error({"data": []})
    for bad in ("x", None, []):
        with pytest.raises(IntegrationBadResponseError):
            mg.raise_for_error(bad)


def test_meta_next_url_same_origin_only() -> None:
    base = "https://graph.facebook.com"
    ok = "https://graph.facebook.com/v23.0/1/posts?after=x"
    assert mg.same_graph_next(ok, base) == ok
    assert mg.same_graph_next("https://evil.example.com/v23.0/1", base) is None
    assert mg.same_graph_next("http://graph.facebook.com/v23.0/1", base) is None
    assert mg.same_graph_next("https://graph.facebook.com.evil.com/x", base) is None
    assert mg.next_url_of({"paging": {"next": "https://n"}}) == "https://n"
    assert mg.next_url_of({"paging": {}}) == ""
    assert mg.next_url_of({}) == ""
    assert mg.next_url_of({"paging": "x"}) == ""


def test_meta_iso_to_epoch() -> None:
    assert mg.iso_to_epoch("2026-12-10T08:30:00+0000") == 1796891400
    assert mg.iso_to_epoch("2026-12-10T08:30:00Z") == 1796891400
    assert mg.iso_to_epoch("2026-12-10T15:30:00+0700") == 1796891400
    assert mg.iso_to_epoch("") == 0
    assert mg.iso_to_epoch("not a date") == 0


def test_meta_parse_posts_and_comments() -> None:
    posts = mg.parse_posts(
        {"data": [
            {"id": "1_2", "message": "hello", "created_time": "t", "permalink_url": "u"},
            {"message": "no id"},
            "junk",
        ]}
    )  # fmt: skip
    assert posts == (mg.FbPost("1_2", "hello", "t", "u"),)
    assert mg.parse_posts({"data": "x"}) == () and mg.parse_posts("x") == ()
    cs = mg.parse_comments(
        {"data": [
            {"id": "c1", "message": "m", "from": {"id": "u1", "name": "An"}, "created_time": "t"},
            {"id": "c2", "message": "m"},
            {"id": ""},
        ]},
        "1_2",
    )  # fmt: skip
    assert cs[0] == mg.FbComment("c1", "1_2", "u1", "An", "m", "t")
    assert cs[1].from_id == "" and len(cs) == 2


def test_meta_comments_to_inbound() -> None:
    cs = (
        mg.FbComment("c1", "p", "u1", "An", "hi", "2026-12-10T08:30:00+0000"),
        mg.FbComment("c2", "p", "PAGE", "Page", "reply", "2026-12-10T08:31:00+0000"),
        mg.FbComment("c3", "p", "", "x", "anon", "2026-12-10T08:32:00+0000"),
        mg.FbComment("c4", "p", "u2", "Bo", "old", "2020-01-01T00:00:00+0000"),
    )
    out = mg.comments_to_inbound(cs, "PAGE", since=1_700_000_000)
    assert [m.message_id for m in out] == ["c1"]
    assert (out[0].channel, out[0].account_id, out[0].external_user_id, out[0].contact_name) == (
        "facebook", "PAGE", "u1", "An",
    )  # fmt: skip


def test_meta_parse_conversations() -> None:
    data = {"data": [{"id": "t1", "messages": {"data": [
        {"id": "m1", "message": "hi", "from": {"id": "u1", "name": "An"}, "created_time": "2026-12-10T08:30:00+0000"},
        {"id": "m2", "message": "page", "from": {"id": "PAGE"}, "created_time": "2026-12-10T08:31:00+0000"},
        {"id": "m3", "message": "old", "from": {"id": "u1"}, "created_time": "2020-01-01T00:00:00+0000"},
        {"id": "", "from": {"id": "u1"}, "created_time": "2026-12-10T08:31:00+0000"},
        {"id": "m5", "from": {}, "created_time": "2026-12-10T08:31:00+0000"},
    ]}}]}  # fmt: skip
    out = mg.parse_conversations(data, "PAGE", since=1_700_000_000)
    assert [m.message_id for m in out] == ["m1"]
    assert out[0].text == "hi" and out[0].account_id == "PAGE"
    assert mg.parse_conversations({"data": [{"id": "t"}]}, "PAGE", 0) == ()


def test_meta_build_send_message_and_response() -> None:
    body = mg.build_send_message("psid1", " hi ")
    assert body == {
        "recipient": {"id": "psid1"}, "messaging_type": "RESPONSE", "message": {"text": "hi"},
    }  # fmt: skip
    assert len(mg.build_send_message("p", "x" * 5000)["message"]["text"]) == 2000
    with pytest.raises(IntegrationRejectedError):
        mg.build_send_message("p", "   ")
    with pytest.raises(IntegrationRejectedError):
        mg.build_send_message("bad id", "hi")
    assert mg.parse_send_response({"message_id": "m.1", "recipient_id": "p"}).external_id == "m.1"
    with pytest.raises(IntegrationBadResponseError):
        mg.parse_send_response({"recipient_id": "p"})
    with pytest.raises(IntegrationAuthError):
        mg.parse_send_response({"error": {"code": 190}})


def test_meta_insights_use_decimal() -> None:
    out = mg.parse_insights(
        {"data": [
            {"campaign_id": "c", "campaign_name": "N", "impressions": "1000", "clicks": "10",
             "reach": "900", "spend": "123456.78", "date_start": "a", "date_stop": "b"},
            {"campaign_id": "d", "spend": "-5", "impressions": "x"},
            {"campaign_id": "e", "spend": "abc"},
            {"campaign_id": "f", "spend": "NaN"},
        ]}
    )  # fmt: skip
    first = out[0]
    assert first.spend == Decimal("123456.78") and isinstance(first.spend, Decimal)
    assert (first.impressions, first.clicks, first.reach) == (1000, 10, 900)
    assert out[1].spend == Decimal(0) and out[1].impressions == 0  # số âm/hỏng -> 0
    assert out[2].spend == Decimal(0) and out[3].spend == Decimal(0)
    assert mg.parse_insights({}) == ()


def test_meta_check_insight_params() -> None:
    assert mg.check_insight_params("12345", "last_7d", "campaign") == (
        "act_12345",
        "last_7d",
        "campaign",
    )
    assert mg.check_insight_params("act_12345", "today", "ad")[0] == "act_12345"
    for args in (
        ("", "last_7d", "campaign"),
        ("12ab", "last_7d", "campaign"),
        ("12345", "last_year", "campaign"),
        ("12345", "last_7d", "pixel"),
    ):
        with pytest.raises(IntegrationRejectedError):
            mg.check_insight_params(*args)


# ----------------------------------------------------------------------------- Zalo Open API


def test_zalo_openapi_proof_and_headers() -> None:
    expect = hmac.new(b"sec", b"tok", hashlib.sha256).hexdigest()
    assert zopen.appsecret_proof("sec", "tok") == expect
    assert zopen.me_headers("sec", "tok") == {"access_token": "tok", "appsecret_proof": expect}


def test_zalo_openapi_code_exchange_form() -> None:
    verifier = "A" * 43
    assert zopen.code_exchange_form("app", "c0de", verifier) == {
        "code": "c0de", "app_id": "app", "grant_type": "authorization_code", "code_verifier": verifier,
    }  # fmt: skip
    for args in (
        ("", "c", verifier),
        ("a", "", verifier),
        ("a", "c", "short"),
        ("a", "c", "!" * 43),
    ):
        with pytest.raises(ValueError, match="code/verifier"):
            zopen.code_exchange_form(*args)
    assert zopen.code_exchange_headers("sek")["secret_key"] == "sek"


def test_zalo_openapi_parse_me() -> None:
    ident = zopen.parse_me({"id": "123", "name": "An", "error": 0})
    assert ident is not None and (ident.zalo_id, ident.name) == ("123", "An")
    assert zopen.parse_me({"id": "123"}) is not None  # không có error
    assert zopen.parse_me({"error": -216}) is None  # Zalo từ chối token
    assert zopen.parse_me({"error": -124}) is None
    assert zopen.parse_me({"error": 0}) is None  # không id: không cấp
    assert zopen.parse_me({"id": "", "error": 0}) is None
    for bad in ({"error": -500}, {"error": "x"}, "x", None, []):
        with pytest.raises(ZaloAuthUnavailableError):
            zopen.parse_me(bad)
    long_name = zopen.parse_me({"id": "1", "name": "n" * 500})
    assert long_name is not None and len(long_name.name) == 120


def test_zalo_openapi_parse_code_exchange() -> None:
    assert zopen.parse_code_exchange({"access_token": "AT", "error": 0}) == "AT"
    assert zopen.parse_code_exchange({"access_token": ""}) is None
    assert zopen.parse_code_exchange({"error": -14014}) is None
    with pytest.raises(ZaloAuthUnavailableError):
        zopen.parse_code_exchange({"error": -999})
    with pytest.raises(ZaloAuthUnavailableError):
        zopen.parse_code_exchange("x")


# ----------------------------------------------------------------------------- PayOS


def _hmac(key: str, msg: str) -> str:
    return hmac.new(key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def test_payos_create_body_signature_vector() -> None:
    req = payos.LinkRequest(
        amount=50000, description="DH001", order_code=1234567, expired_at=1800000000
    )
    body = pa.build_create_body(req, "https://x/return", "https://x/cancel", "ckey")
    want = _hmac(
        "ckey",
        "amount=50000&cancelUrl=https://x/cancel&description=DH001&orderCode=1234567&returnUrl=https://x/return",
    )
    assert body["signature"] == want
    assert (body["orderCode"], body["amount"], body["description"], body["expiredAt"]) == (
        1234567, 50000, "DH001", 1800000000,
    )  # fmt: skip
    assert body["items"] == [{"name": "DH001", "quantity": 1, "price": 50000}]
    assert body["returnUrl"] == "https://x/return" and body["cancelUrl"] == "https://x/cancel"
    empty_desc = pa.build_create_body(payos.LinkRequest(1, "", 2, 3), "https://r", "https://c", "k")
    assert empty_desc["items"][0]["name"] == "Thanh toan"


@pytest.mark.parametrize(
    "args",
    [
        (payos.LinkRequest(0, "d", 1, 1), "https://r", "https://c", "k"),
        (payos.LinkRequest(5, "d", 1, 1), "", "https://c", "k"),
        (payos.LinkRequest(5, "d", 1, 1), "https://r", "", "k"),
        (payos.LinkRequest(5, "d", 1, 1), "https://r", "https://c", ""),
    ],
)
def test_payos_create_body_requires_fields(args: tuple[payos.LinkRequest, str, str, str]) -> None:
    from vita_erp.vita_core.errors import InvalidArgumentError

    with pytest.raises(InvalidArgumentError):
        pa.build_create_body(*args)


def _create_response(
    order_code: int = 9, amount: int = 1000, key: str = "ck", **over: object
) -> dict[str, object]:
    data = {
        "orderCode": order_code, "amount": amount, "paymentLinkId": "pl-1",
        "checkoutUrl": "https://pay.payos.vn/web/pl-1", "qrCode": "000201...", "status": "PENDING",
    }  # fmt: skip
    data.update(over)
    return {
        "code": "00",
        "desc": "success",
        "data": data,
        "signature": payos.sign_webhook_data(data, key),
    }


def test_payos_parse_create_response_ok() -> None:
    link = pa.parse_create_response(
        _create_response(), "ck", expect_order_code=9, expect_amount=1000
    )
    assert link == pa.PayLink(
        9, 1000, "pl-1", "https://pay.payos.vn/web/pl-1", "000201...", "PENDING"
    )
    unsigned = _create_response()
    del unsigned["signature"]  # PayOS không ký: vẫn đối chiếu orderCode/amount
    assert (
        pa.parse_create_response(unsigned, "ck", expect_order_code=9, expect_amount=1000).order_code
        == 9
    )


def test_payos_parse_create_response_rejects_tampering() -> None:
    bad_sig = _create_response()
    bad_sig["signature"] = "0" * 64
    with pytest.raises(IntegrationBadResponseError, match="Chữ ký"):
        pa.parse_create_response(bad_sig, "ck", expect_order_code=9, expect_amount=1000)
    with pytest.raises(IntegrationBadResponseError, match="Chữ ký"):  # sai khoá
        pa.parse_create_response(
            _create_response(), "other", expect_order_code=9, expect_amount=1000
        )
    with pytest.raises(IntegrationBadResponseError, match="không khớp"):
        pa.parse_create_response(_create_response(), "ck", expect_order_code=10, expect_amount=1000)
    with pytest.raises(IntegrationBadResponseError, match="không khớp"):
        pa.parse_create_response(_create_response(), "ck", expect_order_code=9, expect_amount=999)
    with pytest.raises(IntegrationBadResponseError, match="thiếu"):
        pa.parse_create_response(
            _create_response(checkoutUrl="http://insecure"),
            "ck",
            expect_order_code=9,
            expect_amount=1000,
        )
    with pytest.raises(IntegrationBadResponseError, match="thiếu"):
        pa.parse_create_response(
            _create_response(paymentLinkId=""), "ck", expect_order_code=9, expect_amount=1000
        )


def test_payos_envelope_errors() -> None:
    with pytest.raises(IntegrationAuthError):
        pa.envelope({"code": "401", "desc": "bad key"}, "cid")
    with pytest.raises(IntegrationAuthError):
        pa.envelope({"code": "101", "desc": "x"}, None)
    with pytest.raises(IntegrationRejectedError) as ei:
        pa.envelope({"code": "231", "desc": "dup"}, "cid")
    assert type(ei.value) is IntegrationRejectedError and ei.value.correlation_id == "cid"
    with pytest.raises(IntegrationBadResponseError):
        pa.envelope({"code": "00", "data": None}, None)
    with pytest.raises(IntegrationBadResponseError):
        pa.envelope("x", None)
    assert pa.envelope({"code": "00", "data": {"a": 1}}, None)["data"] == {"a": 1}


def test_payos_parse_status_response() -> None:
    st_ = pa.parse_status_response(
        {"code": "00", "data": {"orderCode": 9, "status": "PAID", "amount": 1000, "amountPaid": 1000,
                                  "transactions": [{"reference": "r"}]}}
    )  # fmt: skip
    assert st_ == pa.LinkStatus(9, "PAID", 1000, 1000, 1)
    st2 = pa.parse_status_response({"code": "00", "data": {"orderCode": "9"}})
    assert st2 == pa.LinkStatus(9, "", 0, 0, 0)
    for bad in ({"code": "00", "data": {}}, {"code": "00", "data": {"orderCode": "x"}}):
        with pytest.raises(IntegrationBadResponseError):
            pa.parse_status_response(bad)


def test_payos_decide_payment_matrix() -> None:
    D = Decimal
    base = {
        "link_status": pa.LINK_PENDING,
        "link_paid_txn": "",
        "txn": "t1",
        "link_amount": D(1000),
        "paid": D(1000),
    }
    assert pa.decide_payment(**base) == payos.RECORD
    assert pa.decide_payment(**{**base, "paid": D(999)}) == payos.MISMATCH
    assert pa.decide_payment(**{**base, "paid": D(1001)}) == payos.MISMATCH
    assert pa.decide_payment(**{**base, "link_status": pa.LINK_PAID}) == payos.DUPLICATE
    assert pa.decide_payment(**{**base, "link_paid_txn": "t1"}) == payos.DUPLICATE
    assert pa.decide_payment(**{**base, "link_paid_txn": "other"}) == payos.RECORD
    for status in (pa.LINK_CANCELLED, pa.LINK_EXPIRED, pa.LINK_MISMATCH):
        assert pa.decide_payment(**{**base, "link_status": status}) == payos.IGNORED
    # đã PAID thì kể cả số tiền lệch vẫn là DUPLICATE (không bao giờ ghi lần hai)
    assert (
        pa.decide_payment(**{**base, "link_status": pa.LINK_PAID, "paid": D(1)}) == payos.DUPLICATE
    )
    assert pa.api_headers("cid", "key") == {
        "x-client-id": "cid", "x-api-key": "key", "Content-Type": "application/json",
    }  # fmt: skip


def test_payos_webhook_amount_mismatch_action() -> None:
    data = {"orderCode": 5, "amount": 700, "reference": "R", "paymentLinkId": "pl"}
    body = {"code": "00", "data": data, "signature": payos.sign_webhook_data(data, "k")}
    ok = payos.process_webhook(body, "k", frozenset({5}), frozenset(), {5: Decimal(700)})
    assert ok.action == payos.RECORD
    bad = payos.process_webhook(body, "k", frozenset({5}), frozenset(), {5: Decimal(800)})
    assert bad.action == payos.MISMATCH and bad.amount == Decimal(700) and bad.txn == "payos-R-5"
    # không truyền link_amounts: hành vi cũ (không kiểm số tiền)
    assert payos.process_webhook(body, "k", frozenset({5}), frozenset()).action == payos.RECORD


@given(st.integers(min_value=1, max_value=10**10), st.integers(min_value=1, max_value=10**10))
def test_payos_decide_never_records_on_mismatch_property(link: int, paid: int) -> None:
    out = pa.decide_payment(
        link_status=pa.LINK_PENDING,
        link_paid_txn="",
        txn="t",
        link_amount=Decimal(link),
        paid=Decimal(paid),
    )
    assert (out == payos.RECORD) == (link == paid)


# ----------------------------------------------------------------------------- Vietinvoice


def _cfg(**values: str) -> pol.ResolvedConfig:
    return pol.ResolvedConfig("vietinvoice", pol.SANDBOX, values, ())


def test_vietinvoice_sign_in_body() -> None:
    cfg = _cfg(
        VITA_EINVOICE_TAX_CODE="0101", VITA_EINVOICE_USERNAME="u@x.vn", VITA_EINVOICE_PASSWORD="pw"
    )
    assert vi.sign_in_body(cfg) == {"taxCode": "0101", "email": "u@x.vn", "password": "pw"}
    for missing in ("VITA_EINVOICE_TAX_CODE", "VITA_EINVOICE_USERNAME", "VITA_EINVOICE_PASSWORD"):
        vals = {
            "VITA_EINVOICE_TAX_CODE": "1",
            "VITA_EINVOICE_USERNAME": "u",
            "VITA_EINVOICE_PASSWORD": "p",
        }
        vals[missing] = ""
        with pytest.raises(IntegrationRejectedError):
            vi.sign_in_body(_cfg(**vals))


def test_vietinvoice_parse_sign_in() -> None:
    assert vi.parse_sign_in({"accessToken": "T", "expiresIn": 600}, now=1000) == ("T", 1600)
    assert vi.parse_sign_in({"data": {"access_token": "T2", "expires_in": "10"}}, 5) == ("T2", 15)
    assert vi.parse_sign_in({"accessToken": "T"}, 100) == ("T", 100 + vi.DEFAULT_TOKEN_TTL)
    assert vi.parse_sign_in({"accessToken": "T", "expiresIn": "abc"}, 0)[1] == vi.DEFAULT_TOKEN_TTL
    assert vi.parse_sign_in({"accessToken": "T", "expiresIn": -50}, 0)[1] == 1  # TTL tối thiểu 1s
    with pytest.raises(IntegrationAuthError):
        vi.parse_sign_in({"success": True}, 0)
    with pytest.raises(IntegrationRejectedError):
        vi.parse_sign_in({"success": False, "message": "sai mật khẩu"}, 0)


def test_vietinvoice_token_valid_skew() -> None:
    assert vi.token_valid("t", 1000 + vi.TOKEN_SKEW + 1, 1000)
    assert not vi.token_valid("t", 1000 + vi.TOKEN_SKEW, 1000)
    assert not vi.token_valid("", 99999, 1000)
    assert vi.auth_header("t") == {"Authorization": "Bearer t"}


def test_vietinvoice_raise_for_body() -> None:
    vi.raise_for_body({"success": True})
    vi.raise_for_body({"invoiceId": "1"})
    vi.raise_for_body({"data": {"x": 1}})
    with pytest.raises(IntegrationAuthError):
        vi.raise_for_body({"success": False, "message": "Token expired"}, correlation_id="c")
    with pytest.raises(IntegrationAuthError):
        vi.raise_for_body({"error": "Unauthorized"})
    with pytest.raises(IntegrationRejectedError) as ei:
        vi.raise_for_body(
            {"errorCode": "E01", "message": "MST sai"}, status=400, correlation_id="c9"
        )
    assert type(ei.value) is IntegrationRejectedError and ei.value.correlation_id == "c9"
    with pytest.raises(IntegrationBadResponseError):
        vi.raise_for_body("x")


def test_vietinvoice_builders() -> None:
    p = {"a": "1"}
    assert vi.issue_path(signed=True) == "/invoice/create-and-sign-hsm"
    assert vi.issue_path(signed=False) == "/invoice/create"
    assert vi.issue_body(p, "k1") == {"a": "1", "idempotencyKey": "k1"}
    assert vi.issue_body(p, "k1", "C26T")["series"] == "C26T"
    assert vi.issue_body({"series": "KEEP"}, "k", "C26T")["series"] == "KEEP"
    assert vi.adjust_body("inv1", p, "k") == {
        "a": "1",
        "adjustedInvoiceId": "inv1",
        "idempotencyKey": "k",
    }
    assert vi.replace_body("inv1", p, "k") == {
        "a": "1",
        "replacedInvoiceId": "inv1",
        "idempotencyKey": "k",
    }
    assert vi.cancel_body("sai", "2026-12-10") == {
        "errAnnouceReason": "sai",
        "cancelDate": "2026-12-10",
    }


def test_vietinvoice_invoice_ref() -> None:
    assert vi.invoice_ref("abc 1/2") == "abc%201%2F2"
    for bad in ("", "a\nb", "x" * 129, "a\x00b"):
        with pytest.raises(IntegrationRejectedError):
            vi.invoice_ref(bad)


def test_vietinvoice_to_result_and_document_url() -> None:
    r = vi.to_result(
        {
            "invoiceId": "I1",
            "series": "S",
            "number": "7",
            "lookupCode": "L",
            "pdfUrl": "https://p",
            "xmlUrl": "https://x",
        }
    )
    assert r == ProviderResult("I1", "S", "7", "L", "https://p", "https://x")
    assert vi.to_result({"data": {"id": "I2"}}).invoice_id == "I2"
    assert vi.to_result({}, "FALL").invoice_id == "FALL"
    with pytest.raises(IntegrationBadResponseError):
        vi.to_result({})
    assert vi.document_url(r, "pdf") == "https://p" and vi.document_url(r, "xml") == "https://x"
    with pytest.raises(IntegrationRejectedError):
        vi.document_url(r, "docx")
    with pytest.raises(IntegrationRejectedError):
        vi.document_url(ProviderResult("I", "", "", ""), "pdf")
