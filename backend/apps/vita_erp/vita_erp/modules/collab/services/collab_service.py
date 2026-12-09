# ruff: noqa: E501
"""Dịch vụ Chat/Họp/Lịch (ORM Frappe). Quyết định nghiệp vụ nằm ở `domain/`."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, requested_modules, write_audit

from .. import ports
from ..domain import calendar as cal
from ..domain import chat as ch
from ..domain import meeting as mt

MODULE = "mod_collab"
CHANNEL = "Vita Chat Channel"
MESSAGE = "Vita Chat Message"
MEETING = "Vita Meeting"
EVENT = "Vita Calendar Event"


def _get(doctype: str, name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(doctype, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{doctype} {name} not found") from e


def _jload(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    return json.loads(raw) if isinstance(raw, str) else raw


def _members(doc: Any) -> frozenset[str]:
    return frozenset(str(m) for m in _jload(doc.members_json, []))


def _channel_for_member(name: str, *, lock: bool = False) -> Any:
    """Không phải thành viên -> NotFound (không lộ sự tồn tại kênh)."""
    doc = _get(CHANNEL, name, lock=lock)
    if not ch.can_read(_members(doc), frappe.session.user):
        raise NotFoundError(f"{CHANNEL} {name} not found")
    return doc


# ------------------------------------------------------------ Chat
def create_channel(title: str, kind: str, members: list[str]) -> dict[str, Any]:
    check(MODULE, "create")
    k = ch.Kind(kind)
    if k is ch.Kind.DM:
        raise InvalidArgumentError("Dùng find_or_create_dm cho kênh 1-1.")
    if not title.strip():
        raise InvalidArgumentError("Tên kênh bắt buộc.")
    mem = ch.normalize_members(k, frappe.session.user, members)
    doc = frappe.get_doc({"doctype": CHANNEL, "title": title.strip()[:140], "kind": k.value,
                          "members_json": json.dumps(sorted(mem)), "read_state_json": "{}", "last_seq": 0})  # fmt: skip
    doc.insert()
    return {"name": doc.name}


def find_or_create_dm(other: str) -> dict[str, Any]:
    """Idempotent: mỗi cặp đúng một kênh (tên xác định từ cặp)."""
    check(MODULE, "create")
    me = frappe.session.user
    name = ch.dm_channel_name(me, other)
    if frappe.db.exists(CHANNEL, name):
        return {"name": name, "created": False}
    mem = ch.normalize_members(ch.Kind.DM, me, [other])
    doc = frappe.get_doc({"doctype": CHANNEL, "title": ch.dm_key(me, other), "kind": ch.Kind.DM.value,
                          "dm_key": ch.dm_key(me, other), "members_json": json.dumps(sorted(mem)),
                          "read_state_json": "{}", "last_seq": 0})  # fmt: skip
    doc.name = name
    try:
        doc.insert()
    except frappe.DuplicateEntryError:
        return {"name": name, "created": False}
    return {"name": name, "created": True}


def list_channels() -> list[dict[str, Any]]:
    check(MODULE, "read")
    me = frappe.session.user
    out: list[dict[str, Any]] = []
    for r in frappe.get_all(CHANNEL, fields=["name", "title", "kind", "members_json", "read_state_json", "last_seq"],
                            order_by="modified desc", limit_page_length=500):  # fmt: skip
        mem = frozenset(str(m) for m in _jload(r["members_json"], []))
        if me not in mem:
            continue
        last_read = int(_jload(r["read_state_json"], {}).get(me, 0))
        out.append({"name": r["name"], "title": r["title"], "kind": r["kind"], "members": sorted(mem),
                    "unread": max(0, int(r["last_seq"] or 0) - last_read)})  # fmt: skip
    return out


def messages(channel: str, after_seq: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    check(MODULE, "read")
    _channel_for_member(channel)
    rows = frappe.get_all(MESSAGE, filters={"channel": channel, "seq": [">", int(after_seq)]},
                          fields=["name", "seq", "sender", "body", "creation"], order_by="seq asc",
                          limit_page_length=min(int(limit), 200))  # fmt: skip
    return [{**r, "creation": str(r["creation"])} for r in rows]


def post_message(channel: str, body: str) -> dict[str, Any]:
    check(MODULE, "write")
    doc = _channel_for_member(channel, lock=True)  # khóa kênh -> seq tuần tự
    text = ch.validate_post(_members(doc), frappe.session.user, body)
    seq = int(doc.last_seq or 0) + 1
    frappe.get_doc({"doctype": MESSAGE, "channel": channel, "seq": seq,
                    "sender": frappe.session.user, "body": text}).insert()  # fmt: skip
    doc.last_seq = seq
    doc.save()
    return {"channel": channel, "seq": seq}


def mark_read(channel: str, seq: int) -> dict[str, Any]:
    check(MODULE, "read")
    me = frappe.session.user
    doc = _channel_for_member(channel, lock=True)
    state = _jload(doc.read_state_json, {})
    state[me] = ch.advance_read(int(state.get(me, 0)), min(int(seq), int(doc.last_seq or 0)))
    doc.read_state_json = json.dumps(state)
    doc.save()
    return {"channel": channel, "last_read": state[me]}


# ------------------------------------------------------------ Họp
def _meeting_record(doc: Any) -> rbac.Record:
    """Người được mời coi như chủ bản ghi khi đọc: dữ liệu họp là của người tham dự, không theo phòng ban."""
    me = frappe.session.user
    invited = me in _jload(doc.participants_json, {})
    return rbac.Record(
        owner=me if invited else (doc.organizer or doc.owner),
        department=getattr(doc, "department", None),
    )


def create_meeting(title: str, starts_at: str, ends_at: str, participants: dict[str, str] | None = None,
                   agenda: list[dict[str, Any]] | None = None, room: str = "") -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    s, e = datetime.fromisoformat(starts_at), datetime.fromisoformat(ends_at)
    cal.validate_event(cal.Event("new", title, frappe.session.user, s, e))
    items = mt.validate_agenda([mt.AgendaItem(str(a.get("title", "")), str(a.get("presenter", "")),
                                              int(a.get("minutes", 0)), str(a.get("conclusion", "")))
                                for a in (agenda or [])])  # fmt: skip
    roles = {u: mt.MeetingRole(r).value for u, r in (participants or {}).items()}
    doc = frappe.get_doc({
        "doctype": MEETING, "title": title.strip()[:140], "organizer": frappe.session.user,
        "starts_at": s, "ends_at": e, "room": room, "status": "DRAFT",
        "participants_json": json.dumps(roles),
        "agenda_json": json.dumps([i.__dict__ for i in items]),
        "action_items_json": json.dumps({"items": [], "created": {}}),
    })  # fmt: skip
    doc.insert()
    write_audit(MEETING, doc.name, "create")
    return {"name": doc.name}


def _action_items(raw: dict[str, Any]) -> list[mt.ActionItem]:
    return [mt.ActionItem(str(i["id"]), str(i["text"]), str(i["assignee"]),
                          date.fromisoformat(i["due"]) if i.get("due") else None)
            for i in raw.get("items", [])]  # fmt: skip


def simulate_finalize(
    name: str, minutes: str, action_items: list[dict[str, Any]]
) -> dict[str, Any]:
    """Không ghi DB: cho biết việc nào sẽ được sinh."""
    doc = _get(MEETING, name)
    check(MODULE, "read", _meeting_record(doc))
    items = [mt.ActionItem(str(i["id"]), str(i["text"]), str(i["assignee"]),
                           date.fromisoformat(i["due"]) if i.get("due") else None) for i in action_items]  # fmt: skip
    state = _jload(doc.action_items_json, {"items": [], "created": {}})
    plan = mt.plan_work_items(name, items, state.get("created", {}))
    return {"would_create": [p.key for p in plan]}


def finalize_minutes(name: str, minutes: str, action_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Chốt biên bản + sinh việc qua WorkItemPort. Idempotent: gọi lại không sinh trùng."""
    doc = _get(MEETING, name, lock=True)
    check(MODULE, "write", _meeting_record(doc))
    roles = {u: mt.MeetingRole(r) for u, r in _jload(doc.participants_json, {}).items()}
    mt.require_finalize(frappe.session.user, doc.organizer, roles)
    items = [mt.ActionItem(str(i["id"]), str(i["text"]), str(i["assignee"]),
                           date.fromisoformat(i["due"]) if i.get("due") else None) for i in action_items]  # fmt: skip
    state = _jload(doc.action_items_json, {"items": [], "created": {}})
    plan = mt.plan_work_items(name, items, state.get("created", {}))
    port = ports.work_item_port(requested_modules())
    results = {
        p.item.id: port.create_work_item(p.key, p.item.text, p.item.assignee, doc.organizer, p.item.due,
                                         MEETING, name)
        for p in plan
    }  # fmt: skip
    created = mt.merge_created(state.get("created", {}), results)
    doc.action_items_json = json.dumps({
        "items": [{"id": a.id, "text": a.text, "assignee": a.assignee, "due": a.due.isoformat() if a.due else None}
                  for a in items],
        "created": created,
    })  # fmt: skip
    doc.minutes = minutes
    doc.status = "FINAL"
    doc.save()
    write_audit(MEETING, name, "finalize", {"new_items": len([v for v in results.values() if v])})
    return {
        "name": name,
        "created": created,
        "pending": [p.item.id for p in plan if not results.get(p.item.id)],
    }


def get_meeting(name: str) -> dict[str, Any]:
    doc = _get(MEETING, name)
    check(MODULE, "read", _meeting_record(doc))
    state = _jload(doc.action_items_json, {"items": [], "created": {}})
    return {
        "name": doc.name, "title": doc.title, "organizer": doc.organizer, "status": doc.status,
        "starts_at": str(doc.starts_at), "ends_at": str(doc.ends_at), "room": doc.room,
        "participants": _jload(doc.participants_json, {}), "agenda": _jload(doc.agenda_json, []),
        "minutes": doc.minutes or "", "action_items": state.get("items", []), "created": state.get("created", {}),
        "overdue": list(mt.overdue_conclusions(_action_items(state), frozenset(), date.today())),
    }  # fmt: skip


def list_meetings() -> list[dict[str, Any]]:
    check(MODULE, "read")
    me = frappe.session.user
    rows = frappe.get_all(MEETING, fields=["name", "title", "organizer", "status", "starts_at", "participants_json"],
                          order_by="starts_at desc", limit_page_length=200)  # fmt: skip
    return [{"name": r["name"], "title": r["title"], "status": r["status"], "starts_at": str(r["starts_at"])}
            for r in rows if r["organizer"] == me or me in _jload(r["participants_json"], {})]  # fmt: skip


# ------------------------------------------------------------ Lịch
def _event_of(r: dict[str, Any]) -> cal.Event:
    return cal.Event(
        id=r["name"], title=r["title"], organizer=r["organizer"], start=r["starts_at"], end=r["ends_at"],
        visibility=cal.Visibility(r.get("visibility") or "PUBLIC"),
        attendees=frozenset(_jload(r.get("attendees_json"), [])), room=r.get("room") or "",
        cancelled=(r.get("status") == "CANCELLED"),
    )  # fmt: skip


_EV_FIELDS = ["name", "title", "organizer", "starts_at", "ends_at", "visibility", "attendees_json",
              "room", "status", "kind"]  # fmt: skip


def _events_between(start: datetime, end: datetime) -> list[cal.Event]:
    rows = frappe.get_all(EVENT, filters={"starts_at": ["<", end], "ends_at": [">", start]},
                          fields=_EV_FIELDS, limit_page_length=1000)  # fmt: skip
    return [_event_of(r) for r in rows]


def list_events(start: str, end: str) -> list[dict[str, Any]]:
    check(MODULE, "read")
    lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end)
    rows = frappe.get_all(EVENT, filters={"starts_at": ["<", hi], "ends_at": [">", lo]},
                          fields=_EV_FIELDS, limit_page_length=1000)  # fmt: skip
    meta = {r["name"]: r for r in rows}
    me = frappe.session.user
    out: list[dict[str, Any]] = []
    for v in cal.visible_events([_event_of(r) for r in rows], me):
        r = meta[v.id]
        mine = me == r["organizer"] or me in _jload(r.get("attendees_json"), [])
        out.append({
            "id": v.id, "title": v.title, "start": v.start.isoformat(), "end": v.end.isoformat(),
            "busy_only": v.busy_only, "mine": mine,
            # Người ngoài phạm vi chỉ thấy "Bận": ẩn loại và phòng.
            "kind": "BUSY" if v.busy_only else (r.get("kind") or "MEETING"),
            "room": "" if v.busy_only else (r.get("room") or ""),
        })  # fmt: skip
    return out


def _draft(
    title: str, starts_at: str, ends_at: str, visibility: str, attendees: list[str], room: str
) -> cal.Event:
    return cal.validate_event(cal.Event(
        "new", title, frappe.session.user, datetime.fromisoformat(starts_at), datetime.fromisoformat(ends_at),
        cal.Visibility(visibility), frozenset(attendees), room,
    ))  # fmt: skip


def check_conflicts(
    starts_at: str, ends_at: str, attendees: list[str], room: str = ""
) -> list[dict[str, str]]:
    check(MODULE, "read")
    ev = _draft("x", starts_at, ends_at, "PUBLIC", attendees, room)
    found = cal.find_conflicts(ev, _events_between(ev.start, ev.end))
    return [{"kind": c.kind, "resource": c.resource, "other_id": c.other_id} for c in found]


def create_event(title: str, starts_at: str, ends_at: str, visibility: str = "PUBLIC", attendees: list[str] | None = None,
                 room: str = "", kind: str = "MEETING", remind_minutes: int = 15, force: bool = False) -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    ev = _draft(title, starts_at, ends_at, visibility, attendees or [], room)
    found = cal.find_conflicts(ev, _events_between(ev.start, ev.end))
    if found and not force:
        return {"created": False, "conflicts": [{"kind": c.kind, "resource": c.resource, "other_id": c.other_id} for c in found]}  # fmt: skip
    doc = frappe.get_doc({
        "doctype": EVENT, "title": title.strip()[:140], "organizer": frappe.session.user,
        "starts_at": ev.start, "ends_at": ev.end, "kind": kind, "visibility": visibility, "status": "CONFIRMED",
        "room": room, "attendees_json": json.dumps(sorted(ev.attendees)), "rsvp_json": "{}",
        "remind_minutes": int(remind_minutes),
    })  # fmt: skip
    doc.insert()
    return {"created": True, "name": doc.name, "conflicts": []}


def rsvp(name: str, answer: str) -> dict[str, Any]:
    check(MODULE, "read")
    doc = _get(EVENT, name, lock=True)
    ev = _event_of(doc.as_dict())
    if not cal.can_see_details(ev, frappe.session.user):
        raise NotFoundError(f"{EVENT} {name} not found")
    ans = cal.validate_rsvp(ev, frappe.session.user, answer)
    state = _jload(doc.rsvp_json, {})
    state[frappe.session.user] = ans
    doc.rsvp_json = json.dumps(state)
    doc.save()
    return {"name": name, "answer": ans}
