"""Mẫu quyền cho 10 vai Novamed (A-001): hợp lệ, vị trí thấp không vượt vị trí cao, không lộ scope toàn công ty."""

from __future__ import annotations

import json

import pytest
from vita_erp.vita_core import default_matrix, matrix_admin
from vita_erp.vita_core.errors import InvalidArgumentError

NAMES = tuple(default_matrix.TEMPLATES)


def _set(name: str) -> dict[tuple[str, str], frozenset[str]]:
    return {
        (g["module"], g["action"]): frozenset(g["scopes"])
        for g in default_matrix.template_grants(name)
    }


@pytest.mark.parametrize("name", NAMES)
def test_template_valid_and_unique(name: str) -> None:
    grants = default_matrix.template_grants(name)
    assert grants
    assert len(matrix_admin.validate_grants(json.dumps(grants))) == len(grants)


def test_ten_personas_present() -> None:
    assert len(NAMES) == 10


@pytest.mark.parametrize("name", ["employee", "sales", "technician", "warehouse_keeper"])
def test_low_positions_never_company_wide(name: str) -> None:
    assert all("COMPANY_ALL" not in s for s in _set(name).values())


def test_hierarchy_sales_below_manager_below_ceo() -> None:
    sales, mgr, ceo = _set("sales"), _set("sales_manager"), _set("ceo")
    assert set(sales) <= set(mgr) <= set(ceo)
    assert ("mod_sales", "approve") not in sales
    assert ("mod_sales", "view_cost_margin") not in sales
    assert ("mod_sales", "lock_unlock") not in mgr
    assert ("mod_sales", "lock_unlock") in ceo


def test_deputy_cannot_lock_or_override_price() -> None:
    dep = _set("deputy_ceo")
    assert not any(a in ("lock_unlock", "override_price") for _, a in dep)


def test_every_template_can_open_home() -> None:
    for n in NAMES:
        assert ("mod_core", "read") in _set(n), n


def test_unknown_template_rejected() -> None:
    with pytest.raises(InvalidArgumentError):
        default_matrix.template_grants("nope")
