"""Test serialization + logic thuần cho lớp services của mod_approvals."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.approvals.domain import serialization as ser
from vita_erp.modules.approvals.domain.delegation import (
    AuditEntry,
    Delegation,
    decide_with_delegation,
)
from vita_erp.modules.approvals.domain.engine import Flow, Level, Mode, Status
from vita_erp.vita_core.errors import ApprovalError

NOW = datetime(2026, 12, 9, 9, 0)


def _flow(**kw: object) -> Flow:
    base: dict[str, object] = {
        "requester": "req",
        "levels": (
            Level(frozenset({"a"})),
            Level(frozenset({"b", "c"}), 2),
            Level(frozenset({"ceo"})),
        ),
    }
    base.update(kw)
    return Flow(**base)  # type: ignore[arg-type]


def test_flow_json_round_trip_fresh_and_progressed() -> None:
    f = _flow()
    assert ser.flow_from_json(ser.flow_to_json(f)) == f
    nxt, _ = decide_with_delegation(f, "a", True, [], NOW)
    assert ser.flow_from_json(ser.flow_to_json(nxt)) == nxt
    rej, _ = decide_with_delegation(f, "a", False, [], NOW)
    assert ser.flow_from_json(ser.flow_to_json(rej)).status is Status.REJECTED


def test_flow_json_parallel_mode() -> None:
    f = _flow(mode=Mode.PARALLEL)
    assert ser.flow_from_json(ser.flow_to_json(f)).mode is Mode.PARALLEL


@given(
    st.lists(
        st.frozensets(st.sampled_from(["u1", "u2", "u3", "u4"]), min_size=1, max_size=4),
        min_size=1,
        max_size=4,
    )
)
def test_round_trip_property(groups: list[frozenset[str]]) -> None:
    f = Flow("nobody", tuple(Level(g) for g in groups))
    assert ser.flow_from_json(ser.flow_to_json(f)) == f


@pytest.mark.parametrize(
    "text",
    [
        "",
        "nope",
        "{}",
        '{"requester": "r"}',
        json.dumps(
            {
                "requester": "r",
                "mode": "X",
                "current": 0,
                "status": "PENDING",
                "levels": [],
                "approvals": [],
            }
        ),
    ],
)
def test_flow_from_json_invalid(text: str) -> None:
    with pytest.raises(ApprovalError):
        ser.flow_from_json(text)


def test_flow_from_json_propagates_engine_error() -> None:
    bad = json.dumps({"requester": "r", "mode": "SEQUENTIAL", "current": 0, "status": "PENDING",
                      "levels": [{"approvers": ["r"], "quorum": 1}], "approvals": [[]]})  # fmt: skip
    with pytest.raises(ApprovalError):
        ser.flow_from_json(bad)


def test_levels_from_spec() -> None:
    lv = ser.levels_from_spec([["a"], {"approvers": ["b", "c"], "quorum": 2}, {"approvers": ["d"]}])
    assert lv[0] == Level(frozenset({"a"}), 1)
    assert lv[1] == Level(frozenset({"b", "c"}), 2)
    assert lv[2].quorum == 1
    with pytest.raises(ApprovalError):
        ser.levels_from_spec([])


def test_sla_deadline() -> None:
    assert ser.sla_deadline(NOW, 24) == NOW + timedelta(hours=24)
    with pytest.raises(ApprovalError):
        ser.sla_deadline(NOW, 0)


def test_request_status_t5_and_final() -> None:
    dl = NOW + timedelta(hours=1)
    f = _flow()
    assert ser.request_status(f, NOW, dl) == ser.PENDING
    f2 = _flow(current=2, approvals=(frozenset({"a"}), frozenset({"b", "c"}), frozenset()))
    assert ser.request_status(f2, NOW, dl) == ser.PENDING_CEO_T5
    # quá SLA vẫn PENDING_CEO_T5, không tự duyệt
    assert ser.request_status(f2, NOW + timedelta(days=9), dl) == ser.PENDING_CEO_T5
    assert ser.request_status(_flow(status=Status.APPROVED), NOW, dl) == ser.APPROVED
    assert ser.request_status(_flow(status=Status.REJECTED), NOW, dl) == ser.REJECTED


def test_full_chain_never_skips_t5() -> None:
    f = _flow()
    dl = NOW + timedelta(hours=1)
    for actor in ["a", "b", "c"]:
        f, _ = decide_with_delegation(f, actor, True, [], NOW)
    assert f.status is Status.PENDING and f.current == 2
    assert ser.request_status(f, NOW + timedelta(days=30), dl) == ser.PENDING_CEO_T5
    f, _ = decide_with_delegation(f, "ceo", True, [], NOW)
    assert ser.request_status(f, NOW, dl) == ser.APPROVED


def test_audit_append_and_prior_actors() -> None:
    e1 = AuditEntry("x", "a", True, NOW, True)
    out = ser.audit_append(None, e1)
    rows = json.loads(out)
    assert rows == [{"actor": "x", "acted_for": "a", "approve": True,
                     "at": NOW.isoformat(), "via_delegation": True}]  # fmt: skip
    out2 = ser.audit_append(out, AuditEntry("y", "y", False, NOW, False))
    assert len(json.loads(out2)) == 2
    assert ser.prior_actors(out2) == frozenset({"x", "y"})
    assert ser.prior_actors(None) == frozenset()
    assert ser.prior_actors("") == frozenset()


def test_audit_invalid() -> None:
    e = AuditEntry("x", "a", True, NOW, False)
    with pytest.raises(ApprovalError):
        ser.audit_append("{bad", e)
    with pytest.raises(ApprovalError):
        ser.audit_append('{"a": 1}', e)
    with pytest.raises(ApprovalError):
        ser.prior_actors("{bad")


def test_in_queue_direct_and_delegated() -> None:
    f = _flow()
    deleg = Delegation("a", "dave", NOW - timedelta(hours=1), NOW + timedelta(hours=1))
    assert ser.in_queue(f, "a", [], NOW)
    assert not ser.in_queue(f, "b", [], NOW)  # chưa tới cấp 2
    assert ser.in_queue(f, "dave", [deleg], NOW)
    assert not ser.in_queue(f, "dave", [deleg], NOW + timedelta(hours=2))  # hết hạn
    assert not ser.in_queue(f, "req", [], NOW)  # người tạo
    done, _ = decide_with_delegation(f, "a", True, [], NOW)
    assert not ser.in_queue(done, "a", [], NOW)  # đã duyệt (four-eyes)
    assert not ser.in_queue(_flow(status=Status.REJECTED), "a", [], NOW)


def test_in_queue_excludes_already_approved_user_at_later_level() -> None:
    f = Flow("req", (Level(frozenset({"a"})), Level(frozenset({"a", "b"}))))
    f, _ = decide_with_delegation(f, "a", True, [], NOW)
    assert not ser.in_queue(f, "a", [], NOW)
    assert ser.in_queue(f, "b", [], NOW)


def test_reminder_recipients() -> None:
    f = _flow(current=1, approvals=(frozenset({"a"}), frozenset({"b"}), frozenset()))
    assert ser.reminder_recipients(f) == ["c"]
    assert ser.reminder_recipients(_flow(status=Status.APPROVED)) == []
    assert ser.reminder_recipients(_flow()) == ["a"]
