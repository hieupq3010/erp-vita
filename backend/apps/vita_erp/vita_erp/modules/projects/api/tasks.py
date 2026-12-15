"""Endpoint phân hệ Việc cá nhân (mod_projects): guard module -> dịch vụ (dịch vụ tự kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import task_service as svc

M = "mod_projects"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


def _b(v: Any) -> bool:
    return str(v).lower() in ("1", "true", "yes")


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_tasks(tab: str = "mine", q: str = "", sort: str = "due", status: str = "", hide_done: Any = 0) -> dict[str, Any]:  # fmt: skip
    return svc.my_tasks(tab, q, sort, status, _b(hide_done))


@frappe.whitelist()
@module_guard(M)
@map_errors
def task_detail(name: str) -> dict[str, Any]:
    return svc.task_detail(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_task(title: str, assignee: str = "", co_workers: Any = None, watchers: Any = None, due_date: str = "", start_date: str = "", description: str = "", project: str = "", checklist: Any = None, attachments: Any = None, require_review: Any = 1, link_doctype: str = "", link_name: str = "") -> dict[str, Any]:  # fmt: skip
    return svc.create_task(title, assignee, _j(co_workers, []), _j(watchers, []), due_date, start_date, description, project, _j(checklist, []), _j(attachments, []), _b(require_review), link_doctype, link_name)  # fmt: skip


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def linked_tasks(link_doctype: str, link_name: str) -> list[dict[str, Any]]:
    return svc.linked_tasks(link_doctype, link_name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def return_task(name: str, reason: str) -> dict[str, Any]:
    return svc.return_task(name, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def record_result(name: str, result: str) -> dict[str, Any]:
    return svc.record_result(name, result)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def need_support(name: str, needed: Any = 1, note: str = "") -> dict[str, Any]:
    return svc.need_support(name, _b(needed), note)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_late_reason(name: str, reason: str) -> dict[str, Any]:
    return svc.set_late_reason(name, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_checklist_item(name: str, text: str) -> dict[str, Any]:
    return svc.add_checklist_item(name, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_people(name: str, assignee: str = "", co_workers: Any = None, watchers: Any = None) -> dict[str, Any]:  # fmt: skip
    return svc.set_people(name, assignee, _j(co_workers, []), _j(watchers, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_comment(name: str, text: str) -> dict[str, Any]:
    return svc.add_comment(name, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def edit_comment(comment: str, text: str) -> dict[str, Any]:
    return svc.edit_comment(comment, text)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_comment(comment: str) -> dict[str, Any]:
    return svc.delete_comment(comment)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def add_attachment(name: str, file_name: str, content_type: str, content_b64: str) -> dict[str, Any]:  # fmt: skip
    return svc.add_attachment(name, file_name, content_type, content_b64)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_attachment(attachment: str) -> dict[str, Any]:
    return svc.get_attachment(attachment)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_attachment(attachment: str) -> dict[str, Any]:
    return svc.delete_attachment(attachment)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_recurring() -> list[dict[str, Any]]:
    return svc.list_recurring()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_recurring(title: str, frequency: str, assignee: str = "", weekdays: str = "", month_day: Any = 0, checklist: Any = None, project: str = "", name: str = "", enabled: Any = 1) -> dict[str, Any]:  # fmt: skip
    return svc.save_recurring(title, frequency, assignee, weekdays, int(month_day or 0), _j(checklist, []), project, name, _b(enabled))  # fmt: skip


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_recurring(name: str) -> dict[str, Any]:
    return svc.delete_recurring(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_digest() -> dict[str, Any]:
    return svc.my_digest()


@frappe.whitelist()
@module_guard(M)
@map_errors
def latest_digest() -> dict[str, Any] | None:
    return svc.latest_digest()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def move_task(name: str, target: str, reason: str = "") -> dict[str, Any]:
    return svc.move_task(name, target, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def toggle_check(name: str, index: Any, done: Any = 1) -> dict[str, Any]:
    return svc.toggle_check(name, int(index), _b(done))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_due(name: str, new_due: str = "") -> dict[str, Any]:
    return svc.set_due(name, new_due)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_extension(name: str, new_due: str, reason: str) -> dict[str, Any]:
    return svc.request_extension(name, new_due, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_extension(name: str, approve: Any = 1, reason: str = "") -> dict[str, Any]:
    return svc.decide_extension(name, _b(approve), reason)
