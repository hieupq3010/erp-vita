"""Wave 2 / A2: gợi ý đổi mốc, bộ đếm lùi hạn + bình luận mới, danh mục phòng họp, link họp."""

from __future__ import annotations

from datetime import date

import pytest
from vita_erp.modules.collab.domain import calendar as cal
from vita_erp.modules.projects.domain import deadline as dl
from vita_erp.modules.projects.domain import portfolio as pf
from vita_erp.modules.projects.domain.workflow import Role
from vita_erp.vita_core.errors import InvalidArgumentError

TODAY = date(2026, 12, 15)
MS = date(2026, 12, 20)


def test_suggest_none_without_due_or_children() -> None:
    assert pf.suggest_milestone_shift(None, [(date(2026, 12, 1), "Open")], TODAY) is None
    assert pf.suggest_milestone_shift(MS, [], TODAY) is None


def test_suggest_none_when_children_done_or_on_time() -> None:
    kids = [(date(2026, 12, 1), "Completed"), (date(2026, 12, 18), "Open"), (None, "Open")]
    assert pf.suggest_milestone_shift(MS, kids, TODAY) is None


def test_suggest_shift_by_max_late_days() -> None:
    kids = [(date(2026, 12, 12), "Open"), (date(2026, 12, 14), "Working")]
    s = pf.suggest_milestone_shift(MS, kids, TODAY)
    assert s is not None
    assert (s.late_children, s.max_late_days) == (2, 3)
    assert s.new_due == date(2026, 12, 23)


def test_suggest_to_latest_child_beyond_milestone() -> None:
    s = pf.suggest_milestone_shift(MS, [(date(2027, 1, 5), "Open")], TODAY)
    assert s is not None
    assert s.new_due == date(2027, 1, 5)
    assert s.late_children == 0


def test_count_deadline_requests_only_for_assigner() -> None:
    rows = [
        (True, Role.ASSIGNER),
        (True, Role.ASSIGNEE),
        (False, Role.ASSIGNER),
        (True, Role.ASSIGNER),
    ]
    assert dl.count_deadline_requests(rows) == 2


def test_new_comments_count_ignores_own_and_seen() -> None:
    comments = [
        ("T1", "b", "2026-12-15 09:00:00"),
        ("T1", "me", "2026-12-15 10:00:00"),
        ("T2", "b", "2026-12-15 09:00:00"),
        ("T3", "me", "2026-12-15 09:00:00"),
    ]
    seen = {"T2": {"me": "2026-12-15 09:30:00"}}
    assert dl.count_tasks_with_new_comments(comments, seen, "me") == 1


def test_parse_rooms_drops_bad_rows() -> None:
    assert cal.parse_rooms({"A": 8, " ": 3, "B": "x", "C": -1, "D": "12"}) == {"A": 8, "D": 12}
    assert cal.parse_rooms(None) == {}


def test_meeting_link_only_http() -> None:
    assert cal.validate_meeting_link("") == ""
    assert cal.validate_meeting_link(" https://meet.example.com/x ") == "https://meet.example.com/x"
    with pytest.raises(InvalidArgumentError):
        cal.validate_meeting_link("javascript:alert(1)")


def test_remind_choices() -> None:
    assert cal.validate_remind(30) == 30
    with pytest.raises(InvalidArgumentError):
        cal.validate_remind(7)
