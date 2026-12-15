"""Endpoint mod_hrm_comp: guard module -> map_errors -> service (service tự `check` quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import announcement_service as ann
from ..services import comp_service as comp
from ..services import policy_service as pol
from ..services import timesheet_service as ts

M = "mod_hrm_comp"


def _json(v: Any) -> Any:
    return frappe.parse_json(v) if isinstance(v, str) else v


# ---- Bảng công ----


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_month(employee: str, period: str) -> dict[str, Any]:
    return ts.month_sheet(employee, period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_my_month(period: str) -> dict[str, Any]:
    return ts.my_month(period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_day_punches(employee: str, day: str) -> dict[str, Any]:
    return ts.day_punches(employee, day)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_list(period: str) -> list[dict[str, Any]]:
    return ts.month_list(period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_state(period: str) -> dict[str, Any]:
    return ts.get_state(period)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def timesheet_close(period: str) -> dict[str, Any]:
    return ts.close_month(period)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def timesheet_lock(period: str) -> dict[str, Any]:
    return ts.lock_month(period)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def timesheet_unlock(period: str, reason: str) -> dict[str, Any]:
    return ts.unlock_month(period, reason)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def timesheet_supplement(employee: str, at: str, reason: str = "") -> dict[str, Any]:
    return ts.add_supplement(employee, at, reason)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_export(period: str) -> dict[str, Any]:
    return ts.export_month(period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def timesheet_export_xlsx(period: str) -> dict[str, Any]:
    """XLSX khổ ngang (base64): cột ngày (cuối tuần xám), dòng Cộng, khung ký."""
    return ts.export_xlsx(period)


# ---- Lương thưởng ----


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def comp_rule_save(definition: Any) -> dict[str, Any]:
    return comp.save_rule(_json(definition))


@frappe.whitelist()
@module_guard(M)
@map_errors
def comp_rule_list(on: str | None = None) -> list[dict[str, Any]]:
    return comp.list_rules(on)


@frappe.whitelist()
@module_guard(M)
@map_errors
def comp_rule_versions() -> list[dict[str, Any]]:
    return comp.rule_versions()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def comp_simulate_employee(
    period: str, base_salary: Any, metrics: Any = None, position: str | None = None,
    manual_lines: Any = None, pit: Any = 0, draft_rule: Any = None,
) -> dict[str, Any]:  # fmt: skip
    """Không ghi DB; quyền `view_cost_margin`."""
    return comp.simulate_employee(
        period, position, base_salary, _json(metrics), _json(manual_lines), pit, _json(draft_rule)
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def comp_simulate_run(period: str, rows: Any, company_metrics: Any = None) -> dict[str, Any]:
    """Không ghi DB."""
    return comp.simulate_run(period, _json(rows), _json(company_metrics))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def comp_run(period: str, rows: Any, company_metrics: Any = None) -> dict[str, Any]:
    return comp.run_period(period, _json(rows), _json(company_metrics))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def comp_close(period: str) -> dict[str, Any]:
    return comp.close_run(period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def comp_get_run(period: str) -> dict[str, Any]:
    return comp.get_run(period)


@frappe.whitelist()
@module_guard(M)
@map_errors
def comp_my_income(period: str) -> dict[str, Any]:
    return comp.my_income(period)


# ---- Chính sách nội bộ ----


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def policy_create_draft(
    policy_code: str, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    return pol.create_draft(policy_code, title, body, _json(required_positions))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def policy_edit_draft(
    policy_code: str, version: int, title: str, body: str, required_positions: Any
) -> dict[str, Any]:
    return pol.edit_draft(policy_code, int(version), title, body, _json(required_positions))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def policy_publish(
    policy_code: str, version: int, effective_from: str | None = None
) -> dict[str, Any]:
    return pol.publish(policy_code, int(version), effective_from)


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_list() -> list[dict[str, Any]]:
    return pol.list_policies()


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_get(policy_code: str, version: int) -> dict[str, Any]:
    return pol.get_version(policy_code, int(version))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def policy_acknowledge(policy_code: str, version: int) -> dict[str, Any]:
    return pol.acknowledge(policy_code, int(version))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def policy_discard_draft(policy_code: str, version: int) -> dict[str, Any]:
    return pol.discard_draft(policy_code, int(version))


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_overview() -> list[dict[str, Any]]:
    return pol.overview()


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_versions(policy_code: str) -> list[dict[str, Any]]:
    return pol.versions(policy_code)


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_my_list() -> list[dict[str, Any]]:
    return pol.my_list()


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_position_options() -> list[str]:
    return pol.position_options()


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_my_pending() -> list[dict[str, Any]]:
    return pol.my_pending()


@frappe.whitelist()
@module_guard(M)
@map_errors
def policy_unread_report(policy_code: str, version: int) -> dict[str, Any]:
    return pol.unread_report(policy_code, int(version))


# ---- Thông báo nội bộ ----


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def announcement_create(
    title: str, content: str, require_ack: Any = 1, audience: str = ""
) -> dict[str, Any]:
    return ann.create(title, content, require_ack, audience)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def announcement_publish(name: str) -> dict[str, Any]:
    return ann.publish(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def announcement_my_list() -> list[dict[str, Any]]:
    return ann.list_mine()


@frappe.whitelist()
@module_guard(M)
@map_errors
def announcement_manage_list() -> list[dict[str, Any]]:
    return ann.list_manage()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def announcement_ack(name: str) -> dict[str, Any]:
    return ann.acknowledge(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def announcement_unread_report(name: str) -> dict[str, Any]:
    return ann.unread_report(name)
