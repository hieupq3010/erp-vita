"""Adapter HTTP thật cho Meta Graph API (không import frappe).

Mọi gọi Graph kèm `appsecret_proof`. `paging.next` chỉ được theo khi cùng origin Graph đã cấu hình
và tối đa `MAX_PAGES` trang. Đồng bộ: Posts, Comments, Inbox (Messenger), Ads insights.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from vita_erp.vita_core import integration_policy as pol
from vita_erp.vita_core.integration_http import HttpClient, IntegrationError

from ..domain import meta_graph as g
from ..domain.adapters import FACEBOOK, InboundMessage, MetaAdapter, SendResult


class MetaGraphClient:
    def __init__(self, cfg: pol.ResolvedConfig, *, http: HttpClient | None = None) -> None:
        self._cfg = cfg
        self._secret = cfg.get("META_APP_SECRET")
        self._token = cfg.get("META_PAGE_ACCESS_TOKEN")
        self._page = g.check_id(cfg.get("META_PAGE_ID"), "page id")
        self._version = g.check_version(cfg.get("META_GRAPH_VERSION"))
        self._http = http or HttpClient(g.PROVIDER, cfg.get("META_GRAPH_BASE"), mode=cfg.mode)

    @property
    def page_id(self) -> str:
        return self._page

    def _get(self, path: str, params: Mapping[str, Any]) -> tuple[Any, str]:
        merged = {**params, **g.auth_params(self._token, self._secret)}
        resp = self._http.request("GET", f"{self._version}/{path.lstrip('/')}", params=merged)
        data = resp.json(g.PROVIDER)
        g.raise_for_error(data, status=resp.status, correlation_id=resp.correlation_id)
        return data, g.next_url_of(data)

    def _pages(
        self, path: str, params: Mapping[str, Any], limit_pages: int = g.MAX_PAGES
    ) -> list[Any]:
        data, nxt = self._get(path, params)
        pages = [data]
        while nxt and len(pages) < limit_pages:
            safe = g.same_graph_next(nxt, self._http.base_url)
            if safe is None:
                break
            resp = self._http.request("GET", safe)  # `next` đã chứa access_token/proof của Graph
            data = resp.json(g.PROVIDER)
            g.raise_for_error(data, status=resp.status, correlation_id=resp.correlation_id)
            pages.append(data)
            nxt = g.next_url_of(data)
        return pages

    def page_info(self) -> dict[str, Any]:
        data, _ = self._get(self._page, {"fields": "id,name"})
        return {"id": str(data.get("id") or ""), "name": str(data.get("name") or "")}

    def posts(self, limit: int = 25) -> tuple[g.FbPost, ...]:
        pages = self._pages(
            f"{self._page}/posts", {"fields": g.POST_FIELDS, "limit": min(limit, 100)}
        )
        return tuple(p for d in pages for p in g.parse_posts(d))

    def comments(self, post_id: str, limit: int = 50) -> tuple[g.FbComment, ...]:
        g.check_id(post_id, "post id")
        pages = self._pages(
            f"{post_id}/comments",
            {
                "fields": g.COMMENT_FIELDS,
                "limit": min(limit, 100),
                "order": "reverse_chronological",
            },
        )
        return tuple(c for d in pages for c in g.parse_comments(d, post_id))

    def inbox(self, since: int) -> tuple[InboundMessage, ...]:
        pages = self._pages(
            f"{self._page}/conversations",
            {"fields": g.CONVERSATION_FIELDS, "platform": "messenger", "limit": 25},
            limit_pages=2,
        )
        return tuple(m for d in pages for m in g.parse_conversations(d, self._page, since))

    def new_comments(self, since: int, posts_limit: int = 5) -> tuple[InboundMessage, ...]:
        out: list[InboundMessage] = []
        for post in self.posts(posts_limit)[:posts_limit]:
            out.extend(g.comments_to_inbound(self.comments(post.post_id), self._page, since))
        return tuple(out)

    def insights(
        self, date_preset: str = "last_7d", level: str = "campaign"
    ) -> tuple[g.AdInsight, ...]:
        act, preset, lvl = g.check_insight_params(
            self._cfg.get("META_AD_ACCOUNT_ID"), date_preset, level
        )
        pages = self._pages(
            f"{act}/insights",
            {"fields": g.INSIGHT_FIELDS, "date_preset": preset, "level": lvl, "limit": 100},
        )
        return tuple(i for d in pages for i in g.parse_insights(d))

    def send(self, psid: str, text: str) -> SendResult:
        merged = g.auth_params(self._token, self._secret)
        resp = self._http.request(
            "POST",
            f"{self._version}/{self._page}/messages",
            params=merged,
            json_body=g.build_send_message(psid, text),
            idempotent=False,
        )
        return g.parse_send_response(resp.json(g.PROVIDER), correlation_id=resp.correlation_id)


class MetaChannelAdapter:
    channel = FACEBOOK

    def __init__(self, cfg: pol.ResolvedConfig, client: MetaGraphClient) -> None:
        self._base = MetaAdapter(app_secret=cfg.get("META_APP_SECRET"))
        self._client = client

    def verify(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        return self._base.verify(headers, raw_body)

    def parse(self, raw_body: bytes) -> Sequence[InboundMessage]:
        return self._base.parse(raw_body)

    def poll(self, since: int) -> Sequence[InboundMessage]:
        """`since` là epoch giây. Gộp Inbox + bình luận mới của khách."""
        return (*self._client.inbox(since), *self._client.new_comments(since))

    def send(self, external_user_id: str, text: str) -> SendResult:
        try:
            return self._client.send(external_user_id, text)
        except IntegrationError as e:
            return SendResult(False, error=f"{e.code}:{e.correlation_id or ''}")
