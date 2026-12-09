from __future__ import annotations

import pytest
from vita_erp.vita_core import parity_registry as pr
from vita_erp.vita_core.errors import ModuleDisabledError, VitaError

CORE_ON = {"mod_accounting": True, "mod_inventory": True, "mod_hrm": True, "mod_tender_moq": True}
CORE_OFF = {k: False for k in CORE_ON}


def test_twelve_modules_four_categories() -> None:
    assert len(pr.PARITY_KEYS) == 12 and len(set(pr.PARITY_KEYS)) == 12
    assert {m.category for m in pr.PARITY_MODULES} == set(pr.CATEGORIES)


ON_BY_DEFAULT = {
    "mod_crm", "mod_treasury", "mod_inventory_ops", "mod_hrm_comp",
    "mod_projects", "mod_collab", "mod_accounting_reports", "mod_tender_kanban",
}  # fmt: skip


def test_defaults_8_on_4_off() -> None:
    eff = pr.effective_state({}, CORE_ON)
    assert {k for k, v in eff.items() if v} == ON_BY_DEFAULT
    assert {k for k, v in eff.items() if not v} == {
        "mod_omnichannel", "mod_einvoice", "mod_ai_copilot", "mod_portal_miniapp",
    }  # fmt: skip


def test_dependency_off_forces_off() -> None:
    eff = pr.effective_state({"mod_einvoice": True}, CORE_OFF)
    assert eff["mod_einvoice"] is False
    assert pr.effective_state({"mod_einvoice": True}, CORE_ON)["mod_einvoice"] is True


def test_enable_requires_dep_and_disabled_raises() -> None:
    with pytest.raises(VitaError):
        pr.validate_toggle({}, CORE_OFF, "mod_treasury", True)
    pr.validate_toggle({}, CORE_ON, "mod_treasury", True)
    with pytest.raises(ModuleDisabledError):
        pr.require_enabled({}, CORE_ON, "mod_omnichannel")


def test_permission_rows_complete() -> None:
    assert len(pr.permission_rows()) == 12 * 8 * 5


def test_cascade_disable_idempotent() -> None:
    out = pr.cascade_disable({"mod_crm": True}, "mod_crm")
    assert out["mod_crm"] is False
