# ruff: noqa: E501
"""Nhập dữ liệu máy chấm công: tối đa 2000 dòng, idempotent theo (người, giờ, nguồn), lỗi trả tối đa 200."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

MAX_ROWS = 2000
MAX_ERRORS = 200
DEFAULT_SOURCE = "MAY_CHAM_CONG"


@dataclass(frozen=True)
class PunchRow:
    employee: str
    at: datetime
    source: str


@dataclass
class ImportPlan:
    create: list[PunchRow] = field(default_factory=lambda: list[PunchRow]())
    duplicates: int = 0
    errors: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())
    error_count: int = 0


def parse_time(v: Any) -> datetime:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    return datetime.fromisoformat(str(v).strip().replace("T", " ")).replace(tzinfo=None)


def plan_import(
    rows: Sequence[Mapping[str, Any]],
    existing: Iterable[tuple[str, datetime, str]],
    known_employees: frozenset[str],
    now: datetime,
    source: str = DEFAULT_SOURCE,
) -> ImportPlan:
    """Trả kế hoạch tạo/trùng/lỗi. Chạy lại cùng dữ liệu không tạo thêm bản ghi."""
    if len(rows) > MAX_ROWS:
        raise ValueError(f"Tối đa {MAX_ROWS} dòng mỗi lần nhập.")
    seen = {(e, t.replace(microsecond=0), s) for e, t, s in existing}
    plan = ImportPlan()
    for i, r in enumerate(rows, 1):
        emp = str(r.get("employee") or "").strip()
        err: str | None = None
        at: datetime | None = None
        if emp == "" or emp not in known_employees:
            err = "Không tìm thấy nhân viên."
        else:
            try:
                at = parse_time(r.get("time"))
            except (ValueError, TypeError):
                err = "Giờ chấm không hợp lệ."
            else:
                if at > now:
                    err = "Giờ chấm ở tương lai."
        if err is not None or at is None:
            plan.error_count += 1
            if len(plan.errors) < MAX_ERRORS:
                plan.errors.append({"row": i, "employee": emp, "error": err})
            continue
        key = (emp, at.replace(microsecond=0), source)
        if key in seen:
            plan.duplicates += 1
            continue
        seen.add(key)
        plan.create.append(PunchRow(emp, at, source))
    return plan
