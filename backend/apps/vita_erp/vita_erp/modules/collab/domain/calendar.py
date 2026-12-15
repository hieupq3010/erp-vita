"""Lịch dùng chung: hiển thị theo quyền riêng tư, phát hiện xung đột phòng/người. Hàm thuần."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import cast

from vita_erp.vita_core.errors import InvalidArgumentError


class Visibility(str, Enum):
    PRIVATE = "PRIVATE"
    PUBLIC = "PUBLIC"


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    organizer: str
    start: datetime
    end: datetime
    visibility: Visibility = Visibility.PUBLIC
    attendees: frozenset[str] = frozenset()
    room: str = ""
    cancelled: bool = False

    @property
    def participants(self) -> frozenset[str]:
        return self.attendees | {self.organizer}


@dataclass(frozen=True)
class Conflict:
    kind: str  # "room" | "person"
    resource: str
    other_id: str


@dataclass(frozen=True)
class VisibleEvent:
    id: str
    title: str
    start: datetime
    end: datetime
    busy_only: bool


def validate_event(ev: Event) -> Event:
    if not ev.title.strip():
        raise InvalidArgumentError("Sự kiện cần tiêu đề.")
    if ev.end <= ev.start:
        raise InvalidArgumentError("Giờ kết thúc phải sau giờ bắt đầu.")
    return ev


def overlaps(a: Event, b: Event) -> bool:
    """Khoảng nửa mở [start, end): hai sự kiện liền kề KHÔNG trùng. Đối xứng."""
    return a.start < b.end and b.start < a.end


def conflicts_between(a: Event, b: Event) -> frozenset[tuple[str, str]]:
    """Tập (kind, resource) trùng giữa hai sự kiện. Đối xứng: f(a,b) == f(b,a). Hủy -> rỗng."""
    if a.cancelled or b.cancelled or a.id == b.id or not overlaps(a, b):
        return frozenset()
    out: set[tuple[str, str]] = set()
    if a.room and a.room == b.room:
        out.add(("room", a.room))
    out |= {("person", p) for p in a.participants & b.participants}
    return frozenset(out)


def find_conflicts(new: Event, existing: Sequence[Event]) -> tuple[Conflict, ...]:
    res: list[Conflict] = []
    for e in existing:
        for kind, resource in sorted(conflicts_between(new, e)):
            res.append(Conflict(kind, resource, e.id))
    return tuple(res)


BUSY_STATUS = "BUSY"
CONFLICT_STATUS = "CONFLICT"


def conflict_view(c: Conflict, other: Event, viewer: str) -> dict[str, object]:
    """Xung đột trả cho client. Sự kiện RIÊNG TƯ mà `viewer` không phải chủ/người được mời: KHÔNG
    lộ id/tiêu đề/phòng/người dự của sự kiện đó, chỉ giờ + BUSY (`event_id` = None).
    `kind`/`resource` là phòng/người do chính người gọi hỏi, không phải dữ liệu của sự kiện đó."""
    base: dict[str, object] = {
        "kind": c.kind,
        "resource": c.resource,
        "start": other.start.isoformat(),
        "end": other.end.isoformat(),
    }
    if can_see_details(other, viewer):
        return {
            **base,
            "other_id": other.id,
            "event_id": other.id,
            "status": CONFLICT_STATUS,
            "is_private": other.visibility is Visibility.PRIVATE,
        }
    return {**base, "other_id": None, "event_id": None, "status": BUSY_STATUS, "is_private": True}


def conflict_views(
    found: Sequence[Conflict], existing: Sequence[Event], viewer: str
) -> list[dict[str, object]]:
    by_id = {e.id: e for e in existing}
    return [conflict_view(c, by_id[c.other_id], viewer) for c in found if c.other_id in by_id]


def room_over_capacity(attendee_count: int, capacity: int) -> bool:
    """Quá sức chứa chỉ cảnh báo, không chặn."""
    return capacity > 0 and attendee_count > capacity


REMIND_CHOICES: tuple[int, ...] = (0, 5, 10, 15, 30, 60, 1440)


def parse_rooms(raw: object) -> dict[str, int]:
    """Danh mục phòng họp {tên: sức chứa} từ cấu hình; dòng sai kiểu bị bỏ."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in cast("dict[object, object]", raw).items():
        try:
            cap = int(cast("int | str", v))
        except (TypeError, ValueError):
            continue
        if str(k).strip() and cap >= 0:
            out[str(k).strip()] = cap
    return out


def validate_meeting_link(link: str) -> str:
    """Link họp: rỗng hoặc http(s) dưới 500 ký tự (không nhận scheme khác như javascript:)."""
    text = (link or "").strip()
    if not text:
        return ""
    if len(text) > 500 or not text.lower().startswith(("https://", "http://")):
        raise InvalidArgumentError("Link họp phải bắt đầu bằng http:// hoặc https://.")
    return text


def validate_remind(minutes: int) -> int:
    if int(minutes) not in REMIND_CHOICES:
        raise InvalidArgumentError("Thời điểm nhắc không hợp lệ.")
    return int(minutes)


def can_see_details(ev: Event, viewer: str) -> bool:
    return ev.visibility is Visibility.PUBLIC or viewer in ev.participants


def view_for(ev: Event, viewer: str) -> VisibleEvent:
    """Riêng tư: chỉ chủ + người được mời thấy chi tiết; người khác chỉ thấy "Bận"."""
    if can_see_details(ev, viewer):
        return VisibleEvent(ev.id, ev.title, ev.start, ev.end, busy_only=False)
    return VisibleEvent(ev.id, "Bận", ev.start, ev.end, busy_only=True)


def visible_events(events: Sequence[Event], viewer: str) -> tuple[VisibleEvent, ...]:
    return tuple(view_for(e, viewer) for e in events if not e.cancelled)


RECURRENCES: frozenset[str] = frozenset({"NONE", "DAILY", "WEEKLY", "MONTHLY"})
MAX_OCCURRENCES = 400


def _add_months(d: datetime, n: int) -> datetime | None:
    """Cộng n tháng giữ ngày trong tháng; tháng không có ngày đó (31, 30, 29/2) thì bỏ kỳ này."""
    idx = d.month - 1 + n
    try:
        return d.replace(year=d.year + idx // 12, month=idx % 12 + 1)
    except ValueError:
        return None


def expand_occurrences(
    start: datetime, end: datetime, rule: str, until: date | None, lo: datetime, hi: datetime
) -> tuple[tuple[datetime, datetime], ...]:
    """Các lần xảy ra (start, end) của sự kiện lặp giao khoảng [lo, hi). NONE: chính nó nếu giao.

    Lần đầu luôn là (start, end); DAILY +1 ngày, WEEKLY +7 ngày, MONTHLY +1 tháng (cùng ngày);
    dừng sau `until` (gồm cả ngày đó) hoặc sau MAX_OCCURRENCES lần.
    """
    if rule not in RECURRENCES:
        raise InvalidArgumentError("Kiểu lặp không hợp lệ.")
    length = end - start
    out: list[tuple[datetime, datetime]] = []
    for i in range(MAX_OCCURRENCES):
        if rule == "NONE":
            s: datetime | None = start if i == 0 else None
        elif rule == "DAILY":
            s = start + timedelta(days=i)
        elif rule == "WEEKLY":
            s = start + timedelta(days=7 * i)
        else:
            s = _add_months(start, i)
        if s is None:
            if rule == "NONE":
                break
            continue
        if until is not None and s.date() > until:
            break
        if s >= hi:
            break
        if s + length > lo:
            out.append((s, s + length))
    return tuple(out)


def validate_recurrence(rule: str, start: datetime, until: date | None) -> None:
    if rule not in RECURRENCES:
        raise InvalidArgumentError("Kiểu lặp không hợp lệ.")
    if rule != "NONE" and until is not None and until < start.date():
        raise InvalidArgumentError("Ngày kết thúc lặp phải từ ngày bắt đầu trở đi.")


def due_reminders(
    items: Sequence[tuple[str, datetime, int]], now: datetime, window_min: int = 1
) -> tuple[str, ...]:
    """Id sự kiện cần nhắc: đã tới (start - remind) nhưng chưa bắt đầu; remind <= 0 là không nhắc.

    `window_min` chỉ để job chạy trễ vẫn bắt được: nhắc nếu now trong [start-remind, start).
    """
    out: list[str] = []
    for ev_id, start, remind in items:
        if remind <= 0:
            continue
        if start - timedelta(minutes=remind + max(0, window_min - 1)) <= now < start:
            out.append(ev_id)
    return tuple(out)


def merge_busy(
    spans: Sequence[tuple[datetime, datetime]],
) -> tuple[tuple[datetime, datetime], ...]:
    """Gộp các khoảng bận chồng/liền nhau thành dải liên tục, sắp theo thời gian."""
    out: list[tuple[datetime, datetime]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return tuple(out)


RSVP_VALUES: frozenset[str] = frozenset({"YES", "NO", "MAYBE"})


def validate_rsvp(ev: Event, user: str, answer: str) -> str:
    if user not in ev.attendees:
        raise InvalidArgumentError("Bạn không nằm trong danh sách mời.")
    if answer not in RSVP_VALUES:
        raise InvalidArgumentError("Trả lời không hợp lệ.")
    return answer
