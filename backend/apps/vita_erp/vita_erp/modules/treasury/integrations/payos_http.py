"""Adapter HTTP thật cho PayOS (không import frappe). Secret chỉ từ cấu hình đã phân giải."""

from __future__ import annotations

from typing import Any

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import HttpClient, IntegrationNotConfiguredError

from ..domain import payos_api as pa
from ..domain.payos import LinkRequest


class PayOSClient:
    def __init__(self, cfg: pol.ResolvedConfig, *, http: HttpClient | None = None) -> None:
        if not cfg.configured:
            raise IntegrationNotConfiguredError(
                "PayOS chưa cấu hình: thiếu " + ", ".join(cfg.missing), provider=pa.PROVIDER
            )
        self._cfg = cfg
        self._checksum = cfg.get("VITA_PAYOS_CHECKSUM_KEY")
        self._headers = pa.api_headers(
            cfg.get("VITA_PAYOS_CLIENT_ID"), cfg.get("VITA_PAYOS_API_KEY")
        )
        self._http = http or HttpClient(pa.PROVIDER, cfg.get("VITA_PAYOS_BASE_URL"), mode=cfg.mode)

    @property
    def return_url(self) -> str:
        return self._cfg.get("VITA_PAYOS_RETURN_URL")

    @property
    def cancel_url(self) -> str:
        return self._cfg.get("VITA_PAYOS_CANCEL_URL")

    def create_payment_link(self, req: LinkRequest) -> pa.PayLink:
        """Tạo lệnh thanh toán. POST không idempotent ở tầng HTTP (không retry sau khi đã gửi):
        `orderCode` do ta cấp, duy nhất: gọi lại cùng orderCode bị PayOS từ chối, không trùng."""
        body = pa.build_create_body(req, self.return_url, self.cancel_url, self._checksum)
        resp = self._http.request(
            "POST",
            pa.PATH_PAYMENT_REQUESTS,
            headers=self._headers,
            json_body=body,
            idempotent=False,
        )
        return pa.parse_create_response(
            resp.json(pa.PROVIDER),
            self._checksum,
            expect_order_code=req.order_code,
            expect_amount=req.amount,
            correlation_id=resp.correlation_id,
        )

    def get_status(self, order_code_or_link_id: str) -> pa.LinkStatus:
        ident = str(order_code_or_link_id)
        if not ident or "/" in ident or "?" in ident or " " in ident:
            raise IntegrationNotConfiguredError("Mã lệnh PayOS không hợp lệ", provider=pa.PROVIDER)
        resp = self._http.request(
            "GET", f"{pa.PATH_PAYMENT_REQUESTS}/{ident}", headers=self._headers
        )
        return pa.parse_status_response(resp.json(pa.PROVIDER), correlation_id=resp.correlation_id)

    def cancel(self, order_code: int, reason: str = "") -> pa.LinkStatus:
        body: dict[str, Any] = {"cancellationReason": reason[:200]} if reason else {}
        resp = self._http.request(
            "POST",
            f"{pa.PATH_PAYMENT_REQUESTS}/{int(order_code)}/cancel",
            headers=self._headers,
            json_body=body,
            idempotent=True,  # huỷ lặp lại là an toàn
        )
        return pa.parse_status_response(resp.json(pa.PROVIDER), correlation_id=resp.correlation_id)

    def confirm_webhook(self, url: str) -> bool:
        resp = self._http.request(
            "POST",
            pa.PATH_CONFIRM_WEBHOOK,
            headers=self._headers,
            json_body={"webhookUrl": url},
            idempotent=True,
        )
        data = resp.json(pa.PROVIDER)
        pa.envelope(data, resp.correlation_id)  # ném lỗi phân loại nếu code != 00
        return True
