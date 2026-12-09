"""Test biên cho approvals/domain/serialization.py (tuần tự hoá Flow, resolve cấp duyệt, audit, hàng đợi)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from vita_erp.modules.approvals.domain import serialization as ser
from vita_erp.modules.approvals.domain.delegation import PENDING_CEO_T5, AuditEntry, Delegation
from vita_erp.modules.approvals.domain.engine import Flow, Level, Mode, Status
from vita_erp.vita_core.errors import ApprovalError, NoApproverError

NOW = datetime(2027, 1, 10, 9, 0, 0)


def fs(*xs: str) -> frozenset[str]:
    return frozenset(xs)


def two_level(requester: str = "req", **kw: object) -> Flow:
    return Flow(requester, (Level(fs("a", "b"), 1), Level(fs("ceo"), 1)), **kw)  # type: ignore[arg-type]


# ------------------------------------------------------------ flow json


def test_flow_to_json_exact_content_sorted() -> None:
    flow = Flow(
        "req",
        (Level(fs("z", "a"), 2), Level(fs("m"), 1)),
        Mode.PARALLEL,
        approvals=(fs("z", "a"), fs()),
        current=1,
    )
    text = ser.flow_to_json(flow)
    assert json.loads(text) == {
        "requester": "req",
        "mode": "PARALLEL",
        "current": 1,
        "status": "PENDING",
        "levels": [{"approvers": ["a", "z"], "quorum": 2}, {"approvers": ["m"], "quorum": 1}],
        "approvals": [["a", "z"], []],
    }
    assert text.index('"approvals"') < text.index('"current"') < text.index('"levels"')


def test_flow_json_round_trip() -> None:
    flow = two_level(approvals=(fs("a"), fs()), current=1, mode=Mode.PARALLEL)
    assert ser.flow_from_json(ser.flow_to_json(flow)) == flow
    done = Flow("r", (Level(fs("a")),), status=Status.APPROVED, approvals=(fs("a"),))
    assert ser.flow_from_json(ser.flow_to_json(done)).status is Status.APPROVED


def test_flow_from_json_coerces_types() -> None:
    text = json.dumps(
        {
            "requester": 5,
            "mode": "SEQUENTIAL",
            "current": "0",
            "status": "PENDING",
            "levels": [{"approvers": [1, 2], "quorum": "2"}],
            "approvals": [[]],
        }
    )
    flow = ser.flow_from_json(text)
    assert flow.requester == "5"
    assert flow.levels == (Level(fs("1", "2"), 2),)
    assert flow.current == 0


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "{}",
        '{"requester":"r","mode":"NOPE","current":0,"status":"PENDING","levels":[],"approvals":[]}',
        '{"requester":"r","mode":"SEQUENTIAL","current":"x","status":"PENDING","levels":[{"approvers":["a"],"quorum":1}],"approvals":[[]]}',
        '{"requester":"r","mode":"SEQUENTIAL","current":0,"status":"PENDING","levels":[{"approvers":["a"],"quorum":1}],"approvals":5}',
        '{"requester":"r","mode":"SEQUENTIAL","current":0,"status":"PENDING","levels":[{"approvers":["a"]}],"approvals":[[]]}',
    ],
)
def test_flow_from_json_wraps_errors(text: str) -> None:
    with pytest.raises(ApprovalError, match="invalid flow_json"):
        ser.flow_from_json(text)


def test_flow_from_json_domain_error_not_wrapped() -> None:
    text = '{"requester":"r","mode":"SEQUENTIAL","current":0,"status":"PENDING","levels":[{"approvers":["a"],"quorum":5}],"approvals":[[]]}'
    with pytest.raises(ApprovalError, match="quorum must be within") as ei:
        ser.flow_from_json(text)
    assert "invalid flow_json" not in str(ei.value)


# ------------------------------------------------------------ levels


def test_levels_from_spec_variants() -> None:
    out = ser.levels_from_spec(
        [["a", "b"], {"approvers": ["c", "d"], "quorum": 2}, {"approvers": ["e"]}]
    )
    assert out == (Level(fs("a", "b"), 1), Level(fs("c", "d"), 2), Level(fs("e"), 1))
    assert ser.levels_from_spec([[1, 2]])[0].approvers == fs("1", "2")
    assert ser.levels_from_spec([{"approvers": [7]}])[0].approvers == fs("7")


def test_levels_from_spec_empty_rejected() -> None:
    with pytest.raises(ApprovalError, match="at least one level"):
        ser.levels_from_spec([])


# ------------------------------------------------------------ resolve


def _resolver(table: dict[str, list[str]], calls: list[tuple[str, str]] | None = None):
    def resolve(name: str, requester: str) -> list[str]:
        if calls is not None:
            calls.append((name, requester))
        return table.get(name, [])

    return resolve


def test_resolve_level_specs_mixed_forms_and_sorting() -> None:
    calls: list[tuple[str, str]] = []
    res = ser.resolve_level_specs(
        ["Manager", ["Director", "u9"], {"approvers": ["Finance"], "quorum": 2}],
        "req",
        _resolver(
            {"Manager": ["m2", "m1"], "Director": ["d1"], "Finance": ["f1", "f2", "f3"]}, calls
        ),
        lambda n: n.startswith("u"),
    )
    assert res == [
        {"approvers": ["m1", "m2"], "quorum": 1},
        {"approvers": ["d1", "u9"], "quorum": 1},
        {"approvers": ["f1", "f2", "f3"], "quorum": 2},
    ]
    assert ("Manager", "req") in calls
    assert ("u9", "req") not in calls  # user id giữ nguyên, không gọi resolve


def test_resolve_level_specs_excludes_requester_and_clamps_quorum() -> None:
    res = ser.resolve_level_specs(
        [
            {"approvers": ["Role"], "quorum": 5},
            {"approvers": ["Role"], "quorum": 0},
            {"approvers": ["Role"], "quorum": -3},
        ],
        "req",
        _resolver({"Role": ["req", "x", "y"]}),
        lambda n: False,
    )
    assert [r["approvers"] for r in res] == [["x", "y"]] * 3
    assert [r["quorum"] for r in res] == [2, 1, 1]


def test_resolve_level_specs_requester_as_plain_user_name_removed() -> None:
    with pytest.raises(NoApproverError, match=r"no approver for level 1 \(req\)"):
        ser.resolve_level_specs(["req"], "req", _resolver({}), lambda n: True)


def test_resolve_level_specs_empty_level_message_uses_one_based_index() -> None:
    with pytest.raises(NoApproverError, match=r"no approver for level 2 \(Ghost, Nobody\)"):
        ser.resolve_level_specs(
            ["Role", ["Ghost", "Nobody"]], "req", _resolver({"Role": ["x"]}), lambda n: False
        )


def test_resolve_level_specs_empty_spec_returns_empty() -> None:
    assert ser.resolve_level_specs([], "req", _resolver({}), lambda n: False) == []


def test_resolve_level_specs_stringifies_resolved_users() -> None:
    res = ser.resolve_level_specs(["R"], "req", lambda n, r: [1, 2], lambda n: False)  # type: ignore[arg-type,return-value]
    assert res == [{"approvers": ["1", "2"], "quorum": 1}]


# ------------------------------------------------------------ sla / status


def test_sla_deadline() -> None:
    assert ser.sla_deadline(NOW, 1) == NOW + timedelta(hours=1)
    assert ser.sla_deadline(NOW, 48) == NOW + timedelta(hours=48)
    for bad in (0, -1):
        with pytest.raises(ApprovalError, match="sla_hours must be positive"):
            ser.sla_deadline(NOW, bad)


def test_request_status_all_branches() -> None:
    deadline = NOW + timedelta(hours=1)
    first = two_level()
    assert ser.request_status(first, NOW, deadline) == ser.PENDING
    last = two_level(current=1, approvals=(fs("a"), fs()))
    assert ser.request_status(last, NOW, deadline) == PENDING_CEO_T5
    assert ser.request_status(last, NOW + timedelta(days=9), deadline) == PENDING_CEO_T5
    three = Flow(
        "req",
        (Level(fs("a")), Level(fs("b")), Level(fs("ceo"))),
        current=1,
        approvals=(fs("a"), fs(), fs()),
    )
    assert ser.request_status(three, NOW, deadline) == ser.PENDING
    done = Flow("req", (Level(fs("a")),), status=Status.APPROVED, approvals=(fs("a"),))
    assert ser.request_status(done, NOW, deadline) == ser.APPROVED
    rej = Flow("req", (Level(fs("a")),), status=Status.REJECTED)
    assert ser.request_status(rej, NOW, deadline, allow_post_approval=True) == ser.REJECTED
    single = Flow("req", (Level(fs("a")),))
    assert ser.request_status(single, NOW, deadline) == PENDING_CEO_T5


def test_status_constants() -> None:
    assert (ser.PENDING, ser.APPROVED, ser.REJECTED) == ("PENDING", "APPROVED", "REJECTED")
    assert ser.OPEN_STATUSES == ("PENDING", PENDING_CEO_T5)


# ------------------------------------------------------------ audit


ENTRY = AuditEntry("bob", "alice", True, NOW, True)
ROW = {
    "actor": "bob",
    "acted_for": "alice",
    "approve": True,
    "at": NOW.isoformat(),
    "via_delegation": True,
}


def test_audit_append_none_empty_and_existing() -> None:
    assert json.loads(ser.audit_append(None, ENTRY)) == [ROW]
    assert json.loads(ser.audit_append("", ENTRY)) == [ROW]
    prior = json.dumps([{"actor": "x"}])
    assert json.loads(ser.audit_append(prior, ENTRY)) == [{"actor": "x"}, ROW]
    assert ser.audit_append(None, ENTRY) == json.dumps([ROW])


@pytest.mark.parametrize("bad", ["{", '{"a": 1}', "5", '"s"'])
def test_audit_append_invalid(bad: str) -> None:
    with pytest.raises(ApprovalError, match="invalid audit_json"):
        ser.audit_append(bad, ENTRY)


def test_cancel_open_request_closes_open_flows() -> None:
    for status in (ser.PENDING, PENDING_CEO_T5):
        res = ser.cancel_open_request(status, None, "boss", "why", NOW)
        assert res is not None
        new_status, text = res
        assert new_status == ser.REJECTED
        assert json.loads(text) == [
            {
                "actor": "boss",
                "acted_for": "boss",
                "approve": False,
                "at": NOW.isoformat(),
                "via_delegation": False,
                "cancelled": True,
                "reason": "why",
            }
        ]


def test_cancel_open_request_appends_and_is_idempotent_for_closed() -> None:
    res = ser.cancel_open_request(ser.PENDING, json.dumps([{"actor": "x"}]), "boss", "r", NOW)
    assert res is not None
    assert len(json.loads(res[1])) == 2
    assert json.loads(res[1])[0] == {"actor": "x"}
    for status in (ser.APPROVED, ser.REJECTED, "WHATEVER"):
        assert ser.cancel_open_request(status, "garbage{", "boss", "r", NOW) is None


@pytest.mark.parametrize("bad", ["{", '{"a": 1}', "5"])
def test_cancel_open_request_invalid_audit(bad: str) -> None:
    with pytest.raises(ApprovalError, match="invalid audit_json"):
        ser.cancel_open_request(ser.PENDING, bad, "boss", "r", NOW)


def test_prior_actors() -> None:
    assert ser.prior_actors(None) == frozenset()
    assert ser.prior_actors("") == frozenset()
    assert ser.prior_actors("[]") == frozenset()
    assert ser.prior_actors(json.dumps([{"actor": "a"}, {"actor": "b"}, {"actor": "a"}])) == fs(
        "a", "b"
    )
    assert ser.prior_actors(json.dumps([{"actor": 7}])) == fs("7")
    with pytest.raises(ApprovalError, match="invalid audit_json"):
        ser.prior_actors("{")


# ------------------------------------------------------------ queue / reminder


def _deleg(delegator: str, delegate: str) -> Delegation:
    return Delegation(delegator, delegate, NOW - timedelta(days=1), NOW + timedelta(days=1))


def test_in_queue_direct_delegated_and_excluded() -> None:
    flow = two_level()
    assert ser.in_queue(flow, "a", [], NOW) is True
    assert ser.in_queue(flow, "ceo", [], NOW) is False  # chưa tới cấp CEO
    assert ser.in_queue(flow, "stranger", [], NOW) is False
    assert ser.in_queue(flow, "stranger", [_deleg("a", "stranger")], NOW) is True
    assert ser.in_queue(flow, "req", [], NOW) is False
    done = two_level(approvals=(fs("a"), fs()))
    assert ser.in_queue(done, "a", [], NOW) is False  # đã duyệt (four-eyes)
    assert ser.in_queue(two_level(status=Status.APPROVED), "a", [], NOW) is False
    assert ser.in_queue(two_level(status=Status.REJECTED), "a", [], NOW) is False


def test_reminder_recipients() -> None:
    flow = Flow("req", (Level(fs("b", "a", "req", "c"), 2),), approvals=(fs("c"),))
    assert ser.reminder_recipients(flow) == ["a", "b"]
    assert ser.reminder_recipients(two_level(current=1, approvals=(fs("a"), fs()))) == ["ceo"]
    assert ser.reminder_recipients(two_level(status=Status.APPROVED)) == []
    assert ser.reminder_recipients(two_level(status=Status.REJECTED)) == []


def test_resolve_level_specs_mapping_without_quorum_defaults_to_one() -> None:
    res = ser.resolve_level_specs(
        [{"approvers": ["Role"]}], "req", _resolver({"Role": ["x", "y", "z"]}), lambda n: False
    )
    assert res == [{"approvers": ["x", "y", "z"], "quorum": 1}]
