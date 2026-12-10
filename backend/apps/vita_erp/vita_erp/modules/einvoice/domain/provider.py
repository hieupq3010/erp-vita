"""Provider Adapter HĐĐT: Protocol + MockProvider (CI) + DryRunProvider + khung Vietinvoice.

Không gọi mạng thật trong repo này: Vietinvoice nhận `transport` được tiêm vào; mặc định chặn mạng.
Secret chỉ đọc từ ENV (`VITA_EINVOICE_*`), không bao giờ ghi vào log.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from vita_erp.vita_core.errors import VitaError

from .document import Document
from .render import RenderContext, render_pdf, render_xml


class ProviderError(VitaError):
    code = "ERR_EINVOICE_PROVIDER"
    http_status = 502


@dataclass(frozen=True)
class ProviderResult:
    invoice_id: str
    series: str
    number: str
    lookup_code: str
    pdf_url: str = ""
    xml_url: str = ""


class EInvoiceProvider(Protocol):
    def issue(self, payload: Mapping[str, str], idempotency_key: str) -> ProviderResult: ...

    def adjust(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult: ...

    def replace(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult: ...

    def cancel(self, invoice_id: str, reason: str, cancel_date: str) -> ProviderResult: ...

    def lookup(self, invoice_id: str) -> ProviderResult: ...


@dataclass
class MockProvider:
    """Tất định, offline. Cùng idempotency_key -> cùng hóa đơn (không tạo trùng). `fail_next` để test lỗi."""

    series: str = "C26TMK"
    fail_next: int = 0
    calls: list[str] = field(default_factory=lambda: list[str]())
    _by_key: dict[str, ProviderResult] = field(default_factory=lambda: dict[str, ProviderResult]())
    _seq: int = 0

    def _maybe_fail(self, op: str) -> None:
        self.calls.append(op)
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ProviderError("mock provider down")

    def _new(self, key: str) -> ProviderResult:
        if key in self._by_key:
            return self._by_key[key]
        self._seq += 1
        n = f"{self._seq:07d}"
        res = ProviderResult(f"mock-{n}", self.series, n, hashlib.sha256(key.encode()).hexdigest()[:10],
                             f"https://mock.invalid/{n}.pdf", f"https://mock.invalid/{n}.xml")  # fmt: skip
        self._by_key[key] = res
        return res

    def issue(self, payload: Mapping[str, str], idempotency_key: str) -> ProviderResult:
        self._maybe_fail("issue")
        return self._new(idempotency_key)

    def adjust(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        self._maybe_fail("adjust")
        self._new(idempotency_key)
        return ProviderResult(invoice_id, self.series, "", "")

    def replace(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        self._maybe_fail("replace")
        return self._new(idempotency_key)

    def cancel(self, invoice_id: str, reason: str, cancel_date: str) -> ProviderResult:
        self._maybe_fail("cancel")
        return ProviderResult(invoice_id, "", "", "")

    def lookup(self, invoice_id: str) -> ProviderResult:
        self._maybe_fail("lookup")
        return ProviderResult(invoice_id, self.series, invoice_id.removeprefix("mock-"), "")


class DryRunProvider(MockProvider):
    """Chế độ chạy khô: như Mock nhưng id mang tiền tố dry- để không lẫn hóa đơn thật."""

    def _new(self, key: str) -> ProviderResult:
        r = super()._new(key)
        return ProviderResult(
            r.invoice_id.replace("mock-", "dry-"), r.series, r.number, r.lookup_code
        )

    def lookup(self, invoice_id: str) -> ProviderResult:
        self._maybe_fail("lookup")
        return ProviderResult(invoice_id, self.series, invoice_id.removeprefix("dry-"), "")

    def sync_sequence(self, highest_issued: int) -> None:
        """Số hóa đơn tiếp theo = số lớn nhất đã cấp (đọc từ DB) + 1: tiến trình khởi động lại không cấp trùng."""
        if highest_issued > self._seq:
            self._seq = highest_issued

    def represent(self, doc: Document, ctx: RenderContext, fmt: str) -> bytes:
        """Bản thể hiện PDF/XML sinh offline (không gọi mạng)."""
        if fmt == "pdf":
            return render_pdf(doc, ctx)
        if fmt == "xml":
            return render_xml(doc, ctx).encode("utf-8")
        raise ProviderError("format must be pdf or xml")


Transport = Callable[[str, str, Mapping[str, Any], Mapping[str, str]], Mapping[str, Any]]


def _blocked(_m: str, _u: str, _b: Mapping[str, Any], _h: Mapping[str, str]) -> Mapping[str, Any]:
    raise ProviderError("network transport not configured")


@dataclass
class VietinvoiceAdapter:
    """Khung theo tài liệu ICORP 06/2025 (sign-in -> accessToken; create-and-sign-hsm | create; find-by-id; cancel).

    Chưa gọi mạng: cần `transport` thật do tầng services tiêm khi cutover. Token cache do tầng đó giữ.
    """

    transport: Transport = _blocked
    base_url: str = field(default_factory=lambda: os.environ.get("VITA_EINVOICE_BASE_URL", ""))
    use_hsm: bool = True
    token: str = ""

    def _credentials(self) -> dict[str, str]:
        keys = ("VITA_EINVOICE_TAX_CODE", "VITA_EINVOICE_USERNAME", "VITA_EINVOICE_PASSWORD")
        values = {k: os.environ.get(k, "") for k in keys}
        if not all(values.values()):
            raise ProviderError("missing e-invoice credentials in environment")
        return {"taxCode": values[keys[0]], "email": values[keys[1]], "password": values[keys[2]]}

    def _auth(self) -> dict[str, str]:
        if not self.token:
            body = self.transport("POST", f"{self.base_url}/sign-in", self._credentials(), {})
            self.token = str(body.get("accessToken", ""))
            if not self.token:
                raise ProviderError("sign-in failed")
        return {"Authorization": f"Bearer {self.token}"}

    def _result(self, body: Mapping[str, Any]) -> ProviderResult:
        return ProviderResult(
            str(body.get("invoiceId", "")), str(body.get("series", "")), str(body.get("number", "")),
            str(body.get("lookupCode", "")), str(body.get("pdfUrl", "")),
        )  # fmt: skip

    def issue(self, payload: Mapping[str, str], idempotency_key: str) -> ProviderResult:
        path = "/invoice/create-and-sign-hsm" if self.use_hsm else "/invoice/create"
        body = {**payload, "idempotencyKey": idempotency_key}
        return self._result(self.transport("POST", f"{self.base_url}{path}", body, self._auth()))

    def adjust(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        body = {**payload, "adjustedInvoiceId": invoice_id, "idempotencyKey": idempotency_key}
        return self._result(
            self.transport(
                "POST", f"{self.base_url}/invoice/create-and-sign-hsm", body, self._auth()
            )
        )

    def replace(
        self, invoice_id: str, payload: Mapping[str, str], idempotency_key: str
    ) -> ProviderResult:
        body = {**payload, "replacedInvoiceId": invoice_id, "idempotencyKey": idempotency_key}
        return self._result(
            self.transport(
                "POST", f"{self.base_url}/invoice/create-and-sign-hsm", body, self._auth()
            )
        )

    def cancel(self, invoice_id: str, reason: str, cancel_date: str) -> ProviderResult:
        body = {"errAnnouceReason": reason, "cancelDate": cancel_date}
        self.transport(
            "POST", f"{self.base_url}/invoice/cancel?invoiceId={invoice_id}", body, self._auth()
        )
        return ProviderResult(invoice_id, "", "", "")

    def lookup(self, invoice_id: str) -> ProviderResult:
        return self._result(
            self.transport(
                "GET",
                f"{self.base_url}/invoice/find-by-id?invoiceId={invoice_id}",
                {},
                self._auth(),
            )
        )
