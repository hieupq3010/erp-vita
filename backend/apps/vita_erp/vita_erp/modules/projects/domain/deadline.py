"""Hạn xử lý, quá hạn, xin lùi hạn, đếm nhãn. Hàm thuần."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

from .workflow import Role, Status

_FINISHED = frozenset({Status.COMPLETED, Status.CANCELLED})


class Phase(str, Enum):
    DONE = "da_lam"
    LATE = "cham"
    NOT_STARTED = "chua_bat_dau"
    IN_PROGRESS = "dang_lam"
    MILESTONE_DONE = "moc_xong"
    MILESTONE_LATE = "moc_cham"
    MILESTONE = "moc"


def is_overdue(due: date | None, today: date, status: Status) -> bool:
    return due is not None and status not in _FINISHED and due < today


def days_late(due: date | None, today: date, status: Status) -> int:
    if due is None or not is_overdue(due, today, status):
        return 0
    return (today - due).days


def phase_of(
    *, status: Status, is_milestone: bool, start: date | None, due: date | None, today: date
) -> Phase:
    """Nhãn `trang_thai_viec` của nguồn."""
    if is_milestone:
        if status is Status.COMPLETED:
            return Phase.MILESTONE_DONE
        return Phase.MILESTONE_LATE if due is not None and due < today else Phase.MILESTONE
    if status is Status.COMPLETED:
        return Phase.DONE
    if due is not None and due < today and status is not Status.CANCELLED:
        return Phase.LATE
    if start is not None and start > today:
        return Phase.NOT_STARTED
    return Phase.IN_PROGRESS


@dataclass(frozen=True)
class DeadlineRequest:
    new_due: date
    reason: str


def validate_extension(
    role: Role, current_due: date | None, new_due: date, reason: str
) -> DeadlineRequest:
    """Người làm xin lùi hạn: bắt buộc ngày mới > hạn hiện tại và có lý do."""
    if role not in (Role.ASSIGNEE, Role.CO_WORKER):
        raise PermissionDeniedError("Chỉ người làm mới xin lùi hạn được.")
    if not reason.strip():
        raise InvalidArgumentError("Xin lùi hạn bắt buộc nhập lý do.")
    if current_due is not None and new_due <= current_due:
        raise InvalidArgumentError("Hạn mới phải sau hạn hiện tại.")
    return DeadlineRequest(new_due, reason.strip())


def can_set_due_directly(role: Role) -> bool:
    return role is Role.ASSIGNER


def can_decide_extension(role: Role) -> bool:
    return role is Role.ASSIGNER


@dataclass(frozen=True)
class Counters:
    open: int
    overdue: int
    due_today: int
    waiting_my_review: int


def counters(rows: list[tuple[Status, date | None, Role]], today: date) -> Counters:
    """Bộ đếm cho một người; `Role` là vai của người đó với từng việc."""
    o = od = dt = wr = 0
    for status, due, role in rows:
        if status in _FINISHED:
            continue
        o += 1
        if is_overdue(due, today, status):
            od += 1
        if due == today:
            dt += 1
        if status is Status.PENDING_REVIEW and role is Role.ASSIGNER:
            wr += 1
    return Counters(o, od, dt, wr)


def count_deadline_requests(rows: list[tuple[bool, Role]]) -> int:
    """Số yêu cầu lùi hạn đang chờ chính người này quyết định (chỉ người giao quyết)."""
    return sum(1 for has_request, role in rows if has_request and can_decide_extension(role))


def count_tasks_with_new_comments(
    comments: list[tuple[str, str, str]], seen: dict[str, dict[str, str]], me: str
) -> int:
    """Số việc có bình luận của người khác mới hơn lần `me` mở việc gần nhất (hoặc chưa từng mở).
    `comments`: (mã việc, người viết, thời điểm ISO); `seen`: mã việc -> {người: thời điểm mở ISO}."""
    latest: dict[str, str] = {}
    for task, author, at in comments:
        if author != me and at > latest.get(task, ""):
            latest[task] = at
    return sum(1 for task, at in latest.items() if at > seen.get(task, {}).get(me, ""))
