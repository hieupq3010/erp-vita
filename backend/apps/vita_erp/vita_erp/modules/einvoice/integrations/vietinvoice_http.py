"""Provider HTTP thật cho Vietinvoice (không import frappe) — cài đặt Port `EInvoiceProvider`.

Mọi `IntegrationError` đổi thành `ProviderError` (mang mã gốc + correlation ID) cho máy trạng thái
`lifecycle` xử lý như lỗi nhà cung cấp: hóa đơn nháp -> ERROR, hóa đơn đã phát hành giữ nguyên trạng
thái và ghi log lỗi. Token đăng nhập được giữ trong bộ nhớ, tự đăng nhập lại khi hết hạn/bị từ chối.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    HttpClient,
    IntegrationAuthError,
    IntegrationError,
    IntegrationNotConfiguredError,
)

from ..domain import vietinvoice as v
from ..domain.provider import ProviderError, ProviderResult

DOC_MAX_BYTES = 20 * 1024 * 1024
_MIME = {"pdf": "application/pdf", "xml": "application/xml"}


class VietinvoiceHttpProvider:
    def __init__(
        self,
        cfg: pol.ResolvedConfig,
        *,
        http: HttpClient | None = None,
        signed: bool = True,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not cfg.configured:
            raise ProviderError("Vietinvoice chưa cấu hình: thiếu " + ", ".join(cfg.missing))
        self._cfg = cfg
        self._signed = signed
        self._clock = clock
        self._token = ""
        self._expires = 0
        self._lock = threading.Lock()
        try:
            self._http = http or HttpClient(
                v.PROVIDER, cfg.get("VITA_EINVOICE_BASE_URL"), mode=cfg.mode
            )
        except IntegrationNotConfiguredError as e:
            raise ProviderError(f"{e.code}: {e}") from e

    # -- token -----------------------------------------------------------------------------------

    def _now(self) -> int:
        return int(self._clock())

    def _login(self) -> None:
        resp = self._http.request(
            "POST",
            v.PATH_SIGN_IN,
            json_body=v.sign_in_body(self._cfg),
            idempotent=False,
        )
        self._token, self._expires = v.parse_sign_in(
            resp.json(v.PROVIDER), self._now(), correlation_id=resp.correlation_id
        )

    def token(self, *, force: bool = False) -> str:
        with self._lock:
            if force or not v.token_valid(self._token, self._expires, self._now()):
                self._login()
            return self._token

    def _call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
        idem_key: str = "",
        idempotent: bool | None = None,
    ) -> Any:
        """Gọi API có xác thực; token bị từ chối -> đăng nhập lại và thử đúng một lần."""
        for attempt in (0, 1):
            headers = v.auth_header(self.token(force=attempt == 1))
            if idem_key:
                headers["Idempotency-Key"] = idem_key
            try:
                resp = self._http.request(
                    method,
                    path,
                    headers=headers,
                    params=params,
                    json_body=body,
                    idempotent=idempotent,
                )
                data = resp.json(v.PROVIDER)
                v.raise_for_body(data, status=resp.status, correlation_id=resp.correlation_id)
            except IntegrationAuthError:
                if attempt == 0:
                    continue
                raise
            return data
        raise AssertionError("unreachable")  # pragma: no cover

    # -- EInvoiceProvider ------------------------------------------------------------------------

    def issue(self, payload: Mapping[str, str], idempotency_key: str) -> ProviderResult:
        return self._wrap(
            lambda: v.to_result(
                self._call(
                    "POST",
                    v.issue_path(signed=self._signed),
                    body=v.issue_body(
                        payload, idempotency_key, self._cfg.get("VITA_EINVOICE_SERIES")
                    ),
                    idem_key=idempotency_key,
                    idempotent=False,
                )
            )
        )

    def adjust(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        return self._wrap(
            lambda: v.to_result(
                self._call(
                    "POST",
                    v.PATH_CREATE_SIGN,
                    body=v.adjust_body(invoice_id, payload, idempotency_key),
                    idem_key=idempotency_key,
                    idempotent=False,
                ),
                invoice_id,
            )
        )

    def replace(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        return self._wrap(
            lambda: v.to_result(
                self._call(
                    "POST",
                    v.PATH_CREATE_SIGN,
                    body=v.replace_body(invoice_id, payload, idempotency_key),
                    idem_key=idempotency_key,
                    idempotent=False,
                )
            )
        )

    def cancel(self, invoice_id: str, reason: str, cancel_date: str) -> ProviderResult:
        def run() -> ProviderResult:
            v.invoice_ref(invoice_id)
            self._call(
                "POST",
                v.PATH_CANCEL,
                params={"invoiceId": invoice_id},
                body=v.cancel_body(reason, cancel_date),
                idempotent=True,  # huỷ cùng hóa đơn hai lần là an toàn
            )
            return ProviderResult(invoice_id, "", "", "")

        return self._wrap(run)

    def lookup(self, invoice_id: str) -> ProviderResult:
        def run() -> ProviderResult:
            v.invoice_ref(invoice_id)
            data = self._call("GET", v.PATH_FIND, params={"invoiceId": invoice_id})
            return v.to_result(data, invoice_id)

        return self._wrap(run)

    def download(self, invoice_id: str, fmt: str) -> bytes:
        """Tải PDF/XML qua URL do Vietinvoice trả (chỉ cùng origin với API gốc đã cấu hình)."""

        def run() -> bytes:
            url = v.document_url(self.lookup(invoice_id), fmt)
            resp = self._http.request(
                "GET",
                url,
                headers={**v.auth_header(self.token()), "Accept": _MIME[fmt]},
                max_bytes=DOC_MAX_BYTES,
            )
            return resp.body

        return self._wrap(run)

    def check(self) -> None:
        """Kiểm tra kết nối: chỉ đăng nhập lấy token (không tạo/sửa gì). Ném IntegrationError."""
        self.token(force=True)

    @staticmethod
    def _wrap(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except ProviderError:
            raise
        except IntegrationError as e:
            raise ProviderError(f"{e.code}: {e}", correlation_id=e.correlation_id) from e
