"""HTTP client dùng chung cho adapter tích hợp ngoài (không import frappe).

- timeout (connect, read) bắt buộc; retry backoff có giới hạn (xem `integration_policy`);
- luôn xác minh TLS; URL gốc phải https (localhost http chỉ ở SANDBOX);
- gắn `X-Request-ID` (correlation ID) và mang ID đó trong mọi lỗi;
- log đã che secret (URL query, header); KHÔNG log body;
- giới hạn kích thước phản hồi.

Test dùng thư viện `responses` ở tầng transport của `requests`: không có mạng thật.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import requests

from . import integration_policy as pol
from .errors import VitaError

log = logging.getLogger("vita.integration")

DEFAULT_TIMEOUT: tuple[float, float] = (3.5, 15.0)
DEFAULT_MAX_BYTES = 5 * 1024 * 1024


class IntegrationError(VitaError):
    """Lỗi tích hợp ngoài: luôn mang provider + correlation ID; thông điệp đã che secret."""

    code = "ERR_INTEGRATION"
    http_status = 502

    def __init__(
        self,
        message: str = "",
        *,
        provider: str = "",
        status: int | None = None,
        correlation_id: str | None = None,
    ) -> None:
        super().__init__(pol.redact_text(message)[:300], correlation_id=correlation_id)
        self.provider = provider
        self.upstream_status = status


class IntegrationNotConfiguredError(IntegrationError):
    code = "ERR_INTEGRATION_NOT_CONFIGURED"
    http_status = 503


class IntegrationAuthError(IntegrationError):
    code = "ERR_INTEGRATION_AUTH"
    http_status = 502


class IntegrationRateLimitedError(IntegrationError):
    code = "ERR_INTEGRATION_RATE_LIMITED"
    http_status = 503


class IntegrationNetworkError(IntegrationError):
    code = "ERR_INTEGRATION_NETWORK"
    http_status = 504


class IntegrationUpstreamError(IntegrationError):
    code = "ERR_INTEGRATION_UPSTREAM"
    http_status = 502


class IntegrationRejectedError(IntegrationError):
    """Nhà cung cấp từ chối yêu cầu (4xx hoặc mã lỗi trong body): lỗi của dữ liệu gửi đi."""

    code = "ERR_INTEGRATION_REJECTED"
    http_status = 422


class IntegrationBadResponseError(IntegrationError):
    code = "ERR_INTEGRATION_BAD_RESPONSE"
    http_status = 502


def error_kind(exc: IntegrationError) -> str:
    """Loại lỗi (policy.K_*) của một IntegrationError, để báo cáo kết nối."""
    if isinstance(exc, IntegrationAuthError):
        return pol.K_AUTH
    if isinstance(exc, IntegrationRateLimitedError):
        return pol.K_RATE
    if isinstance(exc, IntegrationNetworkError):
        return pol.K_NETWORK
    if isinstance(exc, IntegrationUpstreamError | IntegrationBadResponseError):
        return pol.K_UPSTREAM
    return pol.K_REJECTED


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes
    correlation_id: str

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self, provider: str = "") -> Any:
        """JSON của phản hồi; không phải JSON -> IntegrationBadResponseError (không lộ nội dung)."""
        try:
            return json.loads(self.body)
        except (ValueError, UnicodeDecodeError) as e:
            raise IntegrationBadResponseError(
                "Phản hồi không phải JSON",
                provider=provider,
                status=self.status,
                correlation_id=self.correlation_id,
            ) from e


Sleep = Callable[[float], None]
Clock = Callable[[], float]


class HttpClient:
    """Client có retry/backoff. `session` và `sleep` tiêm được để test tất định."""

    def __init__(
        self,
        provider: str,
        base_url: str,
        *,
        mode: str = pol.SANDBOX,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
        max_retries: int = 2,
        backoff_base: float = 0.5,
        backoff_cap: float = 8.0,
        session: requests.Session | None = None,
        sleep: Sleep = time.sleep,
        max_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        try:
            self.base_url = pol.validate_base_url(base_url, mode)
        except ValueError as e:
            raise IntegrationNotConfiguredError(str(e), provider=provider) from e
        self.provider = provider
        self.mode = mode
        self.timeout = timeout
        self.max_retries = max(0, min(int(max_retries), 5))
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self._session = session or requests.Session()
        self._sleep = sleep
        self.max_bytes = max_bytes

    def _same_origin(self, url: str) -> bool:
        a, b = urlsplit(url), urlsplit(self.base_url)
        base_path = b.path.rstrip("/")
        return (
            a.scheme == b.scheme
            and a.netloc == b.netloc
            and (a.path == base_path or a.path.startswith(base_path + "/"))
        )

    def url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    def request(
        self,
        method: str,
        path_or_url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        form: Mapping[str, Any] | None = None,
        idempotent: bool | None = None,
        correlation_id: str | None = None,
        max_bytes: int | None = None,
        raise_for_status: bool = True,
    ) -> HttpResponse:
        """Gửi yêu cầu. `idempotent` mặc định: True cho GET/HEAD, False cho phương thức khác."""
        method = method.upper()
        is_idem = method in ("GET", "HEAD") if idempotent is None else idempotent
        cid = pol.safe_correlation_id(correlation_id, uuid.uuid4().hex)
        full = path_or_url if path_or_url.startswith("http") else self.url(path_or_url)
        if not self._same_origin(full):
            # Không bao giờ đi tới host khác host đã cấu hình (SSRF qua URL phân trang/redirect).
            raise IntegrationRejectedError(
                "URL ngoài phạm vi nhà cung cấp", provider=self.provider, correlation_id=cid
            )
        hdrs = {"X-Request-ID": cid, "Accept": "application/json", **(headers or {})}
        cap = self.max_bytes if max_bytes is None else max_bytes
        attempt = 0
        while True:
            try:
                resp = self._once(method, full, hdrs, params, json_body, form, cap, cid)
            except requests.exceptions.RequestException as e:
                # Không idempotent: chỉ retry khi chắc chắn chưa gửi (connect timeout).
                retry_ok = isinstance(e, requests.exceptions.ConnectTimeout) or (
                    is_idem
                    and isinstance(
                        e, requests.exceptions.ConnectionError | requests.exceptions.Timeout
                    )
                )
                if retry_ok and attempt < self.max_retries:
                    self._wait(attempt, None, method, full, f"network:{type(e).__name__}", cid)
                    attempt += 1
                    continue
                raise IntegrationNetworkError(
                    f"Không kết nối được tới {self.provider} ({type(e).__name__})",
                    provider=self.provider,
                    correlation_id=cid,
                ) from e
            if (
                pol.is_retryable(status=resp.status, idempotent=is_idem)
                and attempt < self.max_retries
            ):
                ra = pol.parse_retry_after(resp.headers.get("Retry-After"))
                self._wait(attempt, ra, method, full, f"status:{resp.status}", cid)
                attempt += 1
                continue
            if raise_for_status:
                self._raise_for_status(resp, cid)
            return resp

    # -- nội bộ ---------------------------------------------------------------------------------

    def _once(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        params: Mapping[str, Any] | None,
        json_body: Any,
        form: Mapping[str, Any] | None,
        cap: int,
        cid: str,
    ) -> HttpResponse:
        started = time.monotonic()
        raw = self._session.request(
            method,
            url,
            headers=dict(headers),
            params=dict(params) if params else None,
            json=json_body,
            data=dict(form) if form else None,
            timeout=self.timeout,
            allow_redirects=False,  # redirect có thể dẫn sang host khác: coi là lỗi
            stream=True,
        )
        try:
            body = self._read(raw, cap, cid)
        finally:
            raw.close()
        elapsed = int((time.monotonic() - started) * 1000)
        log.info(
            "integration %s %s %s -> %s %dms ref=%s",
            self.provider,
            method,
            pol.redact_url(url),
            raw.status_code,
            elapsed,
            cid,
        )
        return HttpResponse(raw.status_code, dict(raw.headers), body, cid)

    def _read(self, raw: requests.Response, cap: int, cid: str) -> bytes:
        chunks: list[bytes] = []
        total = 0
        for chunk in raw.iter_content(chunk_size=16384):
            total += len(chunk)
            if total > cap:
                raise IntegrationBadResponseError(
                    "Phản hồi vượt giới hạn kích thước",
                    provider=self.provider,
                    status=raw.status_code,
                    correlation_id=cid,
                )
            chunks.append(chunk)
        return b"".join(chunks)

    def _wait(
        self, attempt: int, retry_after: float | None, method: str, url: str, why: str, cid: str
    ) -> None:
        delay = pol.backoff_delay(
            attempt, base=self.backoff_base, cap=self.backoff_cap, retry_after=retry_after
        )
        log.warning(
            "integration %s retry %d in %.2fs (%s %s %s) ref=%s",
            self.provider,
            attempt + 1,
            delay,
            method,
            pol.redact_url(url),
            why,
            cid,
        )
        self._sleep(delay)

    def _raise_for_status(self, resp: HttpResponse, cid: str) -> None:
        kind = pol.classify_status(resp.status)
        if kind == pol.K_OK:
            return
        if 300 <= resp.status < 400:
            raise IntegrationRejectedError(
                f"{self.provider} trả chuyển hướng {resp.status}",
                provider=self.provider,
                status=resp.status,
                correlation_id=cid,
            )
        hint = f"{self.provider} trả HTTP {resp.status}"
        cls: type[IntegrationError] = {
            pol.K_AUTH: IntegrationAuthError,
            pol.K_RATE: IntegrationRateLimitedError,
            pol.K_UPSTREAM: IntegrationUpstreamError,
        }.get(kind, IntegrationRejectedError)
        raise cls(hint, provider=self.provider, status=resp.status, correlation_id=cid)
