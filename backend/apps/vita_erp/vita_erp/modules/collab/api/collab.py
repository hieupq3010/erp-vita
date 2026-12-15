"""Endpoint mod_collab: guard module -> dịch vụ (dịch vụ tự kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import collab_service as svc

M = "mod_collab"


def _json(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


# ---- chat
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_channels() -> list[dict[str, Any]]:
    return svc.list_channels()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_channel(title: str, kind: str = "CHANNEL", members: Any = None) -> dict[str, Any]:
    return svc.create_channel(title, kind, _json(members, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def find_or_create_dm(other: str) -> dict[str, Any]:
    return svc.find_or_create_dm(other)


@frappe.whitelist()
@module_guard(M)
@map_errors
def messages(channel: str, after_seq: Any = 0, limit: Any = 100) -> list[dict[str, Any]]:
    return svc.messages(channel, int(after_seq), int(limit))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_message(channel: str, body: str, parent_seq: Any = 0) -> dict[str, Any]:
    return svc.post_message(channel, body, int(parent_seq))


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_threads() -> list[dict[str, Any]]:
    return svc.list_threads()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_task_from_message(
    channel: str, seq: Any, assignee: str = "", due_date: str = ""
) -> dict[str, Any]:
    return svc.create_task_from_message(channel, int(seq), assignee, due_date)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def mark_read(channel: str, seq: Any) -> dict[str, Any]:
    return svc.mark_read(channel, int(seq))


# ---- họp
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_meetings() -> list[dict[str, Any]]:
    return svc.list_meetings()


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_meeting(name: str) -> dict[str, Any]:
    return svc.get_meeting(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_meeting(title: str, starts_at: str, ends_at: str, participants: Any = None, agenda: Any = None, room: str = "", meeting_link: str = "", remind_minutes: Any = 15) -> dict[str, Any]:  # fmt: skip
    return svc.create_meeting(
        title,
        starts_at,
        ends_at,
        _json(participants, {}),
        _json(agenda, []),
        room,
        meeting_link,
        int(remind_minutes),
    )


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_rooms() -> list[dict[str, Any]]:
    return svc.list_rooms()


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_finalize(name: str, minutes: str = "", action_items: Any = None) -> dict[str, Any]:
    return svc.simulate_finalize(name, minutes, _json(action_items, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def finalize_minutes(name: str, minutes: str = "", action_items: Any = None) -> dict[str, Any]:
    return svc.finalize_minutes(name, minutes, _json(action_items, []))


# ---- lịch
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_events(start: str, end: str) -> list[dict[str, Any]]:
    return svc.list_events(start, end)


@frappe.whitelist()
@module_guard(M)
@map_errors
def check_conflicts(
    starts_at: str, ends_at: str, attendees: Any = None, room: str = ""
) -> list[dict[str, Any]]:
    return svc.check_conflicts(starts_at, ends_at, _json(attendees, []), room)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_event(title: str, starts_at: str, ends_at: str, visibility: str = "PUBLIC", attendees: Any = None,
                 room: str = "", kind: str = "MEETING", remind_minutes: Any = 15, force: Any = 0,
                 recurrence: str = "NONE", recur_until: str = "") -> dict[str, Any]:  # fmt: skip
    return svc.create_event(title, starts_at, ends_at, visibility, _json(attendees, []), room, kind,
                            int(remind_minutes), bool(int(force)), recurrence, recur_until)  # fmt: skip


@frappe.whitelist()
@module_guard(M)
@map_errors
def free_busy(users: Any, start: str, end: str) -> dict[str, list[dict[str, str]]]:
    return svc.free_busy(_json(users, []), start, end)


@frappe.whitelist()
@module_guard(M)
@map_errors
def my_reminders(now: str = "") -> list[dict[str, Any]]:
    return svc.my_reminders(now or None)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def rsvp(name: str, answer: str) -> dict[str, Any]:
    return svc.rsvp(name, answer)


@frappe.whitelist()
@module_guard(M)
@map_errors
def get_event(name: str) -> dict[str, Any]:
    from ..services import reminder_service

    return reminder_service.get_event(name)
