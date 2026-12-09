"""Mẫu Thủ kho: BRANCH_WAREHOUSE/OWN_ONLY trên inventory_ops, không lộ kho khác / chéo scope."""

from __future__ import annotations

import pytest
from vita_erp.vita_core import default_matrix, rbac
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.rbac import Grant, Record, Scope, User
from vita_erp.vita_core.registry import ALL_MODULES

MODS = dict.fromkeys(ALL_MODULES, True)


def _matrix() -> dict[str, tuple[Grant, ...]]:
    return {
        "Thủ kho": tuple(
            Grant(g["module"], g["action"], frozenset(Scope(s) for s in g["scopes"]))
            for g in default_matrix.template_grants("warehouse_keeper")
        )
    }


KEEPER = User("keeper", frozenset({"Thủ kho"}), branches=frozenset({"HCM"}))


def test_keeper_reads_own_branch_only() -> None:
    d = rbac.decide(KEEPER, _matrix(), MODS, "mod_inventory_ops", "read", Record("x", branch="HCM"))
    assert d.allowed
    d = rbac.decide(KEEPER, _matrix(), MODS, "mod_inventory_ops", "read", Record("x", branch="HN"))
    assert d == rbac.Decision(False, "OUT_OF_SCOPE")


def test_keeper_own_doc_other_branch_allowed_by_own_only() -> None:
    assert rbac.decide(
        KEEPER, _matrix(), MODS, "mod_inventory_ops", "create", Record("keeper", branch="HN")
    ).allowed


def test_keeper_cannot_exceed() -> None:
    m = _matrix()
    for mod, act in [
        ("mod_inventory_ops", "export"),
        ("mod_inventory", "view_cost_margin"),
        ("mod_inventory_ops", "delete"),
        ("mod_sales", "read"),
        ("mod_treasury", "approve"),
    ]:
        assert rbac.decide(KEEPER, m, MODS, mod, act).reason == "NO_PERMISSION"


def test_keeper_no_self_approval() -> None:
    d = rbac.decide(
        KEEPER, _matrix(), MODS, "mod_inventory_ops", "approve", Record("keeper", branch="HCM")
    )
    assert d.reason == "SELF_APPROVAL"


def test_module_off_blocks_keeper() -> None:
    d = rbac.decide(
        KEEPER, _matrix(), {**MODS, "mod_inventory_ops": False}, "mod_inventory_ops", "read"
    )
    assert d.reason == "ERR_MODULE_DISABLED"


def test_unknown_template() -> None:
    with pytest.raises(InvalidArgumentError):
        default_matrix.template_grants("nope")
