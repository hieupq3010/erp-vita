"""Dịch vụ KB công khai + Mini App Gateway (ORM Frappe). Secret chỉ từ ENV; cổng duy nhất là is_allowed."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Mapping
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.integration_runtime import load_config

from ..domain import gateway as gw
from ..domain import kb
from ..domain import zalo_auth as za
from ..integrations.zalo_miniapp import HttpZaloMiniAppAuthAdapter

M = "mod_portal_miniapp"
KB_DOCTYPE = "Vita KB Article"
_kb_limiter = gw.RateLimiter(300, 600)
_checkout_limiter = gw.RateLimiter(20, 3600)
_token_limiter = gw.RateLimiter(30, 600)


def _secret(env: str) -> str:
    return os.environ.get(env) or str(frappe.conf.get(env.lower()) or "")


def _now() -> int:
    return int(time.time())


def _ip() -> str:
    return str(getattr(frappe.local, "request_ip", "") or "anon")


def kb_list(q: str = "", page: int = 1, page_size: int = 20) -> dict[str, Any]:
    """Công khai (guest). Chỉ đọc DocType whitelist `Vita KB Article`, chỉ bài đủ điều kiện công khai."""
    gw.require_allowed((gw.SCOPE_KB,), KB_DOCTYPE, "list")
    _kb_limiter.enforce(_ip(), _now())
    rows = frappe.get_all(
        KB_DOCTYPE,
        filters={"status": kb.PUBLISHED, "is_public": 1, "audience": ["!=", kb.INTERNAL]},
        fields=["name", "title", "answer", "status", "is_public", "audience", "tags", "category"],
        limit_page_length=2000,
    )
    arts = [
        kb.KbArticle(
            r.name,
            r.title,
            r.answer or "",
            r.status,
            bool(r.is_public),
            r.audience or kb.INTERNAL,
            r.tags or "",
            r.category or "",
        )
        for r in rows
    ]
    res = kb.search_public(arts, q, page, page_size)
    items = [
        {"name": a.name, "title": a.title, "answer": a.answer, "category": a.category}
        for a in res["items"]
    ]  # type: ignore[attr-defined]
    return {**res, "items": items}


def zalo_adapter() -> za.ZaloMiniAppAuthAdapter:
    """Adapter xác minh Zalo: `vita_zalo_miniapp_auth_adapter` (đường dẫn hàm dựng, dùng cho giả lập/dev)
    thắng; không có thì adapter HTTP thật khi đủ `ZALO_APP_ID`/`ZALO_APP_SECRET` theo chế độ
    SANDBOX/PRODUCTION; thiếu cấu hình -> adapter Null (đóng, 503)."""
    path = frappe.conf.get("vita_zalo_miniapp_auth_adapter")
    if not path:
        cfg = load_config("zalo")
        if cfg.get("ZALO_APP_ID") and cfg.get("ZALO_APP_SECRET"):
            return HttpZaloMiniAppAuthAdapter(cfg)
        return za.NullZaloAuthAdapter()
    factory = frappe.get_attr(str(path))
    adapter = factory(app_id=_secret("ZALO_APP_ID"), app_secret=_secret("ZALO_APP_SECRET"))
    if not isinstance(adapter, za.ZaloMiniAppAuthAdapter):
        raise InvalidArgumentError("Adapter Zalo không đúng giao diện")
    return adapter


def issue_miniapp_token(
    zalo_access_token: str = "", oauth_code: str = "", code_verifier: str = ""
) -> dict[str, Any]:
    """Cấp token nội bộ ngắn hạn (audience `miniapp_customer`) CHỈ sau khi Zalo xác nhận danh tính.

    Không có tham số `zalo_id`: id lấy từ adapter (Zalo Open API), không bao giờ từ client. Thiếu secret
    ký token hoặc thiếu token Zalo -> từ chối (fail-closed); có giới hạn tần suất theo IP (cổng này gọi API ngoài).
    """
    signing = _secret("PORTAL_TOKEN_SECRET")
    if not signing:
        raise gw.InvalidTokenError("Cổng Mini App chưa cấu hình khoá ký token")
    _token_limiter.enforce(_ip(), _now())
    identity = za.authenticate(
        zalo_adapter(),
        zalo_access_token=zalo_access_token,
        oauth_code=oauth_code,
        code_verifier=code_verifier,
    )
    ttl = za.TOKEN_TTL_SECONDS
    return {
        "token": gw.sign_token(
            signing, za.token_subject(identity), (gw.SCOPE_CUSTOMER,), _now(), ttl, za.AUDIENCE
        ),
        "expires_in": ttl,
        "audience": za.AUDIENCE,
        "token_type": "Bearer",
    }


def authorize(token: str, doctype: str, action: str) -> gw.TokenClaims:
    """Kiểm token + whitelist; dùng cho mọi endpoint portal."""
    claims = gw.verify_token(_secret("PORTAL_TOKEN_SECRET"), token, _now(), za.AUDIENCE)
    gw.require_allowed(claims.scope, doctype, action)
    return claims


def checkout_guard(token: str) -> Mapping[str, str]:
    claims = authorize(token, "Vita Portal Order", "create")
    _checkout_limiter.enforce(claims.subject, _now())
    return {"subject": claims.subject}


_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


def kb_get(slug: str) -> dict[str, Any]:
    """Công khai (guest): một bài theo slug (hoặc mã bài cũ chưa có slug). Chỉ bài đủ điều kiện công khai;
    bài nháp/nội bộ trả 404 như không tồn tại."""
    from vita_erp.vita_core.errors import NotFoundError

    gw.require_allowed((gw.SCOPE_KB,), KB_DOCTYPE, "read")
    _kb_limiter.enforce(_ip(), _now())
    key = (slug or "").strip()
    if not key or len(key) > 140:
        raise InvalidArgumentError("slug không hợp lệ")
    fields = [
        "name",
        "title",
        "answer",
        "status",
        "is_public",
        "audience",
        "tags",
        "category",
        "slug",
    ]
    rows = frappe.get_all(
        KB_DOCTYPE,
        filters={"slug": key} if _SLUG_RE.match(key) else {"name": key},
        fields=fields,
        limit_page_length=1,
    ) or frappe.get_all(KB_DOCTYPE, filters={"name": key}, fields=fields, limit_page_length=1)
    if not rows:
        raise NotFoundError("kb article")
    r = rows[0]
    art = kb.KbArticle(
        r.name, r.title, r.answer or "", r.status, bool(r.is_public), r.audience or kb.INTERNAL,
        r.tags or "", r.category or "",
    )  # fmt: skip
    if not kb.is_public_article(art):
        raise NotFoundError("kb article")
    return {
        "name": art.name, "slug": r.slug or "", "title": art.title, "answer": art.answer,
        "category": art.category, "disclaimer": kb.DISCLAIMER,
    }  # fmt: skip
