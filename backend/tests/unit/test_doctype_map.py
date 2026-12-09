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
