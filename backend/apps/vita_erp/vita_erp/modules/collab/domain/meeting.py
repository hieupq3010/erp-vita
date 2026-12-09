# ruff: noqa: E501
"""Cuộc họp: agenda, vai trò, biên bản, action items -> kế hoạch sinh việc idempotent."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError


class MeetingRole(str, Enum):
    CHAIR = "CHAIR"
    SECRETARY = "SECRETARY"
    PRESENTER = "PRESENTER"
    ATTENDEE = "ATTENDEE"


@dataclass(frozen=True)
class AgendaItem:
    title: str
    presenter: str
    minutes: int
    conclusion: str = ""


@dataclass(frozen=True)
class ActionItem:
    id: str  # ổn định trong cuộc họp (do client/biên bản đặt)
    text: str
    assignee: str
    due: date | None = None


@dataclass(frozen=True)
class WorkPlan:
    key: str  # idempotency key gửi sang WorkItemPort
    item: ActionItem


def validate_agenda(items: Sequence[AgendaItem]) -> tuple[AgendaItem, ...]:
    for i in items:
        if not i.title.strip():
            raise InvalidArgumentError("Mục chương trình cần tiêu đề.")
        if i.minutes < 0 or i.minutes > 600:
            raise InvalidArgumentError("Thời lượng 0-600 phút.")
    return tuple(items)


def total_minutes(items: Sequence[AgendaItem]) -> int:
    return sum(i.minutes for i in items)


def can_finalize_minutes(user: str, organizer: str, roles: Mapping[str, MeetingRole]) -> bool:
    return user == organizer or roles.get(user) in (MeetingRole.CHAIR, MeetingRole.SECRETARY)


def require_finalize(user: str, organizer: str, roles: Mapping[str, MeetingRole]) -> None:
    if not can_finalize_minutes(user, organizer, roles):
        raise PermissionDeniedError("Chỉ người tổ chức, chủ trì hoặc thư ký mới chốt biên bản.")


def validate_action_items(items: Sequence[ActionItem]) -> tuple[ActionItem, ...]:
    seen: set[str] = set()
    for a in items:
        if not a.id.strip() or not a.text.strip():
            raise InvalidArgumentError("Action item cần mã và nội dung.")
        if a.id in seen:
            raise InvalidArgumentError(f"Action item trùng mã: {a.id}")
        seen.add(a.id)
        if not a.assignee.strip():
            raise InvalidArgumentError("Action item cần người thực hiện.")
    return tuple(items)


def idempotency_key(meeting_id: str, action_id: str) -> str:
    return f"meeting:{meeting_id}:{action_id}"


def plan_work_items(
    meeting_id: str, items: Sequence[ActionItem], created: Mapping[str, str]
) -> tuple[WorkPlan, ...]:
    """Chỉ action item CHƯA có việc (`created`: action id -> mã việc không rỗng). Gọi lại = rỗng."""
    ok = validate_action_items(items)
    return tuple(
        WorkPlan(idempotency_key(meeting_id, a.id), a) for a in ok if not created.get(a.id)
    )


def merge_created(created: Mapping[str, str], results: Mapping[str, str]) -> dict[str, str]:
    """Gộp kết quả port; ref rỗng (module đích tắt) KHÔNG được ghi để lần sau sinh lại; không ghi đè ref cũ."""
    out = {k: v for k, v in created.items() if v}
    for k, v in results.items():
        if v and k not in out:
            out[k] = v
    return out


def overdue_conclusions(
    items: Sequence[ActionItem], done_ids: frozenset[str], today: date
) -> tuple[str, ...]:
    """Kết luận quá hạn (tô đỏ) chưa xong."""
    return tuple(
        a.id for a in items if a.due is not None and a.due < today and a.id not in done_ids
    )
