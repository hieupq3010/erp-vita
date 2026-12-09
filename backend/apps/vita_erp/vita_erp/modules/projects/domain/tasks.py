"""Phân hệ Việc cá nhân: lọc theo vai, nhóm theo hạn, sắp xếp, lặp lại, bản tin 07:00. Hàm thuần."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from vita_erp.vita_core.errors import InvalidArgumentError

from .workflow import Role, Status

# Tab "vai của tôi" trong màn Việc của tôi.
TAB_MINE = "mine"  # Tôi làm
TAB_SUPPORT = "support"  # Tôi hỗ trợ
TAB_ASSIGNED = "assigned"  # Tôi giao
TAB_WATCH = "watch"  # Tôi theo dõi
TAB_ALL = "all"
TABS: tuple[str, ...] = (TAB_MINE, TAB_SUPPORT, TAB_ASSIGNED, TAB_WATCH, TAB_ALL)
_TAB_ROLE: dict[str, Role] = {
    TAB_MINE: Role.ASSIGNEE,
    TAB_SUPPORT: Role.CO_WORKER,
    TAB_ASSIGNED: Role.ASSIGNER,
    TAB_WATCH: Role.WATCHER,
}

SORTS: tuple[str, ...] = ("due", "created", "title", "status")
GROUPS: tuple[str, ...] = ("overdue", "today", "tomorrow", "week", "later", "none", "done")
FINISHED = frozenset({Status.COMPLETED, Status.CANCELLED})

FREQUENCIES: tuple[str, ...] = ("DAILY", "WEEKLY", "MONTHLY")
MAX_ASSIGNEES = 10
MAX_TITLE = 140
MAX_COMMENT = 2000
MAX_ATTACH_BYTES = 5 * 1024 * 1024
MAX_ATTACH_COUNT = 10
ATTACH_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "application/pdf",
        "text/plain",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)


def tab_of(role: Role) -> str | None:
    for tab, r in _TAB_ROLE.items():
        if r is role:
            return tab
    return None


def in_tab(tab: str, role: Role) -> bool:
    if tab not in TABS:
        raise InvalidArgumentError("Tab không hợp lệ.")
    if tab == TAB_ALL:
        return role is not Role.OTHER
    return _TAB_ROLE[tab] is role


def role_counts(roles: Iterable[Role]) -> dict[str, int]:
    out = dict.fromkeys(TABS, 0)
    for r in roles:
        if r is Role.OTHER:
            continue
        out[TAB_ALL] += 1
        t = tab_of(r)
        if t:
            out[t] += 1
    return out


def group_of(due: date | None, today: date, status: Status) -> str:
    """Nhóm theo hạn: quá hạn / hôm nay / ngày mai / tuần này / sau đó / chưa có hạn / đã xong."""
    if status in FINISHED:
        return "done"
    if due is None:
        return "none"
    if due < today:
        return "overdue"
    if due == today:
        return "today"
    if due == today + timedelta(days=1):
        return "tomorrow"
    if due <= today + timedelta(days=7):
        return "week"
    return "later"


def matches(query: str, row: Mapping[str, Any]) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    hay = " ".join(str(row.get(k) or "") for k in ("name", "title", "assignee", "assigned_by"))
    return q in hay.lower()


_STATUS_ORDER = {
    Status.PENDING_REVIEW: 0,
    Status.WORKING: 1,
    Status.OPEN: 2,
    Status.COMPLETED: 3,
    Status.CANCELLED: 4,
}


def sort_rows(rows: Sequence[Mapping[str, Any]], key: str) -> list[Mapping[str, Any]]:
    if key not in SORTS:
        raise InvalidArgumentError("Cách sắp xếp không hợp lệ.")
    if key == "due":
        return sorted(
            rows, key=lambda r: (r.get("due_date") is None, r.get("due_date") or "", r["title"])
        )
    if key == "created":
        return sorted(rows, key=lambda r: str(r.get("creation") or ""), reverse=True)
    if key == "title":
        return sorted(rows, key=lambda r: str(r["title"]).lower())
    return sorted(
        rows, key=lambda r: (_STATUS_ORDER[Status(r["status"])], r.get("due_date") or "9999")
    )


def clean_people(users: Iterable[str], exclude: Iterable[str] = ()) -> list[str]:
    """Bỏ trống/trùng và người bị loại trừ (vd. người làm chính)."""
    ex = {e for e in exclude if e}
    seen: list[str] = []
    for u in users:
        v = str(u).strip()
        if v and v not in ex and v not in seen:
            seen.append(v)
    if len(seen) > MAX_ASSIGNEES:
        raise InvalidArgumentError(f"Tối đa {MAX_ASSIGNEES} người.")
    return seen


def clean_title(title: str) -> str:
    t = title.strip()
    if not t:
        raise InvalidArgumentError("Tên việc bắt buộc.")
    if len(t) > MAX_TITLE:
        raise InvalidArgumentError(f"Tên việc tối đa {MAX_TITLE} ký tự.")
    return t


def clean_comment(text: str) -> str:
    t = text.strip()
    if not t:
        raise InvalidArgumentError("Nội dung bình luận bắt buộc.")
    if len(t) > MAX_COMMENT:
        raise InvalidArgumentError(f"Bình luận tối đa {MAX_COMMENT} ký tự.")
    return t


def check_attachment(file_name: str, content_type: str, size: int, existing: int) -> None:
    if not file_name.strip() or "/" in file_name or "\\" in file_name or ".." in file_name:
        raise InvalidArgumentError("Tên tệp không hợp lệ.")
    if content_type not in ATTACH_TYPES:
        raise InvalidArgumentError("Loại tệp không được hỗ trợ.")
    if size <= 0 or size > MAX_ATTACH_BYTES:
        raise InvalidArgumentError("Tệp phải lớn hơn 0 và tối đa 5 MB.")
    if existing >= MAX_ATTACH_COUNT:
        raise InvalidArgumentError(f"Tối đa {MAX_ATTACH_COUNT} tệp đính kèm mỗi việc.")


def add_checklist(items: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    t = text.strip()
    if not t:
        raise InvalidArgumentError("Nội dung mục checklist bắt buộc.")
    if len(t) > MAX_TITLE:
        raise InvalidArgumentError(f"Mục checklist tối đa {MAX_TITLE} ký tự.")
    if len(items) >= 50:
        raise InvalidArgumentError("Tối đa 50 mục checklist.")
    return [*items, {"text": t, "done": False}]


# ------------------------------------------------------------------ Việc lặp lại
@dataclass(frozen=True)
class Recurrence:
    frequency: str
    weekdays: tuple[int, ...]  # 0 = thứ hai
    month_day: int


def parse_recurrence(frequency: str, weekdays: str, month_day: int) -> Recurrence:
    if frequency not in FREQUENCIES:
        raise InvalidArgumentError("Tần suất không hợp lệ.")
    days: tuple[int, ...] = ()
    if frequency == "WEEKLY":
        try:
            days = tuple(sorted({int(x) for x in weekdays.split(",") if x.strip() != ""}))
        except ValueError as e:
            raise InvalidArgumentError("Thứ trong tuần không hợp lệ.") from e
        if not days or any(d < 0 or d > 6 for d in days):
            raise InvalidArgumentError("Chọn ít nhất một thứ trong tuần (0-6).")
    if frequency == "MONTHLY" and not 1 <= month_day <= 31:
        raise InvalidArgumentError("Ngày trong tháng phải từ 1 đến 31.")
    return Recurrence(frequency, days, month_day if frequency == "MONTHLY" else 0)


def _last_day(y: int, m: int) -> int:
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - timedelta(days=1)).day


def is_due(rec: Recurrence, last_run: date | None, today: date) -> bool:
    """Đến lượt sinh việc hôm nay và chưa sinh hôm nay (idempotent theo `last_run`)."""
    if last_run is not None and last_run >= today:
        return False
    if rec.frequency == "DAILY":
        return True
    if rec.frequency == "WEEKLY":
        return today.weekday() in rec.weekdays
    return today.day == min(rec.month_day, _last_day(today.year, today.month))


# ------------------------------------------------------------------ Bản tin 07:00
@dataclass(frozen=True)
class DigestRow:
    name: str
    title: str
    due: date | None
    status: Status


@dataclass(frozen=True)
class Digest:
    overdue: tuple[DigestRow, ...]
    today: tuple[DigestRow, ...]
    tomorrow: tuple[DigestRow, ...]

    @property
    def empty(self) -> bool:
        return not (self.overdue or self.today or self.tomorrow)


def build_digest(rows: Iterable[DigestRow], today: date) -> Digest:
    od: list[DigestRow] = []
    td: list[DigestRow] = []
    tm: list[DigestRow] = []
    for r in rows:
        g = group_of(r.due, today, r.status)
        if g == "overdue":
            od.append(r)
        elif g == "today":
            td.append(r)
        elif g == "tomorrow":
            tm.append(r)

    def key(r: DigestRow) -> tuple[date, str]:
        return (r.due or date.max, r.title)

    return Digest(
        tuple(sorted(od, key=key)), tuple(sorted(td, key=key)), tuple(sorted(tm, key=key))
    )


def digest_text(d: Digest, today: date) -> str:
    def block(label: str, rows: Sequence[DigestRow]) -> list[str]:
        if not rows:
            return []
        return [f"{label} ({len(rows)}):", *[f"- {r.title} [{r.name}]" for r in rows]]

    lines = [f"Việc của bạn ngày {today.isoformat()}"]
    lines += block("Quá hạn", d.overdue)
    lines += block("Đến hạn hôm nay", d.today)
    lines += block("Đến hạn ngày mai", d.tomorrow)
    return "\n".join(lines)
