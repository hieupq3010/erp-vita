"""Đơn nghỉ phép: tiến trình chuỗi 3 cấp và nút theo trạng thái/vai trò."""

from __future__ import annotations

from vita_erp.modules.hrm.domain import request_view as rv

CHAIN = ("TRUONG", "HR", "TGD")


def states(status: str, approved: int = 0) -> list[str]:
    return [s.state for s in rv.chain_progress(CHAIN, status, approved)]


def test_chain_labels_and_states() -> None:
    assert [s.label for s in rv.chain_progress(CHAIN, "Draft")] == [
        "Trưởng phòng/nhóm",
        "HC-NS",
        "Tổng giám đốc",
    ]
    assert states("Draft") == ["todo"] * 3
    assert states("Pending Approval", 0) == ["current", "todo", "todo"]
    assert states("Pending Approval", 2) == ["done", "done", "current"]
    assert states("Approved") == ["done"] * 3
    assert states("Rejected", 1) == ["done", "rejected", "todo"]


def test_unknown_step_keeps_code() -> None:
    assert rv.step_label("a@x") == "a@x"


def test_draft_actions_only_for_owner() -> None:
    a = rv.request_actions("Draft", is_owner=True, can_approve=True, can_cancel=True)
    assert (a.edit, a.delete, a.submit, a.approve, a.cancel) == (True, True, True, False, False)
    b = rv.request_actions("Draft", is_owner=False, can_approve=True, can_cancel=True)
    assert not any((b.edit, b.delete, b.submit, b.approve, b.cancel))


def test_pending_cannot_self_approve() -> None:
    own = rv.request_actions("Pending Approval", is_owner=True, can_approve=True, can_cancel=True)
    assert not own.approve and own.cancel and not own.delete and not own.edit
    boss = rv.request_actions(
        "Pending Approval", is_owner=False, can_approve=True, can_cancel=False
    )
    assert boss.approve and not boss.cancel


def test_rejected_has_no_actions_and_delete_only_draft() -> None:
    assert not any(
        vars(
            rv.request_actions("Rejected", is_owner=True, can_approve=True, can_cancel=True)
        ).values()
    )
    assert (
        rv.can_delete_draft("Draft", True)
        and not rv.can_delete_draft("Pending Approval", True)
        and not rv.can_delete_draft("Draft", False)
    )
