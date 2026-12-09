"""Endpoint AI/Copilot: guard module -> map_errors -> service (service tự kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import copilot_suggest, settings_status
from ..services import simulate as _simulate

M = "mod_ai_copilot"


@frappe.whitelist()
@module_guard(M)
@map_errors
def status() -> dict[str, Any]:
    return settings_status()


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate(prompt: str) -> dict[str, Any]:
    return _simulate(prompt)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def suggest(conversation_id: str) -> dict[str, Any]:
    return copilot_suggest(conversation_id)
