# pyright: basic
"""API Settings cho 12 module parity: đọc/bật/tắt module + sub-feature. Chỉ System Manager.

Lưu trên `Vita Module Config` (module_id, enabled) giống module lõi; sub-feature lưu JSON ở trường
`sub_features_json` (thêm bằng custom field khi nối, xem scripts/wire_parity_modules.md).
Tắt module không xoá dữ liệu; xoá cache ngay để FE/guard thấy trạng thái mới.
"""

from __future__ import annotations

import json
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import frappe_api, matrix_admin, parity_registry, registry
from .errors import InvalidArgumentError

_CORE = ("mod_accounting", "mod_inventory", "mod_hrm", "mod_tender_moq")


def _core_effective() -> dict[str, bool]:
    return registry.effective_state(frappe_api.requested_modules())


def _requested() -> dict[str, bool]:
    return frappe_api.requested_modules()


def _sub_features() -> dict[str, dict[str, bool]]:
    out: dict[str, dict[str, bool]] = {}
    for m in parity_registry.PARITY_MODULES:
        raw = frappe.db.get_value(
            "Vita Module Config", {"module_id": m.module_key}, "sub_features_json"
        )
        saved: dict[str, bool] = json.loads(raw) if raw else {}
        out[m.module_key] = {
            s.key: bool(saved.get(s.key, s.default_enabled)) for s in m.sub_features
        }
    return out


@frappe.whitelist()
@frappe_api.map_errors
def get_settings() -> dict[str, Any]:
    frappe_api.require_admin()
    req = _requested()
    core = _core_effective()
    return {
        "requested": {k: bool(req.get(k, False)) for k in parity_registry.PARITY_KEYS},
        "core_effective": {k: core.get(k, False) for k in _CORE},
        "effective": parity_registry.effective_state(req, core),
        "sub_features": _sub_features(),
    }


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def set_module(module: str, enabled: int | str, cascade: int | str = 0) -> dict[str, Any]:
    frappe_api.require_admin()
    on = matrix_admin.parse_flag(enabled)
    req = _requested()
    core = _core_effective()
    if on:
        parity_registry.validate_toggle(req, core, module, True)
        targets = {module: True}
    elif matrix_admin.parse_flag(cascade):
        targets = {
            k: v
            for k, v in parity_registry.cascade_disable(req, module).items()
            if k in parity_registry.PARITY_KEYS and v is False and req.get(k)
        }
        targets[module] = False
    else:
        parity_registry.validate_toggle(req, core, module, False)
        targets = {module: False}
    for key, flag in targets.items():
        name = frappe.db.get_value("Vita Module Config", {"module_id": key})
        doc = (
            frappe.get_doc("Vita Module Config", name)
            if name
            else frappe.new_doc("Vita Module Config")
        )
        was = bool(doc.enabled) if name else False
        doc.module_id, doc.enabled = key, int(flag)
        doc.save(ignore_permissions=True)  # quyền đã kiểm ở require_admin()
        frappe_api.write_audit(
            "Vita Module Config",
            doc.name,
            "set_parity_module",
            {"module": key, "from": was, "to": flag},
        )
    frappe_api.invalidate_module_cache()
    return {
        "changed": targets,
        "effective": parity_registry.effective_state({**req, **targets}, core),
    }


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def set_sub_feature(module: str, feature: str, enabled: int | str) -> dict[str, dict[str, bool]]:
    frappe_api.require_admin()
    spec = parity_registry.get_module(module)
    if feature not in {s.key for s in spec.sub_features}:
        raise InvalidArgumentError(f"unknown sub feature {feature}")
    cur = _sub_features()[module]
    cur[feature] = matrix_admin.parse_flag(enabled)
    name = frappe.db.get_value("Vita Module Config", {"module_id": module})
    doc = (
        frappe.get_doc("Vita Module Config", name) if name else frappe.new_doc("Vita Module Config")
    )
    doc.module_id = module
    doc.sub_features_json = json.dumps(cur)
    doc.save(ignore_permissions=True)
    frappe_api.write_audit(
        "Vita Module Config",
        doc.name,
        "set_parity_sub_feature",
        {"module": module, "feature": feature, "to": cur[feature]},
    )
    frappe_api.invalidate_module_cache()
    return _sub_features()
