# ruff: noqa: E501
"""Chi tiết việc: hành động theo vai trò, nhiều người thực hiện, việc lặp, nhắc 07:00. Hàm thuần."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from vita_erp.vita_core.errors import InvalidArgumentError

from .deadline import can_decide_extension, can_set_due_directly
from .workflow import Column, Role, Status, reachable_columns

RECURRENCES: frozenset[str] = frozenset({"NONE", "DAILY", "WEEKLY", "MONTHLY"})
MAX_ASSIGNEES = 20

# action -> (nhãn, cột đích khi là chuyển cột)
_MOVE_ACTIONS: dict[Column, tuple[str, str]] = {
    Column.WORKING: ("start", "Bắt đầu / trả lại làm tiếp"),
    Column.REVIEW: ("request_review", "Gửi duyệt kết quả"),
    Column.DONE: ("finish", "Hoàn thành / duyệt kết quả"),
    Column.OPEN: ("reopen", "Mở lại"),
}


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    target: str = ""  # cột đích nếu là chuyển cột
    needs_reason: bool = False


def available_actions(  # noqa: C901
    status: Status, role: Role, require_review: bool, has_extension_request: bool
) -> tuple[Action, ...]:
    """Nút nào được hiện cho vai trò hiện tại. Máy chủ vẫn kiểm lại từng thao tác."""
    out: list[Action] = []
    for col in reachable_columns(status, role, require_review):
        aid, label = _MOVE_ACTIONS[col]
        if status is Status.PENDING_REVIEW and role is Role.ASSIGNER:
            if col is Column.WORKING:
                out.append(Action("return", "Trả lại làm tiếp", col.value, needs_reason=True))
            elif col is Column.DONE:
                out.append(Action("approve", "Duyệt kết quả", col.value))
            continue
        if status is Status.WORKING and col is Column.OPEN:
            continue  # Working -> Open là thao tác nội bộ của kanban, không phải nút chi tiết
        if status is Status.OPEN and col is Column.OPEN:
            continue
        out.append(Action(aid, label, col.value))
    if role in (Role.ASSIGNER, Role.ASSIGNEE, Role.CO_WORKER) and status in (
        Status.OPEN,
        Status.WORKING,
    ):
        out.append(Action("checklist", "Cập nhật checklist"))
    if status in (Status.OPEN, Status.WORKING):
        if can_set_due_directly(role):
            out.append(Action("set_due", "Đổi hạn"))
        elif role is Role.ASSIGNEE:
            out.append(Action("request_extension", "Xin lùi hạn"))
        if has_extension_request and can_decide_extension(role):
            out.append(Action("decide_extension", "Duyệt/từ chối lùi hạn"))
    if role is Role.ASSIGNER and status not in (Status.CANCELLED, Status.COMPLETED):
        out.append(Action("cancel", "Hủy việc", needs_reason=True))
    return tuple(out)


def split_assignees(assignees: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    """Danh sách người thực hiện: người đầu là chính, còn lại phối hợp. Bỏ trùng, giữ thứ tự."""
    seen: list[str] = []
    for a in assignees:
        a = a.strip()
        if a and a not in seen:
            seen.append(a)
    if len(seen) > MAX_ASSIGNEES:
        raise InvalidArgumentError(f"Tối đa {MAX_ASSIGNEES} người thực hiện.")
    return (seen[0], tuple(seen[1:])) if seen else ("", ())


def validate_task(
    title: str, start: date | None, due: date | None, recurrence: str, until: date | None
) -> None:
    if not title.strip():
        raise InvalidArgumentError("Tên việc bắt buộc.")
    if start and due and due < start:
        raise InvalidArgumentError("Hạn phải từ ngày bắt đầu trở đi.")
    if recurrence not in RECURRENCES:
        raise InvalidArgumentError("Kiểu lặp không hợp lệ.")
    if recurrence != "NONE":
        if due is None:
            raise InvalidArgumentError("Việc lặp cần có hạn.")
        if until is not None and until < due:
            raise InvalidArgumentError("Ngày kết thúc lặp phải từ hạn đầu trở đi.")


def _shift(d: date, rule: str, n: int) -> date | None:
    if rule == "DAILY":
        return d + timedelta(days=n)
    if rule == "WEEKLY":
        return d + timedelta(days=7 * n)
    if rule == "MONTHLY":
        idx = d.month - 1 + n
        try:
            return d.replace(year=d.year + idx // 12, month=idx % 12 + 1)
        except ValueError:
            return None  # tháng không có ngày này (31, 30, 29/2): bỏ kỳ
    return None


def next_occurrence(
    start: date | None, due: date, rule: str, until: date | None, after: date
) -> tuple[date | None, date] | None:
    """Kỳ lặp kế tiếp có hạn > `after` (và <= until). Giữ nguyên độ dài khoảng start..due. None nếu hết lặp."""
    if rule not in RECURRENCES or rule == "NONE":
        return None
    span = (due - start) if start else None
    for n in range(1, 400):
        d = _shift(due, rule, n)
        if d is None:
            continue
        if until is not None and d > until:
            return None
        if d > after:
            return ((d - span) if span is not None else None, d)
    return None


def should_spawn(due: date, rule: str, until: date | None, today: date, lead_days: int = 0) -> bool:
    """Bản kế tiếp phải được sinh khi hạn kỳ hiện tại đã tới (hoặc trước `lead_days`) và còn trong hạn lặp."""
    nxt = next_occurrence(None, due, rule, until, due)
    return nxt is not None and today >= due - timedelta(days=lead_days)


@dataclass(frozen=True)
class ReminderRow:
    name: str
    status: Status
    due: date | None
    people: tuple[str, ...]
    reminded_on: date | None


def due_for_morning_reminder(
    rows: Sequence[ReminderRow], today: date
) -> tuple[tuple[str, str], ...]:
    """(mã việc, loại) cần nhắc lúc 07:00: 'today' hạn hôm nay, 'overdue' đã quá hạn. Mỗi việc nhắc tối đa 1 lần/ngày;
    việc xong/hủy hoặc không có hạn hoặc không còn người nhận thì bỏ qua."""
    out: list[tuple[str, str]] = []
    for r in rows:
        if r.status in (Status.COMPLETED, Status.CANCELLED) or r.due is None or not r.people:
            continue
        if r.reminded_on == today:
            continue
        if r.due == today:
            out.append((r.name, "today"))
        elif r.due < today:
            out.append((r.name, "overdue"))
    return tuple(out)
