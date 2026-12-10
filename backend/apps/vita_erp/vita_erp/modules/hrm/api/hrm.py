"""Endpoint HRM: guard module -> dịch vụ (service tự `check` quyền). Trả dict thuần."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import module_guard

from ..services import (
    attendance_service,
    config_service,
    leave_service,
    profile_service,
    punch_service,
    request_service,
)
from ..services.errors import map_errors

M = "mod_hrm"


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def checkin(lat: Any, lng: Any, accuracy: Any = None) -> dict[str, Any]:
    return attendance_service.checkin(lat, lng, accuracy)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_day(date: str | None = None) -> dict[str, Any]:
    return attendance_service.my_day(date)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def import_punches(rows: Any, source: str = "MAY_CHAM_CONG") -> dict[str, Any]:
    """Nhận dữ liệu máy chấm công (tối đa 2000 dòng); chạy lại không tạo trùng."""
    data = frappe.parse_json(rows) if isinstance(rows, str) else rows
    return punch_service.import_punches(list(data or []), source)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def request_leave(
    leave_type: str,
    from_date: str,
    to_date: str,
    from_half: Any = 0,
    to_half: Any = 0,
    draft: str = "",
    handover_to: str = "",
    handover_note: str = "",
) -> dict[str, Any]:
    return leave_service.request_leave(
        leave_type, from_date, to_date, from_half, to_half, draft, handover_to, handover_note
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def cancel_leave(name: str) -> dict[str, Any]:
    return leave_service.cancel_leave(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_leave(name: str, approve: Any) -> dict[str, Any]:
    return leave_service.decide_leave(name, approve)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_balance(year: Any = None) -> dict[str, Any]:
    return leave_service.my_balance(year)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_leave_request(
    leave_type: str, from_date: str, to_date: str, from_half: Any = 0, to_half: Any = 0
) -> dict[str, Any]:
    """Không ghi DB: trả số ngày, quỹ còn lại sau khi giữ chỗ và chuỗi duyệt."""
    return leave_service.simulate_leave_request(leave_type, from_date, to_date, from_half, to_half)


@frappe.whitelist()
@module_guard(M)
@map_errors
def leave_options() -> dict[str, Any]:
    return request_service.leave_options()


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_requests(scope: str = "mine") -> dict[str, Any]:
    return request_service.list_requests(scope)


@frappe.whitelist()
@module_guard(M)
@map_errors
def request_detail(name: str) -> dict[str, Any]:
    return request_service.request_detail(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_draft(
    leave_type: str,
    from_date: str,
    to_date: str,
    from_half: Any = 0,
    to_half: Any = 0,
    name: str = "",
) -> dict[str, Any]:
    return request_service.save_draft(leave_type, from_date, to_date, from_half, to_half, name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_draft(name: str) -> dict[str, Any]:
    return request_service.delete_draft(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_profile() -> dict[str, Any]:
    return profile_service.my_profile()


@frappe.whitelist()
@module_guard(M)
@map_errors
def employee_profile(employee: str) -> dict[str, Any]:
    return profile_service.employee_profile(employee)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def update_employee_profile(
    employee: str, employee_name: str, designation: str, cell_number: str = ""
) -> dict[str, Any]:
    return profile_service.update_employee_profile(
        employee, employee_name, designation, cell_number
    )


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def switch_position(designation: str = "") -> dict[str, Any]:
    return profile_service.switch_position(designation)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def assign_position(employee: str, designation: str, remove: Any = 0) -> dict[str, Any]:
    return profile_service.assign_position(
        employee, designation, str(remove).lower() in ("1", "true")
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def attendance_config() -> dict[str, Any]:
    """Cấu hình chấm công + hàng rào văn phòng (quyền manage_config)."""
    return config_service.get_config()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_attendance_settings(
    effective_date: str = "", shift_start: str = "", shift_end: str = "", outside_mode: str = ""
) -> dict[str, Any]:
    return config_service.save_settings(effective_date, shift_start, shift_end, outside_mode)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def save_geofence(
    geofence_name: str,
    lat: Any,
    lng: Any,
    radius_m: Any,
    branch: str = "",
    department: str = "",
    name: str = "",
) -> dict[str, Any]:
    return config_service.save_geofence(geofence_name, lat, lng, radius_m, branch, department, name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def delete_geofence(name: str) -> dict[str, Any]:
    return config_service.delete_geofence(name)
