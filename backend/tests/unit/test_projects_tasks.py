"""Chi tiết việc: nút theo vai trò, nhiều người thực hiện, việc lặp, nhắc 07:00."""

from __future__ import annotations

from datetime import date

import pytest
from vita_erp.modules.projects.domain import tasks as tk
from vita_erp.modules.projects.domain.workflow import Role, Status
from vita_erp.vita_core.errors import InvalidArgumentError


def ids(status: Status, role: Role, review: bool = True, ext: bool = False) -> set[str]:
    return {a.id for a in tk.available_actions(status, role, review, ext)}


def test_assignee_open_item_can_start_submit_and_ask_extension() -> None:
    a = ids(Status.OPEN, Role.ASSIGNEE)
    assert {"start", "checklist", "request_extension"} <= a
    assert "cancel" not in a and "set_due" not in a and "approve" not in a


def test_assigner_sees_approve_and_return_when_pending_review() -> None:
    a = ids(Status.PENDING_REVIEW, Role.ASSIGNER)
    assert {"approve", "return"} <= a
    assert next(
        x
        for x in tk.available_actions(Status.PENDING_REVIEW, Role.ASSIGNER, True, False)
        if x.id == "return"
    ).needs_reason


def test_assignee_cannot_approve_own_review() -> None:
    assert ids(Status.PENDING_REVIEW, Role.ASSIGNEE) == set()


def test_watcher_and_other_have_no_actions() -> None:
    assert ids(Status.WORKING, Role.WATCHER) == set() and ids(Status.WORKING, Role.OTHER) == set()


def test_extension_decision_only_for_assigner_when_requested() -> None:
    assert "decide_extension" not in ids(Status.WORKING, Role.ASSIGNER, ext=False)
    assert "decide_extension" in ids(Status.WORKING, Role.ASSIGNER, ext=True)
    assert "decide_extension" not in ids(Status.WORKING, Role.ASSIGNEE, ext=True)


def test_cancelled_has_no_actions_even_for_assigner() -> None:
    assert ids(Status.CANCELLED, Role.ASSIGNER) == set()


def test_completed_can_reopen_by_assigner_not_cancel() -> None:
    a = ids(Status.COMPLETED, Role.ASSIGNER)
    assert "reopen" in a and "cancel" not in a


def test_split_assignees_dedupes_and_orders() -> None:
    assert tk.split_assignees([" a@x ", "b@x", "a@x", "", "c@x"]) == ("a@x", ("b@x", "c@x"))
    assert tk.split_assignees([]) == ("", ())
    with pytest.raises(InvalidArgumentError):
        tk.split_assignees([f"u{i}@x" for i in range(tk.MAX_ASSIGNEES + 1)])


def test_validate_task() -> None:
    tk.validate_task("Việc", date(2026, 12, 1), date(2026, 12, 2), "WEEKLY", date(2026, 12, 30))
    for args in [
        ("", None, None, "NONE", None),
        ("v", date(2026, 12, 5), date(2026, 12, 4), "NONE", None),
        ("v", None, date(2026, 12, 4), "X", None),
        ("v", None, None, "DAILY", None),
        ("v", None, date(2026, 12, 4), "DAILY", date(2026, 12, 3)),
    ]:
        with pytest.raises(InvalidArgumentError):
            tk.validate_task(*args)


def test_next_occurrence_keeps_span_and_stops_at_until() -> None:
    nxt = tk.next_occurrence(
        date(2026, 12, 7), date(2026, 12, 9), "WEEKLY", date(2026, 12, 31), date(2026, 12, 9)
    )
    assert nxt == (date(2026, 12, 14), date(2026, 12, 16))
    assert (
        tk.next_occurrence(None, date(2026, 12, 9), "DAILY", date(2026, 12, 9), date(2026, 12, 9))
        is None
    )
    assert tk.next_occurrence(None, date(2026, 12, 9), "NONE", None, date(2026, 12, 9)) is None


def test_monthly_skips_short_month() -> None:
    nxt = tk.next_occurrence(None, date(2026, 1, 31), "MONTHLY", None, date(2026, 1, 31))
    assert nxt == (None, date(2026, 3, 31))


def test_next_occurrence_after_catches_up_missed_periods() -> None:
    nxt = tk.next_occurrence(None, date(2026, 12, 1), "DAILY", None, date(2026, 12, 5))
    assert nxt == (None, date(2026, 12, 6))


def test_should_spawn() -> None:
    assert tk.should_spawn(date(2026, 12, 9), "DAILY", None, date(2026, 12, 9))
    assert not tk.should_spawn(date(2026, 12, 10), "DAILY", None, date(2026, 12, 9))
    assert not tk.should_spawn(
        date(2026, 12, 9), "DAILY", date(2026, 12, 9), date(2026, 12, 9)
    )  # hết hạn lặp
    assert not tk.should_spawn(date(2026, 12, 9), "NONE", None, date(2026, 12, 9))


def test_morning_reminders() -> None:
    today = date(2026, 12, 9)
    rows = [
        tk.ReminderRow("a", Status.OPEN, today, ("u",), None),
        tk.ReminderRow("b", Status.WORKING, date(2026, 12, 1), ("u",), date(2026, 12, 8)),
        tk.ReminderRow("c", Status.COMPLETED, date(2026, 12, 1), ("u",), None),
        tk.ReminderRow("d", Status.OPEN, today, ("u",), today),  # đã nhắc hôm nay
        tk.ReminderRow("e", Status.OPEN, date(2026, 12, 20), ("u",), None),
        tk.ReminderRow("f", Status.OPEN, today, (), None),  # không người nhận
        tk.ReminderRow("g", Status.CANCELLED, today, ("u",), None),
    ]
    assert tk.due_for_morning_reminder(rows, today) == (("a", "today"), ("b", "overdue"))
