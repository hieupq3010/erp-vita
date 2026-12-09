"""Ma trận Vị trí áp lên tìm kiếm/danh sách (action_predicate): vị trí thấp không vượt cao, không đọc chéo scope."""

from __future__ import annotations

from typing import Any

import pytest
from vita_erp.vita_core import rbac

ALL_ON = {"mod_crm": True, "mod_core": True}


@pytest.fixture
def api(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {
        "matrix": {},
        "modules": dict(ALL_ON),
        "user": rbac.User("me@x", frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"})),
    }
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(state["modules"]))
    monkeypatch.setattr(frappe_api, "_load_matrix", lambda: state["matrix"])
    monkeypatch.setattr(frappe_api, "_current_user", lambda user_id=None: state["user"])
    frappe_api.state = state  # type: ignore[attr-defined]
    fake_frappe.session.user = "me@x"
    return frappe_api


def _grant(api: Any, action: str, *scopes: rbac.Scope, module: str = "mod_crm") -> None:
    m = api.state["matrix"]
    m["P"] = (*m.get("P", ()), rbac.Grant(module, action, frozenset(scopes)))


def test_no_grant_sees_nothing(api: Any) -> None:
    allow = api.action_predicate("mod_crm", "read")
    assert not allow(None)
    assert not allow(rbac.Record(owner="me@x", department="D1", branch="B1"))


def test_own_only_does_not_cross_read(api: Any) -> None:
    _grant(api, "read", rbac.Scope.OWN_ONLY)
    allow = api.action_predicate("mod_crm", "read")
    assert allow(None)
    assert allow(rbac.Record(owner="me@x", department="D9", branch=None))
    assert not allow(rbac.Record(owner="other@x", department="D1", branch="B1"))


def test_department_scope_and_widest_needs_action_grant(api: Any) -> None:
    _grant(api, "read", rbac.Scope.DEPARTMENT)
    _grant(api, "delete", rbac.Scope.COMPANY_ALL)
    read = api.action_predicate("mod_crm", "read")
    assert read(rbac.Record(owner="other@x", department="D1", branch=None))
    assert not read(rbac.Record(owner="other@x", department="D2", branch=None))
    # COMPANY_ALL chỉ có ở action delete: không nới scope của read.
    assert api.action_predicate("mod_crm", "delete")(
        rbac.Record(owner="o", department="D2", branch=None)
    )


def test_disabled_module_and_guest_see_nothing(api: Any, fake_frappe: Any) -> None:
    _grant(api, "read", rbac.Scope.COMPANY_ALL)
    api.state["modules"]["mod_crm"] = False
    assert not api.action_predicate("mod_crm", "read")(None)
    api.state["modules"]["mod_crm"] = True
    fake_frappe.session.user = "Guest"
    assert not api.action_predicate("mod_crm", "read")(None)
