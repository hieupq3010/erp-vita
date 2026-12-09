from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.collab import ports
from vita_erp.modules.collab.domain import calendar as cal
from vita_erp.modules.collab.domain import chat as ch
from vita_erp.modules.collab.domain import meeting as mt
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

users = st.sampled_from(["a", "b", "c", "d", "e"])


# ---- chat
@given(users, users)
def test_dm_key_symmetric(a: str, b: str) -> None:
    if a == b:
        with pytest.raises(InvalidArgumentError):
            ch.dm_key(a, b)
        return
    assert ch.dm_key(a, b) == ch.dm_key(b, a)
    assert ch.dm_channel_name(a, b) == ch.dm_channel_name(b, a)


def test_dm_unique_per_pair() -> None:
    names = {ch.dm_channel_name(a, b) for a in "abcd" for b in "abcd" if a != b}
    assert len(names) == 6


def test_dm_members_exact_two() -> None:
    assert ch.normalize_members(ch.Kind.DM, "a", ["b"]) == frozenset({"a", "b"})
    with pytest.raises(InvalidArgumentError):
        ch.normalize_members(ch.Kind.DM, "a", ["b", "c"])
    with pytest.raises(InvalidArgumentError):
        ch.add_member(ch.Kind.DM, frozenset({"a", "b"}), "a", "c")


@given(
    st.frozensets(users, max_size=4),
    users,
    st.lists(st.tuples(st.integers(1, 100), users, st.text(min_size=1, max_size=10)), max_size=10),
)
def test_non_member_sees_nothing(
    members: frozenset[str], viewer: str, raw: list[tuple[int, str, str]]
) -> None:
    msgs = [ch.Message(*m) for m in raw]
    vis = ch.visible_messages(members, viewer, msgs)
    if viewer in members:
        assert vis == tuple(msgs)
    else:
        assert vis == ()


def test_post_validation() -> None:
    mem = frozenset({"a", "b"})
    assert ch.validate_post(mem, "a", "  hi ") == "hi"
    with pytest.raises(PermissionDeniedError):
        ch.validate_post(mem, "z", "hi")
    with pytest.raises(InvalidArgumentError):
        ch.validate_post(mem, "a", "   ")
    with pytest.raises(InvalidArgumentError):
        ch.validate_post(mem, "a", "x" * 4001)


def test_unread_and_read_pointer() -> None:
    msgs = [ch.Message(1, "a", "x"), ch.Message(2, "b", "y"), ch.Message(3, "b", "z")]
    assert ch.unread_count(msgs, "a", 0) == 2
    assert ch.unread_count(msgs, "a", 2) == 1
    assert ch.unread_count(msgs, "b", 0) == 1
    assert ch.advance_read(5, 3) == 5


@given(st.integers(0, 100), st.integers(0, 100))
def test_read_pointer_never_decreases(cur: int, seq: int) -> None:
    assert ch.advance_read(cur, seq) >= cur


# ---- meeting
def _items(n: int) -> list[mt.ActionItem]:
    return [mt.ActionItem(f"i{k}", f"việc {k}", "b") for k in range(n)]


def test_plan_skips_created() -> None:
    plan = mt.plan_work_items("M1", _items(3), {"i1": "WI-1"})
    assert [p.item.id for p in plan] == ["i0", "i2"]
    assert plan[0].key == "meeting:M1:i0"


@given(st.integers(0, 8), st.integers(1, 4))
def test_action_items_not_duplicated_on_repeat(n: int, repeats: int) -> None:
    """Gọi finalize nhiều lần: mỗi action item sinh đúng một việc."""
    items = _items(n)
    created: dict[str, str] = {}
    store: dict[str, str] = {}  # port idempotent theo key
    total_calls = 0
    for _ in range(repeats):
        plan = mt.plan_work_items("M1", items, created)
        results: dict[str, str] = {}
        for p in plan:
            total_calls += 1
            results[p.item.id] = store.setdefault(p.key, f"WI-{len(store)}")
        created = mt.merge_created(created, results)
    assert total_calls == n
    assert len(store) == n and set(created) == {i.id for i in items}


def test_null_port_results_do_not_mark_created() -> None:
    port = ports.NullWorkItems()
    plan = mt.plan_work_items("M1", _items(2), {})
    results = {
        p.item.id: port.create_work_item(p.key, "t", "b", "o", None, "Vita Meeting", "M1")
        for p in plan
    }
    created = mt.merge_created({}, results)
    assert created == {}
    assert len(mt.plan_work_items("M1", _items(2), created)) == 2  # bật module sau sẽ sinh


def test_port_off_returns_null_object() -> None:
    ports.reset_registry()
    assert isinstance(ports.work_item_port({"mod_projects": False}), ports.NullWorkItems)
    ports.register_work_items(lambda: ports.NullWorkItems())
    assert isinstance(ports.work_item_port({"mod_projects": False}), ports.NullWorkItems)
    ports.reset_registry()


def test_merge_keeps_old_ref() -> None:
    assert mt.merge_created({"i0": "WI-1"}, {"i0": "WI-9", "i1": "WI-2"}) == {
        "i0": "WI-1",
        "i1": "WI-2",
    }


def test_action_validation() -> None:
    with pytest.raises(InvalidArgumentError):
        mt.validate_action_items([mt.ActionItem("x", "a", "b"), mt.ActionItem("x", "c", "d")])
    with pytest.raises(InvalidArgumentError):
        mt.validate_action_items([mt.ActionItem("x", "a", "")])


def test_finalize_permission_and_agenda() -> None:
    roles = {"s": mt.MeetingRole.SECRETARY, "p": mt.MeetingRole.PRESENTER}
    assert mt.can_finalize_minutes("o", "o", roles)
    assert mt.can_finalize_minutes("s", "o", roles)
    assert not mt.can_finalize_minutes("p", "o", roles)
    with pytest.raises(PermissionDeniedError):
        mt.require_finalize("p", "o", roles)
    ag = mt.validate_agenda([mt.AgendaItem("A", "x", 10), mt.AgendaItem("B", "y", 20)])
    assert mt.total_minutes(ag) == 30
    with pytest.raises(InvalidArgumentError):
        mt.validate_agenda([mt.AgendaItem(" ", "x", 1)])


def test_overdue_conclusions() -> None:
    items = [
        mt.ActionItem("a", "t", "b", date(2026, 12, 1)),
        mt.ActionItem("b", "t", "b", date(2026, 12, 1)),
        mt.ActionItem("c", "t", "b", None),
    ]
    assert mt.overdue_conclusions(items, frozenset({"b"}), date(2026, 12, 9)) == ("a",)


# ---- calendar
T0 = datetime(2026, 12, 9, 8, 0)


def _ev(
    i: str,
    start_h: int,
    dur_h: int,
    org: str = "a",
    att: frozenset[str] = frozenset(),
    room: str = "",
    vis: cal.Visibility = cal.Visibility.PUBLIC,
    cancelled: bool = False,
) -> cal.Event:
    s = T0 + timedelta(hours=start_h)
    return cal.Event(i, f"ev {i}", org, s, s + timedelta(hours=dur_h), vis, att, room, cancelled)


def test_adjacent_events_do_not_overlap() -> None:
    assert not cal.overlaps(_ev("x", 0, 1), _ev("y", 1, 1))
    assert cal.overlaps(_ev("x", 0, 2), _ev("y", 1, 1))


def test_room_and_person_conflicts() -> None:
    a = _ev("a", 0, 2, "o1", frozenset({"p"}), "R1")
    b = _ev("b", 1, 2, "o2", frozenset({"p"}), "R1")
    c = cal.find_conflicts(a, [b])
    assert {(x.kind, x.resource) for x in c} == {("room", "R1"), ("person", "p")}
    assert cal.find_conflicts(a, [_ev("c", 1, 1, "o1", room="R1", cancelled=True)]) == ()
    assert cal.find_conflicts(a, [_ev("d", 5, 1, "o1", room="R1")]) == ()


events = st.builds(
    lambda i, s, d, o, att, room, canc: _ev(i, s, d, o, frozenset(att), room, cancelled=canc),
    st.sampled_from(["x", "y"]),
    st.integers(0, 6),
    st.integers(1, 4),
    users,
    st.lists(users, max_size=3),
    st.sampled_from(["", "R1", "R2"]),
    st.booleans(),
)


@given(events, events)
def test_conflict_symmetry(a: cal.Event, b: cal.Event) -> None:
    assert cal.conflicts_between(a, b) == cal.conflicts_between(b, a)
    assert cal.overlaps(a, b) == cal.overlaps(b, a)


def test_privacy_view() -> None:
    e = _ev("p", 0, 1, "o", frozenset({"g"}), vis=cal.Visibility.PRIVATE)
    assert not cal.view_for(e, "o").busy_only and not cal.view_for(e, "g").busy_only
    v = cal.view_for(e, "zzz")
    assert v.busy_only and v.title == "Bận" and v.start == e.start
    assert not cal.view_for(_ev("q", 0, 1), "zzz").busy_only
    assert cal.visible_events([_ev("c", 0, 1, cancelled=True)], "a") == ()


@given(events, users)
def test_private_title_never_leaks(e: cal.Event, viewer: str) -> None:
    priv = cal.Event(
        e.id, "BÍ MẬT", e.organizer, e.start, e.end, cal.Visibility.PRIVATE, e.attendees, e.room
    )
    v = cal.view_for(priv, viewer)
    assert (v.title == "BÍ MẬT") == (viewer in priv.participants)


def test_validate_and_rsvp_and_capacity() -> None:
    with pytest.raises(InvalidArgumentError):
        cal.validate_event(cal.Event("x", "t", "o", T0, T0))
    e = _ev("a", 0, 1, "o", frozenset({"g"}))
    assert cal.validate_rsvp(e, "g", "YES") == "YES"
    with pytest.raises(InvalidArgumentError):
        cal.validate_rsvp(e, "z", "YES")
    with pytest.raises(InvalidArgumentError):
        cal.validate_rsvp(e, "g", "??")
    assert cal.room_over_capacity(11, 10) and not cal.room_over_capacity(11, 0)
