"""Endpoint tri thức nội bộ (mod_collab): guard module -> dịch vụ (dịch vụ tự kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import knowledge_service as svc

M = "mod_collab"


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_articles(q: str = "", status: str = "") -> dict[str, Any]:
    return svc.list_articles(q, status)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_article(name: str) -> dict[str, Any]:
    return svc.get_article(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_article(
    title: str, answer: str, name: str = "", category: str = "", tags: str = ""
) -> dict[str, Any]:
    return svc.save_article(name, title, answer, category, tags)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def submit_article(name: str) -> dict[str, Any]:
    return svc.submit_article(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def review_article(
    name: str, decision: str, note: str = "", make_public: Any = 0
) -> dict[str, Any]:
    return svc.review_article(name, decision, note, str(make_public).lower() in ("1", "true"))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def archive_article(name: str, restore: Any = 0) -> dict[str, Any]:
    return svc.archive_article(name, str(restore).lower() in ("1", "true"))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_article(name: str) -> dict[str, Any]:
    return svc.delete_article(name)
