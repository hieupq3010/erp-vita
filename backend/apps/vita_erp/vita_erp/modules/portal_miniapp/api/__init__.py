# ruff: noqa: E501
"""Endpoint portal: tách khỏi API nội bộ; guest chỉ vào được KB công khai và đổi token Zalo."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import issue_miniapp_token, kb_list

M = "mod_portal_miniapp"


@frappe.whitelist(allow_guest=True, methods=["GET"])
@module_guard(M)
@map_errors
def kb_public(q: str = "", page: int = 1, page_size: int = 20) -> dict[str, Any]:
    return kb_list(q, int(page), int(page_size))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@module_guard(M)
@map_errors
def miniapp_token(zalo_id: str, access_token: str, appsecret_proof: str | None = None) -> dict[str, Any]:
    return issue_miniapp_token(zalo_id, access_token, appsecret_proof)
