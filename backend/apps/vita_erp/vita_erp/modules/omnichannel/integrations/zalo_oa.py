"""Adapter HTTP thật cho Zalo OA API v3 (không import frappe).

- Access/refresh token tự làm mới KHI SẮP HẾT HẠN hoặc khi Zalo báo token sai (đúng một lần).
- Refresh token của Zalo dùng một lần: việc làm mới nằm trong `TokenStore.locked()` (khoá liên tiến
  trình do tầng services cấp) và đọc lại kho sau khi giữ khoá, nên hai worker không cùng tiêu thụ
  một refresh token.
- Token khởi tạo lấy từ cấu hình (`ZALO_OA_REFRESH_TOKEN`) chỉ dùng khi kho còn trống.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from typing import Any, Protocol

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import (
    HttpClient,
    IntegrationError,
    IntegrationNotConfiguredError,
)

from ..domain import zalo_oa as z
from ..domain.adapters import ZALO, InboundMessage, SendResult, ZaloAdapter


class TokenStore(Protocol):
    def locked(self) -> AbstractContextManager[None]:
        """Khoá liên tiến trình: chỉ một worker làm mới token tại một thời điểm."""
        ...

    def load(self) -> z.TokenSet | None: ...

    def save(self, tokens: z.TokenSet) -> None: ...


class MemoryTokenStore:
    """Kho trong bộ nhớ (test/dev). Khoá luồng đủ cho test; production dùng kho DB."""

    def __init__(self, tokens: z.TokenSet | None = None) -> None:
        import threading

        self._tokens = tokens
        self._lock = threading.RLock()
        self.saves = 0

    def locked(self) -> AbstractContextManager[None]:
        return _LockCtx(self._lock)

    def load(self) -> z.TokenSet | None:
        return self._tokens

    def save(self, tokens: z.TokenSet) -> None:
        self._tokens = tokens
        self.saves += 1


class _LockCtx:
    def __init__(self, lock: Any) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        self._lock.acquire()

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()


class ZaloOAClient:
    def __init__(
        self,
        cfg: pol.ResolvedConfig,
        store: TokenStore,
        *,
        api: HttpClient | None = None,
        oauth: HttpClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._cfg = cfg
        self._store = store
        self._clock = clock
        self._app_id = cfg.get("ZALO_APP_ID")
        self._app_secret = cfg.get("ZALO_APP_SECRET")
        self._api = api or HttpClient(z.PROVIDER, cfg.get("ZALO_OA_API_BASE"), mode=cfg.mode)
        self._oauth = oauth or HttpClient(z.PROVIDER, cfg.get("ZALO_OAUTH_BASE"), mode=cfg.mode)

    # -- token -----------------------------------------------------------------------------------

    def _now(self) -> int:
        return int(self._clock())

    def _seed(self) -> z.TokenSet | None:
        refresh = self._cfg.get("ZALO_OA_REFRESH_TOKEN")
        access = self._cfg.get("ZALO_OA_ACCESS_TOKEN")
        if not refresh and not access:
            return None
        # token khởi tạo không rõ hạn: coi như sắp hết để lần đầu làm mới nếu có refresh token
        return z.TokenSet(access, refresh, 0 if refresh else self._now() + 3600)

    def _current(self) -> z.TokenSet | None:
        return self._store.load() or self._seed()

    def access_token(self, *, force: bool = False, stale: str = "") -> str:
        """Access token còn hạn; làm mới (có khoá) nếu cần. `stale` = token vừa bị Zalo từ chối."""
        cur = self._current()
        if not force and not z.needs_refresh(cur, self._now()):
            assert cur is not None
            return cur.access_token
        with self._store.locked():
            cur = self._current()  # đọc lại sau khi giữ khoá: worker khác có thể đã làm mới
            if cur is not None and not z.needs_refresh(cur, self._now()):
                if not force or cur.access_token != stale:
                    return cur.access_token
            if cur is None or not cur.refresh_token:
                raise IntegrationNotConfiguredError(
                    "Chưa có refresh token Zalo OA", provider=z.PROVIDER
                )
            new = self._refresh(cur.refresh_token)
            self._store.save(new)
            return new.access_token

    def _refresh(self, refresh_token: str) -> z.TokenSet:
        resp = self._oauth.request(
            "POST",
            z.PATH_TOKEN,
            headers=z.refresh_headers(self._app_secret),
            form=z.build_refresh_form(self._app_id, refresh_token),
            idempotent=False,
        )
        return z.parse_token_response(
            resp.json(z.PROVIDER), self._now(), correlation_id=resp.correlation_id
        )

    # -- gọi API ---------------------------------------------------------------------------------

    def _call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        idempotent: bool | None = None,
    ) -> Any:
        token = self.access_token()
        for attempt in (0, 1):
            resp = self._api.request(
                method,
                path,
                headers=z.api_headers(token),
                params=params,
                json_body=json_body,
                idempotent=idempotent,
            )
            data = resp.json(z.PROVIDER)
            try:
                z.raise_for_error(data, correlation_id=resp.correlation_id)
            except IntegrationError as e:
                if attempt == 0 and z.is_token_error(e):
                    token = self.access_token(force=True, stale=token)
                    continue
                raise
            return data
        raise AssertionError("unreachable")  # pragma: no cover

    def send_text(self, user_id: str, text: str) -> SendResult:
        data = self._call("POST", z.PATH_SEND_CS, json_body=z.build_text_message(user_id, text))
        return z.parse_send_response(data)

    def recent_chat(self, since: int, count: int = 20) -> Sequence[InboundMessage]:
        data = self._call("GET", z.PATH_RECENT_CHAT, params=z.recent_chat_params(0, count))
        return z.parse_recent_chat(data, app_id=self._app_id, since=since)

    def oa_info(self) -> dict[str, Any]:
        data = self._call("GET", z.PATH_OA_INFO)
        inner: Any = data.get("data")
        return dict(inner) if isinstance(inner, dict) else {}  # pyright: ignore[reportUnknownArgumentType]


class ZaloOAChannelAdapter:
    """ChannelAdapter đầy đủ: verify/parse dùng bản thuần, gửi/poll dùng HTTP thật."""

    channel = ZALO

    def __init__(self, cfg: pol.ResolvedConfig, client: ZaloOAClient) -> None:
        self._base = ZaloAdapter(app_id=cfg.get("ZALO_APP_ID"), oa_secret=cfg.get("ZALO_OA_SECRET"))
        self._client = client

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return self._base.verify(headers, raw_body)

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        return self._base.parse(raw_body)

    def poll(self, since: int) -> Sequence[InboundMessage]:
        return self._client.recent_chat(since)

    def send(self, external_user_id: str, text: str) -> SendResult:
        try:
            return self._client.send_text(external_user_id, text)
        except IntegrationError as e:
            return SendResult(False, error=f"{e.code}:{e.correlation_id or ''}")
