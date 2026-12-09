"""Vị trí đang hoạt động: chỉ thu hẹp, không nâng quyền; ma trận RBAC không đổi."""

from __future__ import annotations

from vita_erp.vita_core import rbac
from vita_erp.vita_core.positions import effective_positions, held_positions


def test_held_union_primary_and_extras() -> None:
    assert held_positions("A", ["B", "", "A"]) == frozenset({"A", "B"})
    assert held_positions(None, []) == frozenset()


def test_no_selection_unions_all_positions() -> None:
    assert effective_positions(frozenset({"A", "B"}), None) == frozenset({"A", "B"})


def test_selection_narrows_to_one() -> None:
    assert effective_positions(frozenset({"A", "B"}), "B") == frozenset({"B"})


def test_cannot_select_unassigned_position() -> None:
    held = frozenset({"A"})
    assert effective_positions(held, "CEO") == held  # chọn lậu vị trí không được gán -> bỏ qua


def test_narrowing_never_grants_more_than_union() -> None:
    low = rbac.Grant("mod_hrm", "read", frozenset({rbac.Scope.OWN_ONLY}))
    high = rbac.Grant("mod_hrm", "approve", frozenset({rbac.Scope.COMPANY_ALL}))
    matrix = {"Low": (low,), "High": (high,)}
    req = {"mod_hrm": True}
    held = frozenset({"Low", "High"})

    def allowed(positions: frozenset[str], action: str, owner: str = "someone") -> bool:
        user = rbac.User("u", positions)
        return rbac.decide(user, matrix, req, "mod_hrm", action, rbac.Record(owner=owner)).allowed

    assert allowed(effective_positions(held, None), "approve")  # hợp quyền
    assert not allowed(
        effective_positions(held, "Low"), "approve"
    )  # chuyển sang vị trí thấp: mất quyền duyệt
    assert allowed(
        effective_positions(held, "Low"), "read", owner="u"
    )  # Low chỉ đọc bản ghi của mình
    assert not allowed(effective_positions(held, "Low"), "read")  # và không đọc chéo scope


def test_edit_profile_is_a_known_action() -> None:
    assert "edit_profile" in rbac.ACTIONS
