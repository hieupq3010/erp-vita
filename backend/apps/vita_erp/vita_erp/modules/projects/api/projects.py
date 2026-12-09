# ruff: noqa: E501
"""Endpoint mod_projects: guard module -> dịch vụ (dịch vụ tự kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import portfolio_service as portfolio
from ..services import project_service as svc
from ..services import task_service as tasks

M = "mod_projects"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_projects() -> list[dict[str, Any]]:
    return svc.list_projects()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_project(title: str, manager: str = "", due_date: str = "", link_doctype: str = "", link_name: str = "") -> dict[str, Any]:  # fmt: skip
    return svc.create_project(title, manager, due_date, link_doctype, link_name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def board(project: str = "") -> dict[str, Any]:
    return svc.board(project)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_item(project: str, title: str, assignee: str = "", due_date: str = "", start_date: str = "",
                parent_item: str = "", is_milestone: Any = 0, checklist: Any = None, co_workers: Any = None,
                watchers: Any = None, link_doctype: str = "", link_name: str = "", require_review: Any = 1) -> dict[str, Any]:  # fmt: skip
    return svc.create_item(project, title, assignee, due_date, start_date, parent_item,
                           bool(int(is_milestone)), _json(checklist, []), _json(co_workers, []),
                           _json(watchers, []), link_doctype, link_name, bool(int(require_review)))  # fmt: skip


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_move(name: str, target: str, reason: str = "") -> dict[str, Any]:
    return svc.simulate_move(name, target, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def move_item(name: str, target: str, reason: str = "") -> dict[str, Any]:
    return svc.move_item(name, target, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def toggle_check(name: str, index: Any, done: Any = 1) -> dict[str, Any]:
    return svc.toggle_check(name, int(index), bool(int(done)))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_due(name: str, new_due: str) -> dict[str, Any]:
    return svc.set_due(name, new_due)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_extension(name: str, new_due: str, reason: str) -> dict[str, Any]:
    return svc.request_extension(name, new_due, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_extension(name: str, approve: Any = 0) -> dict[str, Any]:
    return svc.decide_extension(name, bool(int(approve)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def counters() -> dict[str, int]:
    return svc.counters()


@frappe.whitelist()
@module_guard(M)
@map_errors
def task_detail(name: str) -> dict[str, Any]:
    return tasks.task_detail(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_task(title: str, project: str = "", assignees: Any = None, due_date: str = "", start_date: str = "",
                description: str = "", checklist: Any = None, watchers: Any = None, require_review: Any = 1,
                recurrence: str = "NONE", recur_until: str = "", link_doctype: str = "", link_name: str = "",
                parent_item: str = "") -> dict[str, Any]:  # fmt: skip
    return tasks.create_task(title, project, _json(assignees, []), due_date, start_date, description,
                             _json(checklist, []), _json(watchers, []), bool(int(require_review)), recurrence,
                             recur_until, link_doctype, link_name, parent_item)  # fmt: skip


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel_task(name: str, reason: str = "") -> dict[str, Any]:
    return tasks.cancel_task(name, reason)


@frappe.whitelist()
@module_guard(M)
@map_errors
def overview() -> dict[str, Any]:
    return portfolio.overview()


@frappe.whitelist()
@module_guard(M)
@map_errors
def project_detail(name: str) -> dict[str, Any]:
    return portfolio.project_detail(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def wizard_options() -> dict[str, Any]:
    return portfolio.wizard_options()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_from_template(
    title: str,
    template: str = "blank",
    manager: str = "",
    due_date: str = "",
    description: str = "",
    members: Any = None,
    start_date: str = "",
) -> dict[str, Any]:
    return portfolio.create_from_template(
        title, template, manager, due_date, description, _json(members, []), start_date
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_risk(
    project: str,
    title: str,
    probability: Any = 3,
    impact: Any = 3,
    description: str = "",
    mitigation: str = "",
    risk_owner: str = "",
) -> dict[str, Any]:
    return portfolio.add_risk(
        project, title, probability, impact, description, mitigation, risk_owner
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_risk_status(name: str, status: str) -> dict[str, Any]:
    return portfolio.set_risk_status(name, status)
