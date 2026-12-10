"""Chi tiết sự kiện (RSVP) và job nền nhắc họp/lịch.

Job chạy mỗi 5 phút (hooks `cron`): module tắt thì bỏ qua; mỗi (sự kiện/lần lặp, người) chỉ nhắc 1 lần nhờ
`dedupe_key` của trung tâm thông báo. Không dùng quyền người dùng (chạy hệ thống).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import registry
from vita_erp.vita_core.errors import NotFoundError
from vita_erp.vita_core.frappe_api import check, requested_modules
from vita_erp.vita_core.notify import notify

from ..domain import calendar as cal
from . import collab_service as cs

MODULE = cs.MODULE
JOB_WINDOW_MIN = 5  # chu kỳ cron: bắt được cả khi job chạy trễ một nhịp
MEETING_REMIND_MIN = 15


def get_event(name: str) -> dict[str, Any]:
    """Chi tiết sự kiện cho người được thấy: danh sách mời + trả lời. Người ngoài chỉ "Bận" -> 404."""
    check(MODULE, "read")
    if not frappe.db.exists(cs.EVENT, name):
        raise NotFoundError("event")
    r = frappe.get_doc(cs.EVENT, name).as_dict()
    me = frappe.session.user
    ev = cs._event_of(r)
    if not cal.can_see_details(ev, me):
        raise NotFoundError("event")
    rsvp = cs._jload(r.get("rsvp_json"), {})
    attendees = sorted(ev.attendees)
    return {
        "name": name, "title": r["title"], "organizer": ev.organizer,
        "start": str(r["starts_at"]), "end": str(r["ends_at"]), "room": ev.room,
        "kind": r.get("kind") or "MEETING", "status": r.get("status") or "CONFIRMED",
        "attendees": [{"user": u, "answer": rsvp.get(u, "")} for u in attendees],
        "my_answer": rsvp.get(me, ""), "can_rsvp": me in ev.attendees and not ev.cancelled,
    }  # fmt: skip


def _enabled() -> bool:
    return bool(registry.effective_state(requested_modules()).get(MODULE, False))


def send_event_reminders(now: datetime | None = None) -> dict[str, int]:
    """Nhắc sự kiện lịch (theo `remind_minutes`) và cuộc họp (15 phút trước giờ) cho người tổ chức + người mời."""
    if not _enabled():
        return {"events": 0, "meetings": 0}
    at = now or datetime.now()
    horizon = at + timedelta(days=1)
    sent_events = 0
    for r, s, _e in cs._occurrences(cs._rows_in(at, horizon), at, horizon):
        remind = int(r.get("remind_minutes") or 0)
        if not cal.due_reminders([(r["name"], s, remind)], at, JOB_WINDOW_MIN):
            continue
        sent_events += notify(
            sorted(cs._event_of(r).participants),
            "calendar",
            f"Sắp tới: {r['title']}",
            f"Bắt đầu lúc {s:%H:%M %d/%m}" + (f", phòng {r['room']}" if r.get("room") else ""),
            "/vita/calendar",
            dedupe_key=f"remind:{r['name']}#{s.isoformat()}",
        )
    sent_meetings = 0
    rows = frappe.get_all(
        cs.MEETING,
        filters={
            "status": ["!=", "CANCELLED"],
            "starts_at": [">", at],
            "calendar_event": ["in", ["", None]],
        },
        fields=["name", "title", "organizer", "starts_at", "room", "participants_json"],
        limit_page_length=500,
    )
    for m in rows:
        start = (
            m["starts_at"]
            if isinstance(m["starts_at"], datetime)
            else datetime.fromisoformat(str(m["starts_at"]))
        )
        if not cal.due_reminders([(m["name"], start, MEETING_REMIND_MIN)], at, JOB_WINDOW_MIN):
            continue
        people = [m["organizer"], *cs._jload(m["participants_json"], {})]
        sent_meetings += notify(
            sorted({p for p in people if p}),
            "meeting",
            f"Họp sắp bắt đầu: {m['title']}",
            f"Lúc {start:%H:%M %d/%m}" + (f", phòng {m['room']}" if m.get("room") else ""),
            "/vita/meetings",
            dedupe_key=f"meeting-remind:{m['name']}",
        )
    return {"events": sent_events, "meetings": sent_meetings}
