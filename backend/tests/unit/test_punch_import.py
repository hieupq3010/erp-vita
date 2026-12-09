"""Nhập máy chấm công: idempotent, giới hạn dòng/lỗi."""

from __future__ import annotations

from datetime import datetime

import pytest
from vita_erp.modules.hrm.domain import punch_import as pi

NOW = datetime(2026, 12, 9, 12, 0, 0)
EMPS = frozenset({"E1", "E2"})


def _rows(n: int, emp: str = "E1") -> list[dict[str, str]]:
    return [{"employee": emp, "time": f"2026-12-08 08:{i % 60:02d}:00"} for i in range(n)]


def test_creates_then_rerun_is_all_duplicates() -> None:
    rows = [
        {"employee": "E1", "time": "2026-12-08 08:30:00"},
        {"employee": "E2", "time": "2026-12-08T17:31:00"},
    ]
    p1 = pi.plan_import(rows, [], EMPS, NOW)
    assert len(p1.create) == 2 and p1.duplicates == 0
    p2 = pi.plan_import(rows, [(r.employee, r.at, r.source) for r in p1.create], EMPS, NOW)
    assert p2.create == [] and p2.duplicates == 2


def test_duplicate_inside_same_batch() -> None:
    rows = [{"employee": "E1", "time": "2026-12-08 08:30:00"}] * 3
    p = pi.plan_import(rows, [], EMPS, NOW)
    assert len(p.create) == 1 and p.duplicates == 2


def test_errors_unknown_employee_bad_time_future() -> None:
    rows = [
        {"employee": "X", "time": "2026-12-08 08:30:00"},
        {"employee": "E1", "time": "khong phai gio"},
        {"employee": "E1", "time": "2026-12-10 08:30:00"},
    ]
    p = pi.plan_import(rows, [], EMPS, NOW)
    assert p.error_count == 3 and not p.create
    assert [e["row"] for e in p.errors] == [1, 2, 3]


def test_error_list_capped_at_200_but_count_is_full() -> None:
    p = pi.plan_import(_rows(300, "ZZ"), [], EMPS, NOW)
    assert p.error_count == 300 and len(p.errors) == pi.MAX_ERRORS


def test_more_than_2000_rows_rejected() -> None:
    with pytest.raises(ValueError):
        pi.plan_import(_rows(pi.MAX_ROWS + 1), [], EMPS, NOW)
