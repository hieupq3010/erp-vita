"""Bảng DocType -> module khớp file DocType thật, module hợp lệ, hook Frappe nối đủ."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vita_erp import hooks
from vita_erp.vita_core import registry
from vita_erp.vita_core.doctype_map import DOCTYPE_MODULE


def _root() -> Path:
    here = Path(__file__).resolve().parents[2]  # .../backend
    return here / "apps" / "vita_erp" / "vita_erp" / "vita_core" / "doctype"


def _doctypes() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in _root().glob("*/*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[d["name"]] = d
    return out


def test_every_mapped_doctype_has_json_and_valid_module():
    dts = _doctypes()
    for name, mod in DOCTYPE_MODULE.items():
        assert name in dts, name
        assert mod in registry.ALL_MODULES and mod != "mod_core"


def test_every_vita_doctype_is_mapped_or_core():
    core = {"Vita Module Config", "Vita Position Role Matrix", "Vita ERP Settings"}
    unmapped = set(_doctypes()) - set(DOCTYPE_MODULE) - core
    assert not unmapped, unmapped


def test_hooks_wire_all_doctypes():
    assert set(hooks.has_permission) == set(DOCTYPE_MODULE)
    assert set(hooks.permission_query_conditions) == set(DOCTYPE_MODULE)
    assert all(
        v.startswith("vita_erp.vita_core.frappe_api.") for v in hooks.has_permission.values()
    )


def test_scoped_doctypes_have_department_branch_fields():
    for name, d in _doctypes().items():
        if name in DOCTYPE_MODULE and not d.get("issingle"):
            fields = {f["fieldname"] for f in d["fields"]}
            assert {"department", "branch"} <= fields, name


# Vị trí không phải System Manager chỉ qua được kiểm Role của Frappe nếu DocType cấp quyền cho vai
# trò chuẩn "Employee"; sau đó hook ma trận (deny by default) mới là lớp quyết định thật.
SYSTEM_MANAGER_ONLY = {"Vita HRM Settings"}


def _roles(d: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["role"]: p for p in d["permissions"]}


def test_mapped_doctypes_grant_employee_docperm_so_matrix_hooks_decide():
    for name, d in _doctypes().items():
        if name not in DOCTYPE_MODULE or name in SYSTEM_MANAGER_ONLY:
            continue
        perms = _roles(d)
        assert "System Manager" in perms, name
        emp = perms.get("Employee")
        assert emp is not None, f"{name} thiếu DocPerm Employee"
        for ptype in ("read", "write", "create", "delete", "print", "export", "report"):
            assert emp.get(ptype) == 1, f"{name}/{ptype}"
        for ptype in ("submit", "cancel"):  # chỉ khi DocType submittable
            assert emp.get(ptype) == (1 if d.get("is_submittable") else None), f"{name}/{ptype}"


def test_settings_and_core_doctypes_stay_system_manager_only():
    core = {"Vita Module Config", "Vita Position Role Matrix", "Vita ERP Settings"}
    for name, d in _doctypes().items():
        if name in core or name in SYSTEM_MANAGER_ONLY:
            assert set(_roles(d)) == {"System Manager"}, name


def test_approval_request_has_pending_approvers_column():
    fields = {f["fieldname"]: f for f in _doctypes()["Vita Approval Request"]["fields"]}
    assert fields["pending_approvers"]["fieldtype"] == "Small Text"
    assert fields["pending_approvers"].get("read_only") == 1
