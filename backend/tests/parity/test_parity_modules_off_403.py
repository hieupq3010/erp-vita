"""12 module parity: module tắt => endpoint ghi/webhook trả 403 ERR_MODULE_DISABLED (không chạm DB)."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from typing import Any

import pytest
from vita_erp.vita_core import parity_registry as pr

API = "vita_erp.modules.{m}.api{sub}"
# (module_key, module package, api submodule, hàm ghi/webhook, args)
CASES: list[tuple[str, str, str, str, tuple[Any, ...]]] = [
    ("mod_crm", "crm", ".crm", "create_lead", ({},)),
    ("mod_omnichannel", "omnichannel", "", "webhook", ("zalo",)),
    ("mod_portal_miniapp", "portal_miniapp", "", "miniapp_token", ("z1", "tok")),
    ("mod_treasury", "treasury", ".treasury", "payos_webhook", ()),
    ("mod_einvoice", "einvoice", ".einvoice", "issue", ("E1",)),
    ("mod_accounting_reports", "accounting_reports", ".reports", "export_report", ("cash_book", "C", "2026-01-01", "2026-01-31")),
    ("mod_inventory_ops", "inventory_ops", ".inventory_ops", "post_receipt", ("W1", [], "req1")),
    ("mod_tender_kanban", "tender_kanban", ".tender_kanban", "move", ("T1", "col")),
    ("mod_hrm_comp", "hrm_comp", ".hrm_comp", "timesheet_close", ("2026-01",)),
    ("mod_projects", "projects", ".projects", "create_project", ("P",)),
    ("mod_collab", "collab", ".collab", "post_message", ("c1", "hi")),
    ("mod_ai_copilot", "ai_copilot", "", "suggest", ("conv1",)),
]  # fmt: skip


def test_cases_cover_all_12_parity_modules() -> None:
    assert [c[0] for c in CASES] == list(pr.PARITY_KEYS)
    assert len(CASES) == 12


@pytest.mark.parametrize(("key", "pkg", "sub", "fn", "args"), CASES, ids=[c[0] for c in CASES])
def test_disabled_module_write_is_403(
    fake_frappe: Any, key: str, pkg: str, sub: str, fn: str, args: tuple[Any, ...]
) -> None:
    mod = importlib.import_module(API.format(m=pkg, sub=sub))
    with pytest.raises(Exception) as ei:
        getattr(mod, fn)(*args)
    assert "ERR_MODULE_DISABLED" in str(ei.value)
    assert fake_frappe.local.response.get("http_status_code") == 403
    assert not fake_frappe.events, "module tắt không được ghi gì"


def _api_files(pkg: str) -> list[Path]:
    root = Path(__file__).resolve().parents[2] / "apps/vita_erp/vita_erp/modules" / pkg / "api"
    return sorted(root.glob("*.py"))


def _has(dec: ast.expr, name: str) -> bool:
    node = dec.func if isinstance(dec, ast.Call) else dec
    return (isinstance(node, ast.Attribute) and node.attr == name) or (
        isinstance(node, ast.Name) and node.id == name
    )


@pytest.mark.parametrize("pkg", [c[1] for c in CASES])
def test_every_whitelisted_endpoint_has_module_guard(pkg: str) -> None:
    """Quét AST: mọi hàm @frappe.whitelist trong api/ của module parity đều có @module_guard."""
    checked = 0
    for f in _api_files(pkg):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef) and any(
                _has(d, "whitelist") for d in node.decorator_list
            ):
                checked += 1
                assert any(
                    _has(d, "module_guard") for d in node.decorator_list
                ), f"{f.name}:{node.name}"
    assert checked >= 1


def _put_all(fake_frappe: Any, enabled: dict[str, int]) -> None:
    for k, v in enabled.items():
        fake_frappe.put("Vita Module Config", k, module_id=k, enabled=v)


CORE_DEPS = ("mod_accounting", "mod_inventory", "mod_hrm", "mod_tender_moq")


@pytest.mark.parametrize(("key", "pkg", "sub", "fn", "args"), CASES, ids=[c[0] for c in CASES])
def test_enabled_module_passes_guard_and_toggle_is_immediate(
    fake_frappe: Any, key: str, pkg: str, sub: str, fn: str, args: tuple[Any, ...]
) -> None:
    """Đã nối registry lõi: module BẬT qua được guard (không còn kẹt 403); tắt lại có hiệu lực ngay."""
    from vita_erp.vita_core import frappe_api

    mod = importlib.import_module(API.format(m=pkg, sub=sub))
    _put_all(fake_frappe, {**dict.fromkeys(CORE_DEPS, 1), key: 1})
    frappe_api.invalidate_module_cache()
    try:
        getattr(mod, fn)(*args)
    except Exception as e:  # noqa: BLE001 - lỗi nghiệp vụ/quyền khác là chấp nhận, chỉ cấm 403 do module tắt
        assert "ERR_MODULE_DISABLED" not in str(e), f"{key} vẫn bị chặn dù đã bật"
    # tắt -> 403 ngay, không cần reload
    _put_all(fake_frappe, {key: 0})
    frappe_api.invalidate_module_cache()
    with pytest.raises(Exception) as ei:
        getattr(mod, fn)(*args)
    assert "ERR_MODULE_DISABLED" in str(ei.value)
