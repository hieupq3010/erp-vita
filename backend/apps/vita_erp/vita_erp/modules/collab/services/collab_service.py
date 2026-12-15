"""Dịch vụ Chat/Họp/Lịch (ORM Frappe). Quyết định nghiệp vụ nằm ở `domain/`."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, get_setting, requested_modules, write_audit
from vita_erp.vita_core.notify import notify

from .. import ports
from ..domain import calendar as cal
from ..domain import chat as ch
from ..domain import meeting as mt

MODULE = "mod_collab"
CHANNEL = "Vita Chat Channel"
MESSAGE = "Vita Chat Message"
MEETING = "Vita Meeting"
EVENT = "Vita Calendar Event"
_RSVP_LABEL = {"YES": "Tham dự", "MAYBE": "Có thể", "NO": "Không tham dự"}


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
                          fields=["name", "seq", "sender", "body", "creation", "parent_seq", "task_ref"],
                          order_by="seq asc", limit_page_length=min(int(limit), 200))  # fmt: skip
    counts: dict[int, int] = {}
    for r in frappe.get_all(MESSAGE, filters={"channel": channel, "parent_seq": [">", 0]}, fields=["parent_seq"],
                            limit_page_length=5000):  # fmt: skip
        counts[int(r["parent_seq"])] = counts.get(int(r["parent_seq"]), 0) + 1
    return [{**r, "creation": str(r["creation"]), "parent_seq": int(r.get("parent_seq") or 0),
             "task_ref": r.get("task_ref") or "", "replies": counts.get(int(r["seq"]), 0)} for r in rows]  # fmt: skip


def post_message(channel: str, body: str, parent_seq: int = 0) -> dict[str, Any]:
    check(MODULE, "write")
    doc = _channel_for_member(channel, lock=True)  # khóa kênh -> seq tuần tự
    text = ch.validate_post(_members(doc), frappe.session.user, body)
    parents = {int(r["seq"]): int(r.get("parent_seq") or 0)
               for r in frappe.get_all(MESSAGE, filters={"channel": channel, "seq": int(parent_seq)},
                                       fields=["seq", "parent_seq"])} if parent_seq else {}  # fmt: skip
    parent = ch.thread_parent(int(parent_seq), parents)
    seq = int(doc.last_seq or 0) + 1
    frappe.get_doc({"doctype": MESSAGE, "channel": channel, "seq": seq, "parent_seq": parent,
                    "sender": frappe.session.user, "body": text}).insert()  # fmt: skip
    doc.last_seq = seq
    doc.save()
    return {"channel": channel, "seq": seq, "parent_seq": parent}


def list_threads() -> list[dict[str, Any]]:
    """Các luồng trả lời trong mọi kênh tôi là thành viên (tab Threads), kèm số chưa đọc."""
    check(MODULE, "read")
    me = frappe.session.user
    out: list[dict[str, Any]] = []
    for c in frappe.get_all(CHANNEL, fields=["name", "title", "kind", "members_json", "read_state_json"],
                            limit_page_length=500):  # fmt: skip
        if me not in _members_of(c["members_json"]):
            continue
        msgs = [ch.ThreadMsg(int(m["seq"]), m["sender"], int(m.get("parent_seq") or 0), m["body"] or "")
                for m in frappe.get_all(MESSAGE, filters={"channel": c["name"]}, fields=["seq", "sender", "parent_seq", "body"],
                                        limit_page_length=5000)]  # fmt: skip
        last_read = int(_jload(c["read_state_json"], {}).get(me, 0))
        for t in ch.thread_summaries(msgs, me, last_read):
            out.append({"channel": c["name"], "channel_title": c["title"], "kind": c["kind"], "root_seq": t.root_seq,
                        "root_sender": t.root_sender, "root_body": t.root_body, "replies": t.replies,
                        "last_seq": t.last_seq, "unread": t.unread, "participants": list(t.participants)})  # fmt: skip
    out.sort(key=lambda x: -x["unread"])
    return out


def _members_of(raw: Any) -> frozenset[str]:
    return frozenset(str(m) for m in _jload(raw, []))


def create_task_from_message(
    channel: str, seq: int, assignee: str = "", due_date: str = ""
) -> dict[str, Any]:
    """Tạo việc từ một tin nhắn qua WorkItemPort. Idempotent theo (kênh, seq); module Dự án tắt thì báo rõ, không tạo."""
    check(MODULE, "write")
    doc = _channel_for_member(channel)
    rows = frappe.get_all(
        MESSAGE,
        filters={"channel": channel, "seq": int(seq)},
        fields=["name", "body", "sender", "task_ref"],
    )
    if not rows:
        raise NotFoundError("Tin nhắn không tồn tại.")
    row = rows[0]
    if row.get("task_ref"):
        return {"task": row["task_ref"], "created": False}
    members = _members(doc)
    who = assignee.strip() or row["sender"]
    if who not in members:
        raise InvalidArgumentError("Người thực hiện phải là thành viên kênh.")
    due = date.fromisoformat(due_date) if due_date else None
    ref = ports.work_item_port(requested_modules()).create_work_item(
        ch.task_key(channel, int(seq)),
        ch.task_title(row["body"] or ""),
        who,
        frappe.session.user,
        due,
        MESSAGE,
        row["name"],
    )
    if not ref:
        raise InvalidArgumentError("Module Dự án đang tắt, chưa tạo được việc.")
    frappe.db.set_value(MESSAGE, row["name"], "task_ref", ref)
    write_audit(MESSAGE, row["name"], "create_task", {"task": ref})
    return {"task": ref, "created": True}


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
    """Bản ghi họp theo CHỦ thật (người tổ chức/người tạo): người được mời KHÔNG được coi là chủ."""
    return rbac.Record(
        owner=doc.organizer or doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def _check_meeting_read(doc: Any) -> None:
    """Người tổ chức/người được mời đọc họp của mình (cần action `read` ở module, không xét phòng ban);
    người khác phải nằm trong Data Scope của bản ghi."""
    me = frappe.session.user
    if me == doc.organizer or me in _jload(doc.participants_json, {}):
        check(MODULE, "read")
    else:
        check(MODULE, "read", _meeting_record(doc))


def _check_meeting_write(doc: Any) -> None:
    """Chốt biên bản: người tổ chức theo scope bản ghi; chủ trì/thư ký (được mời) cần action `write` ở module,
    còn quyền chốt do `mt.require_finalize` quyết (vai trò trong cuộc họp). Người được mời khác: theo scope."""
    me = frappe.session.user
    role = _jload(doc.participants_json, {}).get(me)
    if me != doc.organizer and role in (mt.MeetingRole.CHAIR.value, mt.MeetingRole.SECRETARY.value):
        check(MODULE, "write")
    else:
        check(MODULE, "write", _meeting_record(doc))


def list_rooms() -> list[dict[str, Any]]:
    """Danh mục phòng họp + sức chứa (cấu hình `vita_meeting_rooms`)."""
    check(MODULE, "read")
    rooms = cal.parse_rooms(get_setting("vita_meeting_rooms"))
    return [{"name": n, "capacity": c} for n, c in sorted(rooms.items())]


def create_meeting(title: str, starts_at: str, ends_at: str, participants: dict[str, str] | None = None,
                   agenda: list[dict[str, Any]] | None = None, room: str = "", meeting_link: str = "",
                   remind_minutes: int = 15) -> dict[str, Any]:  # fmt: skip
    """Tạo họp + sự kiện lịch liên kết (hiện ở Lịch, chặn trùng phòng, dải bận, nhắc trước giờ).
    Trùng giờ phòng (khoảng nửa mở) -> không tạo, trả `created: False` + xung đột; quá sức chứa chỉ cảnh báo."""
    check(MODULE, "create")
    s, e = datetime.fromisoformat(starts_at), datetime.fromisoformat(ends_at)
    me = frappe.session.user
    cal.validate_event(cal.Event("new", title, me, s, e))
    link = cal.validate_meeting_link(meeting_link)
    remind = cal.validate_remind(remind_minutes)
    items = mt.validate_agenda([mt.AgendaItem(str(a.get("title", "")), str(a.get("presenter", "")),
                                              int(a.get("minutes", 0)), str(a.get("conclusion", "")))
                                for a in (agenda or [])])  # fmt: skip
    roles = {u: mt.MeetingRole(r).value for u, r in (participants or {}).items()}
    draft = cal.Event("new", title, me, s, e, cal.Visibility.PUBLIC, frozenset(roles), room)
    existing = _events_between(s, e)
    found = cal.find_conflicts(draft, existing)
    views = cal.conflict_views(found, existing, me)
    if any(c.kind == "room" for c in found):
        return {"created": False, "conflicts": views, "capacity_warning": None}
    capacity = cal.parse_rooms(get_setting("vita_meeting_rooms")).get(room, 0)
    headcount = len(draft.participants)
    over = cal.room_over_capacity(headcount, capacity)
    event = frappe.get_doc({
        "doctype": EVENT, "title": title.strip()[:140], "organizer": me, "starts_at": s, "ends_at": e,
        "kind": "MEETING", "visibility": "PUBLIC", "status": "CONFIRMED", "room": room,
        "attendees_json": json.dumps(sorted(roles)), "rsvp_json": "{}", "remind_minutes": remind,
        "recurrence": "NONE",
    })  # fmt: skip
    event.insert()
    doc = frappe.get_doc({
        "doctype": MEETING, "title": title.strip()[:140], "organizer": me,
        "starts_at": s, "ends_at": e, "room": room, "status": "DRAFT", "meeting_link": link,
        "remind_minutes": remind, "calendar_event": event.name,
        "participants_json": json.dumps(roles),
        "agenda_json": json.dumps([i.__dict__ for i in items]),
        "action_items_json": json.dumps({"items": [], "created": {}}),
    })  # fmt: skip
    doc.insert()
    write_audit(MEETING, doc.name, "create")
    return {
        "created": True, "name": doc.name, "event": event.name, "conflicts": views,
        "capacity_warning": {"room": room, "capacity": capacity, "count": headcount} if over else None,
    }  # fmt: skip


def _action_items(raw: dict[str, Any]) -> list[mt.ActionItem]:
    return [mt.ActionItem(str(i["id"]), str(i["text"]), str(i["assignee"]),
                          date.fromisoformat(i["due"]) if i.get("due") else None)
            for i in raw.get("items", [])]  # fmt: skip


def simulate_finalize(
    name: str, minutes: str, action_items: list[dict[str, Any]]
) -> dict[str, Any]:
    """Không ghi DB: cho biết việc nào sẽ được sinh."""
    doc = _get(MEETING, name)
    _check_meeting_read(doc)
    items = [mt.ActionItem(str(i["id"]), str(i["text"]), str(i["assignee"]),
                           date.fromisoformat(i["due"]) if i.get("due") else None) for i in action_items]  # fmt: skip
    state = _jload(doc.action_items_json, {"items": [], "created": {}})
    plan = mt.plan_work_items(name, items, state.get("created", {}))
    return {"would_create": [p.key for p in plan]}


def finalize_minutes(name: str, minutes: str, action_items: list[dict[str, Any]]) -> dict[str, Any]:
    """Chốt biên bản + sinh việc qua WorkItemPort. Idempotent: gọi lại không sinh trùng."""
    doc = _get(MEETING, name, lock=True)
    _check_meeting_write(doc)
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
    _check_meeting_read(doc)
    state = _jload(doc.action_items_json, {"items": [], "created": {}})
    created = state.get("created", {})
    # Đồng bộ ngược trạng thái việc đã sinh (hoàn thành ở module Dự án -> hiện ở tab Theo dõi kết luận).
    statuses = ports.work_item_port(requested_modules()).work_item_statuses(list(created.values()))
    task_status = {i: statuses[ref] for i, ref in created.items() if ref in statuses}
    done_items = {i for i, s in task_status.items() if s == "Completed"}
    return {
        "task_status": task_status, "done_items": sorted(done_items),
        "name": doc.name, "title": doc.title, "organizer": doc.organizer, "status": doc.status,
        "starts_at": str(doc.starts_at), "ends_at": str(doc.ends_at), "room": doc.room,
        "meeting_link": getattr(doc, "meeting_link", "") or "", "remind_minutes": int(getattr(doc, "remind_minutes", 0) or 0),
        "calendar_event": getattr(doc, "calendar_event", "") or "",
        "participants": _jload(doc.participants_json, {}), "agenda": _jload(doc.agenda_json, []),
        "minutes": doc.minutes or "", "action_items": state.get("items", []), "created": state.get("created", {}),
        "overdue": list(mt.overdue_conclusions(_action_items(state), frozenset(done_items), date.today())),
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
              "room", "status", "kind", "recurrence", "recur_until", "remind_minutes"]  # fmt: skip


def _as_date(v: Any) -> date | None:
    if not v:
        return None
    return (
        v
        if isinstance(v, date) and not isinstance(v, datetime)
        else date.fromisoformat(str(v)[:10])
    )


def _occurrences(
    rows: list[dict[str, Any]], lo: datetime, hi: datetime
) -> list[tuple[dict[str, Any], datetime, datetime]]:
    """Mở rộng sự kiện lặp thành từng lần trong [lo, hi); bỏ sự kiện đã hủy."""
    out: list[tuple[dict[str, Any], datetime, datetime]] = []
    for r in rows:
        if r.get("status") == "CANCELLED":
            continue
        for s, e in cal.expand_occurrences(
            r["starts_at"],
            r["ends_at"],
            r.get("recurrence") or "NONE",
            _as_date(r.get("recur_until")),
            lo,
            hi,
        ):
            out.append((r, s, e))
    return out


def _rows_in(lo: datetime, hi: datetime) -> list[dict[str, Any]]:
    """Sự kiện đơn giao [lo, hi) cộng sự kiện lặp bắt đầu trước hi (mở rộng ở bước sau)."""
    single = frappe.get_all(EVENT, filters={"starts_at": ["<", hi], "ends_at": [">", lo]},
                            fields=_EV_FIELDS, limit_page_length=1000)  # fmt: skip
    repeating = frappe.get_all(EVENT, filters={"starts_at": ["<", hi], "recurrence": ["in", ["DAILY", "WEEKLY", "MONTHLY"]]},
                               fields=_EV_FIELDS, limit_page_length=500)  # fmt: skip
    seen = {r["name"] for r in single}
    return [*single, *(r for r in repeating if r["name"] not in seen)]


def _events_between(start: datetime, end: datetime) -> list[cal.Event]:
    rows = frappe.get_all(EVENT, filters={"starts_at": ["<", end], "ends_at": [">", start]},
                          fields=_EV_FIELDS, limit_page_length=1000)  # fmt: skip
    return [_event_of(r) for r in rows]


def list_events(start: str, end: str) -> list[dict[str, Any]]:
    check(MODULE, "read")
    lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end)
    me = frappe.session.user
    out: list[dict[str, Any]] = []
    for r, s, e in _occurrences(_rows_in(lo, hi), lo, hi):
        ev = _event_of(r)
        busy = not cal.can_see_details(ev, me)
        mine = me == r["organizer"] or me in _jload(r.get("attendees_json"), [])
        rec = r.get("recurrence") or "NONE"
        out.append({
            "id": r["name"] if s == r["starts_at"] else f"{r['name']}#{s.date().isoformat()}",
            "title": "Bận" if busy else r["title"], "start": s.isoformat(), "end": e.isoformat(),
            "busy_only": busy, "mine": mine,
            # Người ngoài phạm vi chỉ thấy "Bận": ẩn loại, phòng, kiểu lặp.
            "kind": "BUSY" if busy else (r.get("kind") or "MEETING"),
            "room": "" if busy else (r.get("room") or ""),
            "recurrence": "NONE" if busy else rec,
        })  # fmt: skip
    out.sort(key=lambda x: (x["start"], x["id"]))
    return out


def free_busy(users: list[str], start: str, end: str) -> dict[str, list[dict[str, str]]]:
    """Dải bận theo từng người trong [start, end): chỉ giờ, không lộ tiêu đề; người tạo/được mời mới tính."""
    check(MODULE, "read")
    lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if hi <= lo:
        raise InvalidArgumentError("Khoảng thời gian không hợp lệ.")
    wanted = sorted({u for u in users if u})[:30]
    spans: dict[str, list[tuple[datetime, datetime]]] = {u: [] for u in wanted}
    for r, s, e in _occurrences(_rows_in(lo, hi), lo, hi):
        for u in _event_of(r).participants & set(wanted):
            spans[u].append((s, e))
    return {
        u: [{"start": a.isoformat(), "end": b.isoformat()} for a, b in cal.merge_busy(v)]
        for u, v in spans.items()
    }


def my_reminders(now: str | None = None) -> list[dict[str, Any]]:
    """Sự kiện của tôi sắp diễn ra trong thời gian nhắc (remind_minutes) tính tới `now`; FE gọi định kỳ."""
    check(MODULE, "read")
    at = datetime.fromisoformat(now) if now else datetime.now()
    me = frappe.session.user
    horizon = at + timedelta(days=1)
    items: list[tuple[str, datetime, int]] = []
    meta: dict[str, dict[str, Any]] = {}
    for r, s, _e in _occurrences(_rows_in(at, horizon), at, horizon):
        if me not in _event_of(r).participants:
            continue
        key = f"{r['name']}#{s.isoformat()}"
        items.append((key, s, int(r.get("remind_minutes") or 0)))
        meta[key] = {
            "id": r["name"],
            "title": r["title"],
            "start": s.isoformat(),
            "room": r.get("room") or "",
        }
    due = cal.due_reminders(items, at)
    return [
        {
            **meta[k],
            "minutes_left": int(
                (datetime.fromisoformat(meta[k]["start"]) - at).total_seconds() // 60
            ),
        }
        for k in due
    ]


def _draft(
    title: str, starts_at: str, ends_at: str, visibility: str, attendees: list[str], room: str
) -> cal.Event:
    return cal.validate_event(cal.Event(
        "new", title, frappe.session.user, datetime.fromisoformat(starts_at), datetime.fromisoformat(ends_at),
        cal.Visibility(visibility), frozenset(attendees), room,
    ))  # fmt: skip


def check_conflicts(
    starts_at: str, ends_at: str, attendees: list[str], room: str = ""
) -> list[dict[str, Any]]:
    check(MODULE, "read")
    ev = _draft("x", starts_at, ends_at, "PUBLIC", attendees, room)
    existing = _events_between(ev.start, ev.end)
    return cal.conflict_views(cal.find_conflicts(ev, existing), existing, frappe.session.user)


def create_event(title: str, starts_at: str, ends_at: str, visibility: str = "PUBLIC", attendees: list[str] | None = None,
                 room: str = "", kind: str = "MEETING", remind_minutes: int = 15, force: bool = False,
                 recurrence: str = "NONE", recur_until: str = "") -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    ev = _draft(title, starts_at, ends_at, visibility, attendees or [], room)
    until = _as_date(recur_until)
    cal.validate_recurrence(recurrence, ev.start, until)
    existing = _events_between(ev.start, ev.end)
    found = cal.find_conflicts(ev, existing)
    if found and not force:
        return {
            "created": False,
            "conflicts": cal.conflict_views(found, existing, frappe.session.user),
        }
    doc = frappe.get_doc({
        "doctype": EVENT, "title": title.strip()[:140], "organizer": frappe.session.user,
        "starts_at": ev.start, "ends_at": ev.end, "kind": kind, "visibility": visibility, "status": "CONFIRMED",
        "room": room, "attendees_json": json.dumps(sorted(ev.attendees)), "rsvp_json": "{}",
        "remind_minutes": int(remind_minutes), "recurrence": recurrence, "recur_until": until,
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
    notify(
        [ev.organizer],
        "calendar",
        f"{frappe.session.user} trả lời lời mời: {_RSVP_LABEL.get(ans, ans)}",
        ev.title,
        "/vita/calendar",
        dedupe_key=f"rsvp:{name}:{frappe.session.user}:{ans}",
    )
    return {"name": name, "answer": ans}
