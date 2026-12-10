"""Chính sách tích hợp ngoài (thuần, không I/O, không import frappe).

Gồm: chế độ SANDBOX/PRODUCTION, đặc tả khoá cấu hình từng nhà cung cấp, cách phân giải cấu hình
(thiếu cấu hình KHÔNG làm crash: trả danh sách khoá còn thiếu), phân loại lỗi HTTP, lịch retry
backoff có giới hạn, kiểm URL gốc và mô hình báo cáo "Kiểm tra kết nối" (đã che secret).

Quy ước khoá: tên đầy đủ ở PRODUCTION (vd `VITA_PAYOS_API_KEY`), thêm hậu tố `_SANDBOX` ở SANDBOX.
Hai bộ khoá tách bạch: chế độ SANDBOX không bao giờ đọc khoá production.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlsplit

from .observability import redact

SANDBOX: Final = "SANDBOX"
PRODUCTION: Final = "PRODUCTION"
MODES: Final = (SANDBOX, PRODUCTION)
MODE_KEY: Final = "vita_integration_mode"

# Trạng thái báo cáo kiểm tra kết nối
ST_OK: Final = "OK"
ST_NOT_CONFIGURED: Final = "NOT_CONFIGURED"
ST_MODULE_DISABLED: Final = "MODULE_DISABLED"
ST_AUTH_FAILED: Final = "AUTH_FAILED"
ST_UNREACHABLE: Final = "UNREACHABLE"
ST_RATE_LIMITED: Final = "RATE_LIMITED"
ST_ERROR: Final = "ERROR"
STATUSES: Final = (
    ST_OK,
    ST_NOT_CONFIGURED,
    ST_MODULE_DISABLED,
    ST_AUTH_FAILED,
    ST_UNREACHABLE,
    ST_RATE_LIMITED,
    ST_ERROR,
)

# Loại lỗi HTTP
K_AUTH: Final = "AUTH"
K_RATE: Final = "RATE_LIMIT"
K_UPSTREAM: Final = "UPSTREAM"
K_REJECTED: Final = "REJECTED"
K_NETWORK: Final = "NETWORK"
K_OK: Final = "OK"

RETRY_STATUSES: Final = frozenset({429, 502, 503, 504})
RETRY_AFTER_CAP_SECONDS: Final = 30.0


def redact_text(text: str) -> str:
    """Che secret/PII trong chuỗi tự do (dùng bộ che chung của observability)."""
    return str(redact(text))


_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]")
_LOCAL_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1"})


def parse_mode(raw: Any) -> str:
    """Giá trị lạ/rỗng -> SANDBOX (an toàn mặc định). Chỉ đúng `PRODUCTION` mới bật production."""
    text = str(raw or "").strip().upper()
    return PRODUCTION if text == PRODUCTION else SANDBOX


@dataclass(frozen=True)
class FieldSpec:
    name: str  # tên khoá PRODUCTION (env/frappe.conf)
    label: str
    secret: bool = False
    required: bool = True
    default: str = ""  # mặc định khi thiếu (vd base URL công khai); rỗng = không có mặc định


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    modules: tuple[str, ...]
    fields: tuple[FieldSpec, ...]
    mode_key: str = ""  # ghi đè chế độ riêng cho nhà cung cấp (rỗng = dùng chế độ chung)
    doc: str = ""


def env_name(spec_field: FieldSpec, mode: str) -> str:
    return spec_field.name if mode == PRODUCTION else f"{spec_field.name}_SANDBOX"


@dataclass(frozen=True)
class ResolvedConfig:
    provider: str
    mode: str
    values: Mapping[str, str]
    missing: tuple[str, ...]  # TÊN khoá còn thiếu (không bao giờ chứa giá trị)

    @property
    def configured(self) -> bool:
        return not self.missing

    def get(self, name: str) -> str:
        return self.values.get(name, "")


def resolve_config(
    spec: ProviderSpec, mode: str, lookup: Callable[[str], str | None]
) -> ResolvedConfig:
    """Đọc từng khoá qua `lookup(tên_khoá_theo_chế_độ)`; khoá bắt buộc thiếu vào `missing`."""
    values: dict[str, str] = {}
    missing: list[str] = []
    for f in spec.fields:
        raw = (lookup(env_name(f, mode)) or "").strip()
        value = raw or f.default
        values[f.name] = value
        if f.required and not value:
            missing.append(env_name(f, mode))
    return ResolvedConfig(spec.id, mode, values, tuple(missing))


def provider_mode(spec: ProviderSpec, global_mode: Any, override: Any = None) -> str:
    """Chế độ riêng của nhà cung cấp (nếu có) thắng chế độ chung; cùng quy tắc `parse_mode`."""
    if spec.mode_key and str(override or "").strip():
        return parse_mode(override)
    return parse_mode(global_mode)


def validate_base_url(url: str, mode: str) -> str:
    """URL gốc phải là https (http chỉ cho localhost ở SANDBOX, phục vụ máy chủ giả khi phát triển).

    Cấm userinfo (`user:pass@host`) và chuỗi rỗng. Trả URL đã bỏ dấu `/` cuối.
    """
    text = (url or "").strip()
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password:
        raise ValueError("base url không hợp lệ")
    if parts.scheme == "https":
        return text.rstrip("/")
    if parts.scheme == "http" and mode == SANDBOX and host in _LOCAL_HOSTS:
        return text.rstrip("/")
    raise ValueError("base url phải là https")


def classify_status(status: int) -> str:
    if 200 <= status < 300:
        return K_OK
    if status in (401, 403):
        return K_AUTH
    if status == 429:
        return K_RATE
    if status >= 500:
        return K_UPSTREAM
    return K_REJECTED


def is_retryable(*, status: int | None, idempotent: bool, connect_failure: bool = False) -> bool:
    """Retry: 429/502/503/504; lỗi kết nối chưa gửi được (connect timeout/refused).

    Yêu cầu không idempotent (POST tạo mới) chỉ retry khi chắc chắn chưa tới máy chủ (429 hoặc lỗi
    kết nối); 502/503/504 có thể đã xử lý một phần nên chỉ retry khi `idempotent`.
    """
    if connect_failure:
        return True
    if status is None:
        return False
    if status == 429:
        return True
    return idempotent and status in RETRY_STATUSES


def backoff_delay(
    attempt: int,
    *,
    base: float = 0.5,
    cap: float = 8.0,
    retry_after: float | None = None,
    jitter: float = 1.0,
) -> float:
    """Giây chờ trước lần thử `attempt` (0 = lần retry đầu). Mũ 2, trần `cap`; `Retry-After` được
    tôn trọng nhưng không quá `RETRY_AFTER_CAP_SECONDS`. `jitter` trong (0, 1]: hệ số ngẫu nhiên."""
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    delay = min(cap, base * (2**attempt)) * min(1.0, max(0.0, jitter))
    if retry_after is not None and retry_after > 0:
        delay = max(delay, min(retry_after, RETRY_AFTER_CAP_SECONDS))
    return delay


def parse_retry_after(value: str | None) -> float | None:
    """`Retry-After` dạng số giây (không hỗ trợ dạng ngày HTTP: bỏ qua, dùng backoff)."""
    if value is None:
        return None
    text = value.strip()
    if not text.isdigit():
        return None
    return float(int(text))


def safe_correlation_id(raw: str | None, fallback: str) -> str:
    """ID tương quan gửi sang nhà cung cấp: chỉ [A-Za-z0-9._-], tối đa 64 ký tự."""
    cleaned = _SAFE_ID.sub("", raw or "")[:64]
    return cleaned or fallback


def redact_url(url: str) -> str:
    """Che token/secret trong query string và userinfo trước khi ghi log."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    netloc = host + (f":{parts.port}" if parts.port else "")
    query = redact_text(parts.query) if parts.query else ""
    out = f"{parts.scheme}://{netloc}{parts.path}"
    return f"{out}?{query}" if query else out


def redact_headers(headers: Mapping[str, str]) -> dict[str, Any]:
    return dict(redact(dict(headers)))


@dataclass(frozen=True)
class ConnectionReport:
    """Kết quả "Kiểm tra kết nối": trung thực, không có secret."""

    provider: str
    mode: str
    status: str
    ok: bool
    reason: str
    latency_ms: int = 0
    missing: tuple[str, ...] = ()
    correlation_id: str = ""
    checked: tuple[str, ...] = field(
        default_factory=tuple
    )  # các bước đã chạy (vd "token", "oa_info")

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "mode": self.mode,
            "status": self.status,
            "ok": self.ok,
            "reason": redact_text(self.reason)[:300],
            "latency_ms": self.latency_ms,
            "missing": list(self.missing),
            "correlation_id": self.correlation_id,
            "checked": list(self.checked),
        }


def not_configured_report(cfg: ResolvedConfig, correlation_id: str = "") -> ConnectionReport:
    names = ", ".join(cfg.missing)
    return ConnectionReport(
        cfg.provider,
        cfg.mode,
        ST_NOT_CONFIGURED,
        False,
        f"Chưa cấu hình ({cfg.mode}): thiếu {names}",
        missing=cfg.missing,
        correlation_id=correlation_id,
    )


def kind_to_status(kind: str) -> str:
    """Loại lỗi HTTP -> trạng thái báo cáo."""
    return {
        K_AUTH: ST_AUTH_FAILED,
        K_RATE: ST_RATE_LIMITED,
        K_NETWORK: ST_UNREACHABLE,
        K_UPSTREAM: ST_ERROR,
        K_REJECTED: ST_ERROR,
    }.get(kind, ST_ERROR)


# --- Đặc tả nhà cung cấp -------------------------------------------------------------------------

ZALO: Final = ProviderSpec(
    "zalo",
    "Zalo OA & Mini App",
    ("mod_omnichannel", "mod_portal_miniapp"),
    (
        FieldSpec("ZALO_APP_ID", "App ID"),
        FieldSpec("ZALO_APP_SECRET", "App Secret", secret=True),
        FieldSpec("ZALO_OA_SECRET", "OA Secret Key (xác thực webhook)", secret=True),
        FieldSpec(
            "ZALO_OA_REFRESH_TOKEN", "Refresh token OA (khởi tạo)", secret=True, required=False
        ),
        FieldSpec(
            "ZALO_OA_ACCESS_TOKEN", "Access token OA (khởi tạo)", secret=True, required=False
        ),
        FieldSpec(
            "ZALO_OA_API_BASE", "API gốc OA", required=False, default="https://openapi.zalo.me"
        ),
        FieldSpec(
            "ZALO_OAUTH_BASE", "API gốc OAuth", required=False, default="https://oauth.zaloapp.com"
        ),
        FieldSpec(
            "ZALO_GRAPH_BASE", "API gốc Open API", required=False, default="https://graph.zalo.me"
        ),
    ),
    doc="Zalo OA API v3 (gửi/nhận tin, làm mới token) và xác minh Mini App.",
)
META: Final = ProviderSpec(
    "meta",
    "Meta (Facebook)",
    ("mod_omnichannel",),
    (
        FieldSpec("META_APP_ID", "App ID"),
        FieldSpec("META_APP_SECRET", "App Secret", secret=True),
        FieldSpec("META_VERIFY_TOKEN", "Verify token webhook", secret=True),
        FieldSpec("META_PAGE_ID", "Page ID"),
        FieldSpec("META_PAGE_ACCESS_TOKEN", "Page access token", secret=True),
        FieldSpec("META_AD_ACCOUNT_ID", "Ad account ID (Ads insights)", required=False),
        FieldSpec("META_GRAPH_VERSION", "Phiên bản Graph API", required=False, default="v23.0"),
        FieldSpec(
            "META_GRAPH_BASE", "API gốc Graph", required=False, default="https://graph.facebook.com"
        ),
    ),
    doc="Graph API: Posts, Comments, Inbox, Ads insights; webhook hub.challenge + chữ ký X-Hub.",
)
PAYOS: Final = ProviderSpec(
    "payos",
    "PayOS",
    ("mod_treasury",),
    (
        FieldSpec("VITA_PAYOS_CLIENT_ID", "Client ID"),
        FieldSpec("VITA_PAYOS_API_KEY", "API Key", secret=True),
        FieldSpec("VITA_PAYOS_CHECKSUM_KEY", "Checksum Key", secret=True),
        FieldSpec(
            "VITA_PAYOS_BASE_URL",
            "API gốc PayOS",
            required=False,
            default="https://api-merchant.payos.vn",
        ),
        FieldSpec("VITA_PAYOS_RETURN_URL", "URL quay lại sau thanh toán", required=False),
        FieldSpec("VITA_PAYOS_CANCEL_URL", "URL khi huỷ thanh toán", required=False),
    ),
    doc="Link thanh toán QR, tra cứu trạng thái, webhook HMAC-SHA256.",
)
VIETINVOICE: Final = ProviderSpec(
    "vietinvoice",
    "Vietinvoice",
    ("mod_einvoice",),
    (
        FieldSpec("VITA_EINVOICE_BASE_URL", "API gốc Vietinvoice"),
        FieldSpec("VITA_EINVOICE_TAX_CODE", "Mã số thuế"),
        FieldSpec("VITA_EINVOICE_USERNAME", "Tài khoản", secret=True),
        FieldSpec("VITA_EINVOICE_PASSWORD", "Mật khẩu", secret=True),
        FieldSpec("VITA_EINVOICE_SERIES", "Ký hiệu hóa đơn", required=False),
    ),
    doc="Đăng nhập lấy token, phát hành/điều chỉnh/thay thế/hủy, tải PDF/XML.",
)
PROVIDERS: Final[tuple[ProviderSpec, ...]] = (ZALO, META, PAYOS, VIETINVOICE)
_BY_ID: Final[Mapping[str, ProviderSpec]] = {p.id: p for p in PROVIDERS}


def get_provider_spec(provider: str) -> ProviderSpec:
    spec = _BY_ID.get(provider)
    if spec is None:
        raise KeyError(provider)
    return spec
