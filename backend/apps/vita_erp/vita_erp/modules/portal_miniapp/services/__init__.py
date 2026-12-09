# ruff: noqa: E501
"""Dịch vụ KB công khai + Mini App Gateway (ORM Frappe). Secret chỉ từ ENV; cổng duy nhất là is_allowed."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError

from ..domain import gateway as gw
from ..domain import kb

M = "mod_portal_miniapp"
KB_DOCTYPE = "Vita KB Article"
_kb_limiter = gw.RateLimiter(300, 600)
_checkout_limiter = gw.RateLimiter(20, 3600)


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


def issue_miniapp_token(zalo_id: str, access_token: str, proof: str | None) -> dict[str, Any]:
    """Xác thực Zalo Mini App bằng appsecret_proof; thiếu secret thì đóng. Trả token portal có hạn."""
    secret = _secret("ZALO_APP_SECRET")
    if not gw.verify_appsecret_proof(secret, access_token, proof):
        raise gw.InvalidTokenError("Xác thực Zalo Mini App thất bại")
    signing = _secret("PORTAL_TOKEN_SECRET")
    if not zalo_id:
        raise InvalidArgumentError("Thiếu zalo_id")
    ttl = 3600
    return {
        "token": gw.sign_token(signing, f"zalo:{zalo_id}", (gw.SCOPE_CUSTOMER,), _now(), ttl),
        "expires_in": ttl,
    }


def authorize(token: str, doctype: str, action: str) -> gw.TokenClaims:
    """Kiểm token + whitelist; dùng cho mọi endpoint portal."""
    claims = gw.verify_token(_secret("PORTAL_TOKEN_SECRET"), token, _now())
    gw.require_allowed(claims.scope, doctype, action)
    return claims


def checkout_guard(token: str) -> Mapping[str, str]:
    claims = authorize(token, "Vita Portal Order", "create")
    _checkout_limiter.enforce(claims.subject, _now())
    return {"subject": claims.subject}
