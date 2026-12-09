"""DocPerm của mọi DocType `Vita *`: nền chặt, mở rộng chỉ qua hook ma trận (deny by default)."""

from __future__ import annotations

import json
from pathlib import Path

from vita_erp.vita_core.doctype_map import CHILD_DOCTYPES, DOCTYPE_MODULE

ROOT = Path(__file__).resolve().parents[2] / "apps/vita_erp/vita_erp/vita_core/doctype"
FILES = sorted(ROOT.glob("*/*.json"))


def _docs() -> list[dict]:  # type: ignore[type-arg]
    return [json.loads(f.read_text(encoding="utf-8")) for f in FILES]


def test_every_doctype_file_found() -> None:
    assert len(FILES) >= 40


def test_system_manager_present_and_no_public_roles() -> None:
    for d in _docs():
        if d.get("istable"):
            continue
        roles = {p["role"] for p in d.get("permissions", [])}
        assert "System Manager" in roles, d["name"]
        assert not roles & {"All", "Guest"}, d["name"]


def test_employee_has_no_mutating_docperm() -> None:
    # export/print của Employee chỉ là cổng nền: hook has_permission ánh xạ sang action ma trận.
    for d in _docs():
        for p in d.get("permissions", []):
            if p["role"] == "Employee":
                mutating = ("write", "create", "delete", "submit", "cancel")
                assert p.get("read") and not any(p.get(k) for k in mutating), d["name"]


def test_non_child_doctypes_are_hooked() -> None:
    for d in _docs():
        if d.get("istable") or d["name"] in CHILD_DOCTYPES:
            continue
        has_employee = any(p["role"] == "Employee" for p in d.get("permissions", []))
        if has_employee:
            assert d["name"] in DOCTYPE_MODULE, f"{d['name']}: Employee read không có hook ma trận"
