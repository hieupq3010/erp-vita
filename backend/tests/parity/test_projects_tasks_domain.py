from __future__ import annotations

from datetime import date

import pytest
from vita_erp.modules.projects.domain import tasks as tk
from vita_erp.modules.projects.domain.workflow import Role, Status
from vita_erp.vita_core.errors import InvalidArgumentError

TODAY = date(2026, 12, 9)  # thứ tư


def test_tabs_and_counts() -> None:
    assert tk.in_tab(tk.TAB_MINE, Role.ASSIGNEE) and not tk.in_tab(tk.TAB_MINE, Role.CO_WORKER)
    assert tk.in_tab(tk.TAB_ALL, Role.WATCHER) and not tk.in_tab(tk.TAB_ALL, Role.OTHER)
    c = tk.role_counts([Role.ASSIGNEE, Role.ASSIGNEE, Role.ASSIGNER, Role.OTHER, Role.WATCHER])
    assert c == {"mine": 2, "support": 0, "assigned": 1, "watch": 1, "all": 4}
    with pytest.raises(InvalidArgumentError):
        tk.in_tab("x", Role.ASSIGNEE)


def test_group_of() -> None:
    o = Status.OPEN
    assert tk.group_of(date(2026, 12, 8), TODAY, o) == "overdue"
    assert tk.group_of(TODAY, TODAY, o) == "today"
    assert tk.group_of(date(2026, 12, 10), TODAY, o) == "tomorrow"
    assert tk.group_of(date(2026, 12, 16), TODAY, o) == "week"
    assert tk.group_of(date(2026, 12, 17), TODAY, o) == "later"
    assert tk.group_of(None, TODAY, o) == "none"
    assert tk.group_of(date(2026, 1, 1), TODAY, Status.COMPLETED) == "done"


def test_sort_and_search() -> None:
    rows = [
        {"name": "a", "title": "B", "status": "Open", "due_date": "2026-12-12", "creation": "1"},
        {"name": "b", "title": "A", "status": "Working", "due_date": None, "creation": "2"},
        {
            "name": "c",
            "title": "C",
            "status": "Pending Review",
            "due_date": "2026-12-10",
            "creation": "3",
        },
    ]
    assert [r["name"] for r in tk.sort_rows(rows, "due")] == ["c", "a", "b"]
    assert [r["name"] for r in tk.sort_rows(rows, "title")] == ["b", "a", "c"]
    assert [r["name"] for r in tk.sort_rows(rows, "created")] == ["c", "b", "a"]
    assert [r["name"] for r in tk.sort_rows(rows, "status")] == ["c", "b", "a"]
    with pytest.raises(InvalidArgumentError):
        tk.sort_rows(rows, "zzz")
    assert tk.matches("a", rows[1]) and not tk.matches("zzz", rows[1]) and tk.matches("", rows[0])


def test_people_title_comment() -> None:
    assert tk.clean_people(["a", "b", "a", " "], exclude=["b"]) == ["a"]
    with pytest.raises(InvalidArgumentError):
        tk.clean_people([f"u{i}" for i in range(tk.MAX_ASSIGNEES + 1)])
    with pytest.raises(InvalidArgumentError):
        tk.clean_title("  ")
    with pytest.raises(InvalidArgumentError):
        tk.clean_comment("x" * (tk.MAX_COMMENT + 1))
    assert tk.clean_comment(" hi ") == "hi"


def test_attachment_rules() -> None:
    tk.check_attachment("a.pdf", "application/pdf", 10, 0)
    for bad in (
        ("../a.pdf", "application/pdf", 10, 0),
        ("a.exe", "application/x-msdownload", 10, 0),
        ("a.pdf", "application/pdf", 0, 0),
        ("a.pdf", "application/pdf", tk.MAX_ATTACH_BYTES + 1, 0),
        ("a.pdf", "application/pdf", 10, tk.MAX_ATTACH_COUNT),
    ):
        with pytest.raises(InvalidArgumentError):
            tk.check_attachment(*bad)


def test_checklist_add() -> None:
    out = tk.add_checklist([{"text": "x", "done": True}], " y ")
    assert out[-1] == {"text": "y", "done": False} and len(out) == 2
    with pytest.raises(InvalidArgumentError):
        tk.add_checklist([], " ")


def test_recurrence_parse_and_due() -> None:
    with pytest.raises(InvalidArgumentError):
        tk.parse_recurrence("YEARLY", "", 0)
    with pytest.raises(InvalidArgumentError):
        tk.parse_recurrence("WEEKLY", "", 0)
    with pytest.raises(InvalidArgumentError):
        tk.parse_recurrence("MONTHLY", "", 40)
    daily = tk.parse_recurrence("DAILY", "", 0)
    assert tk.is_due(daily, None, TODAY) and not tk.is_due(daily, TODAY, TODAY)
    weekly = tk.parse_recurrence("WEEKLY", "2,4", 0)
    assert tk.is_due(weekly, date(2026, 12, 2), TODAY)  # thứ tư
    assert not tk.is_due(weekly, None, date(2026, 12, 10))
    monthly = tk.parse_recurrence("MONTHLY", "", 31)
    assert tk.is_due(monthly, None, date(2026, 2, 28))  # ngày cuối tháng ngắn
    assert not tk.is_due(monthly, None, date(2026, 2, 27))


def test_digest() -> None:
    rows = [
        tk.DigestRow("1", "quá hạn", date(2026, 12, 1), Status.OPEN),
        tk.DigestRow("2", "hôm nay", TODAY, Status.WORKING),
        tk.DigestRow("3", "ngày mai", date(2026, 12, 10), Status.OPEN),
        tk.DigestRow("4", "xong", TODAY, Status.COMPLETED),
        tk.DigestRow("5", "xa", date(2026, 12, 30), Status.OPEN),
    ]
    d = tk.build_digest(rows, TODAY)
    assert [r.name for r in d.overdue] == ["1"]
    assert [r.name for r in d.today] == ["2"] and [r.name for r in d.tomorrow] == ["3"]
    assert not d.empty and "Quá hạn (1)" in tk.digest_text(d, TODAY)
    assert tk.build_digest([], TODAY).empty
