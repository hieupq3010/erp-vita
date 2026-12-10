"""Gap M #15: bàn giao việc khi nghỉ phép (domain + port projects + kích hoạt khi duyệt)."""

from __future__ import annotations

import importlib
import json
from datetime import date
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.hrm.domain import handover as ho
from vita_erp.vita_core.contracts import NoWorkHandover
from vita_erp.vita_core.errors import InvalidArgumentError

ITEM = "Vita Work Item"


def test_clean_handover_rules() -> None:
    assert ho.clean_handover("", "", "me@x") == ("", "")
    assert ho.clean_handover(" b@x ", "  giao   việc ", "me@x") == ("b@x", "giao việc")
    for bad in (("", "ghi chú", "me@x"), ("me@x", "", "me@x"), ("b@x", "x" * 301, "me@x")):
        with pytest.raises(InvalidArgumentError):
            ho.clean_handover(*bad)


@given(
    st.sets(st.sampled_from(["Approved", "Pending Approval", "Rejected", "Draft"])),
    st.booleans(),
    st.booleans(),
)
def test_property_return_only_for_approved_unreturned_finished(
    statuses: set[str], returned: bool, has_items: bool
) -> None:
    today = date(2026, 12, 10)
    for st_ in statuses:
        for to in (date(2026, 12, 9), date(2026, 12, 10)):
            got = ho.due_for_return(st_, to, returned, ["W1"] if has_items else [], today)
            assert got == (st_ == "Approved" and not returned and has_items and to < today)


def test_parse_items_tolerates_garbage() -> None:
    assert (
        ho.parse_items('["A","B"]') == ["A", "B"]
        and ho.parse_items("{") == []
        and ho.parse_items(None) == []
    )
    assert ho.parse_items('{"a":1}') == []


def _port(fake: Any, mp: pytest.MonkeyPatch) -> Any:
    mod = importlib.import_module("vita_erp.modules.projects.services.handover_service")
    notes: list[tuple[list[str], str]] = []
    mp.setattr(mod, "write_audit", lambda *_a, **_k: None)
    mp.setattr(
        mod.notify, "notify", lambda users, kind, *a, **k: notes.append((list(users), kind)) or 1
    )
    mod.notes = notes
    return mod


def test_hand_over_moves_only_open_dated_items_in_range(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _port(fake_frappe, monkeypatch)
    put = fake_frappe.put
    put(ITEM, "W1", assignee="me@x", status="Open", due_date="2026-12-15")
    put(ITEM, "W2", assignee="me@x", status="Completed", due_date="2026-12-15")  # đã xong
    put(ITEM, "W3", assignee="me@x", status="Open", due_date="2027-02-01")  # ngoài kỳ nghỉ
    put(ITEM, "W4", assignee="me@x", status="Working", due_date=None)  # không hạn: không tự chuyển
    put(ITEM, "W5", assignee="other@x", status="Open", due_date="2026-12-15")  # của người khác
    moved = mod.work_handover_port().hand_over("me@x", "sub@x", "2026-12-14", "2026-12-18")
    assert moved == ["W1"]
    assert fake_frappe.row(ITEM, "W1")["assignee"] == "sub@x"
    assert [fake_frappe.row(ITEM, n)["assignee"] for n in ("W2", "W3", "W4", "W5")] == [
        "me@x",
        "me@x",
        "me@x",
        "other@x",
    ]
    assert (["sub@x"], "work.handover") in mod.notes
    assert (
        mod.work_handover_port().hand_over("me@x", "me@x", "2026-12-14", "2026-12-18") == []
    )  # tự chuyển cho mình: bỏ


def test_give_back_only_if_still_with_substitute_and_open(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _port(fake_frappe, monkeypatch)
    put = fake_frappe.put
    put(ITEM, "W1", assignee="sub@x", status="Open")
    put(ITEM, "W2", assignee="third@x", status="Open")  # đã giao tiếp cho người khác
    put(ITEM, "W3", assignee="sub@x", status="Completed")  # người nhận làm xong rồi
    assert mod.work_handover_port().give_back(["W1", "W2", "W3", "NOPE"], "me@x", "sub@x") == 1
    assert (
        fake_frappe.row(ITEM, "W1")["assignee"] == "me@x"
        and fake_frappe.row(ITEM, "W2")["assignee"] == "third@x"
    )


def test_null_port_does_nothing() -> None:
    p = NoWorkHandover()
    assert (
        p.hand_over("a", "b", "2026-01-01", "2026-01-02") == []
        and p.give_back(["x"], "a", "b") == 0
    )


def test_leave_approval_triggers_handover_and_records_items(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    leave = importlib.import_module("vita_erp.modules.hrm.services.leave_service")
    calls: list[tuple[Any, ...]] = []

    class _P:
        def hand_over(self, *a: str) -> list[str]:
            calls.append(a)
            return ["W1", "W2"]

    monkeypatch.setattr(leave, "get_ports", lambda: type("Ports", (), {"work_handover": _P()})())
    monkeypatch.setattr(leave, "write_audit", lambda *_a, **_k: None)
    fake_frappe.put(
        "Vita Leave Request",
        "LR1",
        owner="me@x",
        handover_to="sub@x",
        from_date="2026-12-14",
        to_date="2026-12-18",
        status="Pending Approval",
    )
    req = fake_frappe.get_doc("Vita Leave Request", "LR1")
    leave._run_handover(req)
    assert calls == [("me@x", "sub@x", "2026-12-14", "2026-12-18")]
    assert json.loads(fake_frappe.row("Vita Leave Request", "LR1")["handover_json"]) == ["W1", "W2"]
    fake_frappe.put(
        "Vita Leave Request",
        "LR2",
        owner="me@x",
        handover_to="",
        from_date="2026-12-14",
        to_date="2026-12-18",
    )
    leave._run_handover(fake_frappe.get_doc("Vita Leave Request", "LR2"))
    assert len(calls) == 1  # không có người nhận thì không gọi port
