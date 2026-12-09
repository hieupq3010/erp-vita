"""Cấu hình chấm công: Vita HRM Settings + Vita Geofence. Quyền `manage_config` kiểm ở server."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import attendance_config as ac
from .common import MODULE

SETTINGS = "Vita HRM Settings"
FENCE = "Vita Geofence"
_FENCE_FIELDS = ["name", "geofence_name", "lat", "lng", "radius_m", "branch", "department"]


def _settings_view() -> dict[str, Any]:
    doc = frappe.get_doc(SETTINGS)
    return {
        "effective_date": str(doc.get("attendance_effective_date") or ""),
        "shift_start": str(doc.get("shift_start") or ac.DEFAULT_SHIFT_START),
        "shift_end": str(doc.get("shift_end") or ac.DEFAULT_SHIFT_END),
        "outside_mode": str(doc.get("outside_mode") or ac.DEFAULT_OUTSIDE_MODE),
        "enable_external_geocoding": False,  # cố định: không gọi dịch vụ geocoding ngoài
    }


def _fences() -> list[dict[str, Any]]:
    rows = frappe.get_all(
        FENCE, fields=_FENCE_FIELDS, order_by="geofence_name asc", limit_page_length=500
    )
    return [
        {
            "name": r["name"],
            "geofence_name": r["geofence_name"],
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "radius_m": float(r["radius_m"]),
            "branch": r.get("branch") or "",
            "department": r.get("department") or "",
        }
        for r in rows
    ]


def get_config() -> dict[str, Any]:
    check(MODULE, "manage_config")
    return {
        "settings": _settings_view(),
        "geofences": _fences(),
        "outside_modes": list(ac.OUTSIDE_MODES),
        "branches": frappe.get_all("Branch", pluck="name", limit_page_length=200),
    }


def save_settings(
    effective_date: Any = "", shift_start: Any = "", shift_end: Any = "", outside_mode: Any = ""
) -> dict[str, Any]:
    check(MODULE, "manage_config")
    try:
        new = ac.clean_settings(
            {
                "effective_date": effective_date,
                "shift_start": shift_start,
                "shift_end": shift_end,
                "outside_mode": outside_mode,
            }
        )
    except ValueError as e:
        raise InvalidArgumentError(str(e)) from e
    before = _settings_view()
    doc = frappe.get_doc(SETTINGS)
    doc.attendance_effective_date = new.effective_date or None
    doc.shift_start = new.shift_start
    doc.shift_end = new.shift_end
    doc.outside_mode = new.outside_mode
    doc.enable_external_geocoding = 0  # quyết định 2026-12-09 #4
    doc.save(ignore_permissions=True)  # quyền đã kiểm ở check()
    after = _settings_view()
    changed = {k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
    write_audit(SETTINGS, SETTINGS, "attendance_config", changed)
    return {"settings": after, "changed": sorted(changed)}


def save_geofence(
    geofence_name: Any,
    lat: Any,
    lng: Any,
    radius_m: Any,
    branch: Any = "",
    department: Any = "",
    name: str = "",
) -> dict[str, Any]:
    check(MODULE, "manage_config")
    try:
        f = ac.clean_fence(
            {
                "geofence_name": geofence_name,
                "lat": lat,
                "lng": lng,
                "radius_m": radius_m,
                "branch": branch,
                "department": department,
            }
        )
    except ValueError as e:
        raise InvalidArgumentError(str(e)) from e
    if f.branch and not frappe.db.exists("Branch", f.branch):
        raise InvalidArgumentError("Chi nhánh không tồn tại.")
    if f.department and not frappe.db.exists("Department", f.department):
        raise InvalidArgumentError("Phòng ban không tồn tại.")
    values = {
        "geofence_name": f.geofence_name,
        "lat": f.lat,
        "lng": f.lng,
        "radius_m": f.radius_m,
        "branch": f.branch or None,
        "department": f.department or None,
    }
    if name:
        if not frappe.db.exists(FENCE, name):
            raise NotFoundError(f"{FENCE} {name} not found")
        doc = frappe.get_doc(FENCE, name)
        doc.update(values)
        doc.save(ignore_permissions=True)
        action = "geofence_update"
    else:
        doc = frappe.get_doc({"doctype": FENCE, **values})
        doc.insert(ignore_permissions=True)
        action = "geofence_create"
    detail = {k: values[k] for k in ("geofence_name", "lat", "lng", "radius_m")}
    write_audit(FENCE, doc.name, action, detail)
    return {"name": doc.name}


def delete_geofence(name: str) -> dict[str, Any]:
    check(MODULE, "manage_config")
    if not frappe.db.exists(FENCE, name):
        raise NotFoundError(f"{FENCE} {name} not found")
    write_audit(FENCE, name, "geofence_delete", {})
    frappe.delete_doc(FENCE, name, ignore_permissions=True)
    return {"name": name, "deleted": True}
