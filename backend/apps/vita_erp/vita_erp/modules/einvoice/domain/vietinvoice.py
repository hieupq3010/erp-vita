"""Vietinvoice REST: dựng body, parse phản hồi, hạn token (thuần, không I/O, không import frappe).

Đường dẫn theo tài liệu ICORP 06/2025 (khung `VietinvoiceAdapter` đã có); tên trường phản hồi đọc
cả ở gốc lẫn trong `data`. Chưa kiểm chứng với máy chủ Vietinvoice thật.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final
from urllib.parse import quote

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    IntegrationAuthError,
    IntegrationBadResponseError,
    IntegrationRejectedError,
)

from .provider import ProviderResult

PROVIDER: Final = "vietinvoice"
PATH_SIGN_IN: Final = "/sign-in"
PATH_CREATE_SIGN: Final = "/invoice/create-and-sign-hsm"
PATH_CREATE_DRAFT: Final = "/invoice/create"
PATH_CANCEL: Final = "/invoice/cancel"
PATH_FIND: Final = "/invoice/find-by-id"
DEFAULT_TOKEN_TTL: Final = 3000  # giây, khi máy chủ không báo hạn
TOKEN_SKEW: Final = 60
FORMATS: Final = frozenset({"pdf", "xml"})
_AUTH_WORDS: Final = ("token", "unauthor", "expired", "hết hạn", "đăng nhập")


def sign_in_body(cfg: pol.ResolvedConfig) -> dict[str, str]:
    """Thông tin đăng nhập; thiếu thông tin -> IntegrationRejectedError (không gọi mạng)."""
    tax, user, pwd = (
        cfg.get("VITA_EINVOICE_TAX_CODE"),
        cfg.get("VITA_EINVOICE_USERNAME"),
        cfg.get("VITA_EINVOICE_PASSWORD"),
    )
    if not (tax and user and pwd):
        raise IntegrationRejectedError("Thiếu thông tin đăng nhập Vietinvoice", provider=PROVIDER)
    return {"taxCode": tax, "email": user, "password": pwd}


def _unwrap(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise IntegrationBadResponseError("Phản hồi Vietinvoice sai định dạng", provider=PROVIDER)
    obj: dict[str, Any] = body  # pyright: ignore[reportUnknownVariableType]
    inner: Any = obj.get("data")
    if isinstance(inner, dict):
        merged: dict[str, Any] = {**obj, **inner}  # pyright: ignore[reportUnknownVariableType]
        return merged
    return obj


def raise_for_body(body: Any, *, status: int = 200, correlation_id: str | None = None) -> None:
    """Phản hồi báo lỗi trong body (`success=false` hoặc có `error`) -> lỗi phân loại."""
    obj = _unwrap(body)
    failed = obj.get("success") is False or bool(obj.get("error") or obj.get("errorCode"))
    if not failed:
        return
    text = str(obj.get("message") or obj.get("error") or obj.get("errorCode") or "")[:150]
    cls = (
        IntegrationAuthError
        if any(w in text.lower() for w in _AUTH_WORDS)
        else IntegrationRejectedError
    )
    raise cls(
        f"Vietinvoice từ chối: {text}",
        provider=PROVIDER,
        status=status,
        correlation_id=correlation_id,
    )


def parse_sign_in(body: Any, now: int, *, correlation_id: str | None = None) -> tuple[str, int]:
    """(access token, epoch hết hạn). Không có token -> lỗi xác thực."""
    raise_for_body(body, correlation_id=correlation_id)
    obj = _unwrap(body)
    token = str(obj.get("accessToken") or obj.get("access_token") or "")
    if not token:
        raise IntegrationAuthError(
            "Vietinvoice không trả accessToken", provider=PROVIDER, correlation_id=correlation_id
        )
    try:
        ttl = int(obj.get("expiresIn") or obj.get("expires_in") or DEFAULT_TOKEN_TTL)
    except (TypeError, ValueError):
        ttl = DEFAULT_TOKEN_TTL
    return token, now + max(ttl, 1)


def token_valid(token: str, expires_at: int, now: int) -> bool:
    return bool(token) and expires_at - now > TOKEN_SKEW


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def issue_path(*, signed: bool) -> str:
    """Phát hành chính thức (ký HSM) hoặc nháp (chưa ký)."""
    return PATH_CREATE_SIGN if signed else PATH_CREATE_DRAFT


def issue_body(
    payload: Mapping[str, str], idempotency_key: str, series: str = ""
) -> dict[str, Any]:
    body: dict[str, Any] = {**payload, "idempotencyKey": idempotency_key}
    if series and "series" not in body:
        body["series"] = series
    return body


def adjust_body(
    invoice_id: str, payload: Mapping[str, str], idempotency_key: str
) -> dict[str, Any]:
    return {**payload, "adjustedInvoiceId": invoice_id, "idempotencyKey": idempotency_key}


def replace_body(
    invoice_id: str, payload: Mapping[str, str], idempotency_key: str
) -> dict[str, Any]:
    return {**payload, "replacedInvoiceId": invoice_id, "idempotencyKey": idempotency_key}


def cancel_body(reason: str, cancel_date: str) -> dict[str, str]:
    return {"errAnnouceReason": reason, "cancelDate": cancel_date}


def invoice_ref(invoice_id: str) -> str:
    """Mã hóa id an toàn để đưa vào query; id rỗng/ký tự điều khiển bị từ chối."""
    if not invoice_id or any(ord(c) < 32 for c in invoice_id) or len(invoice_id) > 128:
        raise IntegrationRejectedError("invoiceId không hợp lệ", provider=PROVIDER)
    return quote(invoice_id, safe="")


def to_result(body: Any, fallback_id: str = "") -> ProviderResult:
    """Kết quả hóa đơn; `invoiceId` rỗng và không có `fallback_id` -> lỗi (không tin phản hồi)."""
    obj = _unwrap(body)
    inv = str(obj.get("invoiceId") or obj.get("id") or fallback_id)
    if not inv:
        raise IntegrationBadResponseError("Vietinvoice không trả invoiceId", provider=PROVIDER)
    return ProviderResult(
        inv,
        str(obj.get("series") or ""),
        str(obj.get("number") or ""),
        str(obj.get("lookupCode") or ""),
        str(obj.get("pdfUrl") or ""),
        str(obj.get("xmlUrl") or ""),
    )


def document_url(result: ProviderResult, fmt: str) -> str:
    if fmt not in FORMATS:
        raise IntegrationRejectedError("Định dạng phải là pdf hoặc xml", provider=PROVIDER)
    url = result.pdf_url if fmt == "pdf" else result.xml_url
    if not url:
        raise IntegrationRejectedError(f"Hóa đơn chưa có tệp {fmt}", provider=PROVIDER)
    return url
