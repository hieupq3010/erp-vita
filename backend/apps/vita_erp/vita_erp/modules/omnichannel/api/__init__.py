# ruff: noqa: E501
"""Endpoint Hộp thư đa kênh: webhook công khai (guest) chỉ qua verify chữ ký; còn lại cần quyền."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import (
    assign as _assign,
)
from ..services import (
    handle_webhook,
    meta_challenge,
)
from ..services import (
    list_conversations as _list,
)
from ..services import (
    set_status as _set_status,
)

M = "mod_omnichannel"


def _headers() -> dict[str, str]:
    return {str(k): str(v) for k, v in frappe.request.headers.items()}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def webhook(channel: str) -> dict[str, Any]:
    return handle_webhook(channel, _headers(), frappe.request.get_data())


@frappe.whitelist(allow_guest=True, methods=["GET"])
@module_guard(M)
@map_errors
def meta_verify(**kw: Any) -> str | None:
    return meta_challenge(kw.get("hub.mode"), kw.get("hub.verify_token"), str(kw.get("hub.challenge", "")))


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_conversations(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return _list(status, limit)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def assign(conv: str, user: str) -> dict[str, Any]:
    return _assign(conv, user)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_status(conv: str, status: str) -> dict[str, Any]:
    return _set_status(conv, status)
