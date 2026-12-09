"""State machine Việc (Work Item) + 4 cột Kanban. Hàm thuần, không I/O.

Cột: OPEN (mo) / WORKING (dang_lam) / REVIEW (cho_duyet) / DONE (xong). CANCELLED không kéo được.
Cờ `require_review` (mặc định BẬT, theo Kết luận cuộc họp "luôn bật duyệt"): khi bật, người làm
chuyển sang Xong thì việc dừng ở Chờ duyệt; chỉ người giao mới chốt Xong. Khi tắt: Xong thẳng
(hành vi `kanban.py` ngày 29/11 của nguồn).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError


class Status(str, Enum):
    OPEN = "Open"
    WORKING = "Working"
    PENDING_REVIEW = "Pending Review"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class Column(str, Enum):
    OPEN = "mo"
    WORKING = "dang_lam"
    REVIEW = "cho_duyet"
    DONE = "xong"


class Role(str, Enum):
    ASSIGNER = "assigner"  # người giao / chủ / quản lý dự án
    ASSIGNEE = "assignee"
    CO_WORKER = "co_worker"
    WATCHER = "watcher"
    OTHER = "other"


COLUMNS: tuple[Column, ...] = (Column.OPEN, Column.WORKING, Column.REVIEW, Column.DONE)
_COLUMN_OF: dict[Status, Column] = {
    Status.OPEN: Column.OPEN,
    Status.WORKING: Column.WORKING,
    Status.PENDING_REVIEW: Column.REVIEW,
    Status.COMPLETED: Column.DONE,
}
_EDITORS = frozenset({Role.ASSIGNER, Role.ASSIGNEE, Role.CO_WORKER})

ERR_CANCELLED = "Việc đã hủy, không chuyển cột được."
ERR_SAME = "Việc đang ở cột này rồi."
ERR_PENDING = "Việc đang chờ duyệt kết quả, chỉ người giao việc mới chuyển được."
ERR_DENIED = "Bạn không chuyển việc này sang cột đó được."
ERR_REASON = "Trả lại việc bắt buộc nhập lý do."


@dataclass(frozen=True)
class Move:
    new_status: Status
    action: str  # start | reopen | pause | submit | complete | approve | return | request_review
    needs_reason: bool = False


def column_of(status: Status) -> Column | None:
    """Cột hiển thị của trạng thái; Cancelled không thuộc cột nào."""
    return _COLUMN_OF.get(status)


def reachable_columns(status: Status, role: Role, require_review: bool) -> tuple[Column, ...]:
    """Cột đích hợp lệ (để UI chỉ cho kéo vào đó). Nhất quán với `plan_move`."""
    out: list[Column] = []
    for col in COLUMNS:
        try:
            plan_move(status, col, role, require_review, reason="x")
        except (InvalidArgumentError, PermissionDeniedError):
            continue
        out.append(col)
    return tuple(out)


def plan_move(  # noqa: C901
    status: Status, target: Column, role: Role, require_review: bool, reason: str = ""
) -> Move:
    if status is Status.CANCELLED:
        raise InvalidArgumentError(ERR_CANCELLED)
    current = _COLUMN_OF[status]
    if current is target:
        raise InvalidArgumentError(ERR_SAME)

    if status is Status.PENDING_REVIEW:
        if role is Role.ASSIGNER:
            if target is Column.WORKING:
                if not reason.strip():
                    raise InvalidArgumentError(ERR_REASON)
                return Move(Status.WORKING, "return", needs_reason=True)
            if target is Column.DONE:
                return Move(Status.COMPLETED, "approve")
            raise PermissionDeniedError(ERR_DENIED)
        if role is Role.ASSIGNEE and not require_review and target is Column.DONE:
            return Move(Status.COMPLETED, "complete")  # cờ đã tắt sau khi gửi duyệt
        raise PermissionDeniedError(ERR_PENDING)

    if role not in _EDITORS:
        raise PermissionDeniedError(ERR_DENIED)

    if status is Status.COMPLETED:
        if target is Column.OPEN:
            return Move(Status.OPEN, "reopen")
        raise PermissionDeniedError(ERR_DENIED)

    # status ∈ {OPEN, WORKING}
    if target in (Column.OPEN, Column.WORKING):
        return Move(Status.WORKING if target is Column.WORKING else Status.OPEN, "start")
    if target is Column.DONE:
        if role is Role.ASSIGNER:
            return Move(Status.COMPLETED, "complete")
        if require_review:
            return Move(Status.PENDING_REVIEW, "submit")
        if role is Role.ASSIGNEE:
            return Move(Status.COMPLETED, "complete")
        raise PermissionDeniedError(ERR_DENIED)
    if target is Column.REVIEW:
        if require_review and role is not Role.ASSIGNER:
            return Move(Status.PENDING_REVIEW, "request_review")
        raise PermissionDeniedError(ERR_DENIED)
    raise PermissionDeniedError(ERR_DENIED)  # pragma: no cover


def role_of(
    user: str, *, assigner: str, assignee: str, co_workers: frozenset[str],
    watchers: frozenset[str], managers: frozenset[str] = frozenset(),
) -> Role:  # fmt: skip
    if user == assigner or user in managers:
        return Role.ASSIGNER
    if user == assignee:
        return Role.ASSIGNEE
    if user in co_workers:
        return Role.CO_WORKER
    if user in watchers:
        return Role.WATCHER
    return Role.OTHER
