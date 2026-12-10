"""Adapter HTTP thật `ZaloMiniAppAuthAdapter` (không import frappe).

Quy ước lỗi theo Port: Zalo từ chối token/code -> None (không cấp token); chưa cấu hình, hết giờ,
lỗi mạng hoặc Zalo lỗi hệ thống -> `ZaloAuthUnavailableError` (fail-closed, không suy ra danh tính).
"""

from __future__ import annotations

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    HttpClient,
    IntegrationAuthError,
    IntegrationError,
    IntegrationRejectedError,
)

from ..domain import zalo_openapi as zo
from ..domain.errors import ZaloAuthUnavailableError
from ..domain.zalo_auth import ZaloIdentity

PROVIDER = "zalo"


class HttpZaloMiniAppAuthAdapter:
    def __init__(
        self,
        cfg: pol.ResolvedConfig,
        *,
        graph: HttpClient | None = None,
        oauth: HttpClient | None = None,
    ) -> None:
        self._app_id = cfg.get("ZALO_APP_ID")
        self._app_secret = cfg.get("ZALO_APP_SECRET")
        self._ready = bool(self._app_id and self._app_secret)
        self._graph = graph
        self._oauth = oauth
        self._cfg = cfg

    def _require(self) -> None:
        if not self._ready:
            raise ZaloAuthUnavailableError("Chưa cấu hình xác minh Zalo Mini App")

    def _graph_client(self) -> HttpClient:
        if self._graph is None:
            self._graph = HttpClient(
                PROVIDER, self._cfg.get("ZALO_GRAPH_BASE"), mode=self._cfg.mode
            )
        return self._graph

    def _oauth_client(self) -> HttpClient:
        if self._oauth is None:
            self._oauth = HttpClient(
                PROVIDER, self._cfg.get("ZALO_OAUTH_BASE"), mode=self._cfg.mode
            )
        return self._oauth

    def _me(self, access_token: str) -> ZaloIdentity | None:
        resp = self._graph_client().request(
            "GET",
            zo.PATH_ME,
            headers=zo.me_headers(self._app_secret, access_token),
            params={"fields": zo.ME_FIELDS},
            raise_for_status=False,
        )
        if resp.status in (401, 403):
            return None  # Zalo từ chối chính token này
        if resp.status >= 400:
            raise ZaloAuthUnavailableError(f"Zalo trả HTTP {resp.status}")
        return zo.parse_me(resp.json(PROVIDER))

    def verify_access_token(self, access_token: str) -> ZaloIdentity | None:
        self._require()
        try:
            return self._me(access_token)
        except IntegrationAuthError:
            return None
        except IntegrationError as e:
            raise ZaloAuthUnavailableError(f"Không xác minh được Zalo ({e.code})") from e

    def exchange_oauth_code(self, code: str, code_verifier: str) -> ZaloIdentity | None:
        self._require()
        try:
            form = zo.code_exchange_form(self._app_id, code, code_verifier)
        except ValueError:
            return None
        try:
            resp = self._oauth_client().request(
                "POST",
                zo.PATH_CODE,
                headers=zo.code_exchange_headers(self._app_secret),
                form=form,
                idempotent=False,
                raise_for_status=False,
            )
            if resp.status in (400, 401, 403):
                return None  # code/verifier bị Zalo từ chối
            if resp.status >= 400:
                raise ZaloAuthUnavailableError(f"Zalo trả HTTP {resp.status}")
            token = zo.parse_code_exchange(resp.json(PROVIDER))
            return None if token is None else self._me(token)
        except IntegrationRejectedError:
            return None
        except IntegrationError as e:
            raise ZaloAuthUnavailableError(f"Không xác minh được Zalo ({e.code})") from e


def build_adapter(cfg: pol.ResolvedConfig) -> HttpZaloMiniAppAuthAdapter:
    return HttpZaloMiniAppAuthAdapter(cfg)
