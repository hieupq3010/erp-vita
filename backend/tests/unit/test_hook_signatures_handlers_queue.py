"""Chữ ký hook Frappe, phạm vi APPROVER_QUEUE, handler kết quả duyệt, chế độ song song/quorum."""

from __future__ import annotations

import inspect
import json
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
from vita_erp import hooks
from vita_erp.modules.approvals.domain import serialization as ser
from vita_erp.modules.approvals.domain.delegation import Delegation, decide_with_delegation
from vita_erp.modules.approvals.domain.engine import Flow, Level, Mode, Status
from vita_erp.modules.approvals.domain.pending import pending_approvers
from vita_erp.vita_core import approver_queue, rbac, registry
from vita_erp.vita_core.errors import ApprovalError, InvalidArgumentError

NOW = datetime(2026, 12, 9, 9, 0)
ALL_ON = dict.fromkeys(registry.ALL_MODULES, True)


# ---------------- approver_queue + pending (thuần) ----------------


def test_format_and_parse_pending_round_trip() -> None:
    assert approver_queue.format_pending(["b@x", "a@x", "a@x", "", "bad,user"]) == ",a@x,b@x,"
    assert approver_queue.format_pending([]) == ""
    assert approver_queue.parse_pending(",a@x,b@x,") == frozenset({"a@x", "b@x"})
    assert approver_queue.parse_pending(None) == approver_queue.parse_pending("") == frozenset()


def test_like_pattern_escapes_wildcards_and_keeps_boundaries() -> None:
    assert approver_queue.like_pattern("a@x") == "%,a@x,%"
    assert approver_queue.like_pattern("a_b%c\\d") == "%,a\\_b\\%c\\\\d,%"


def test_pending_approvers_sequential_and_parallel() -> None:
    seq = Flow("req", (Level(frozenset({"a", "req"})), Level(frozenset({"b"}))))
    assert pending_approvers(seq) == {"a"}  # loại người tạo
    par = Flow(
        "req",
        (Level(frozenset({"a", "b"}), 2), Level(frozenset({"c"}))),
        Mode.PARALLEL,
    )
    assert pending_approvers(par) == {"a", "b", "c"}
    nxt, _ = decide_with_delegation(par, "a", True, [], NOW)
    assert pending_approvers(nxt) == {"b", "c"}  # a đã duyệt: không còn chờ
    done, _ = decide_with_delegation(nxt, "b", True, [], NOW)
    assert pending_approvers(done) == {"c"}  # cấp 0 đủ quorum
    rej, _ = decide_with_delegation(par, "c", False, [], NOW)
    assert rej.status is Status.REJECTED and pending_approvers(rej) == frozenset()


# ---------------- decide_with_delegation song song ----------------


def test_parallel_levels_any_order_and_all_must_finish() -> None:
    f = Flow("req", (Level(frozenset({"a"})), Level(frozenset({"ceo"}))), Mode.PARALLEL)
    f1, audit = decide_with_delegation(f, "ceo", True, [], NOW)  # CEO duyệt trước vẫn hợp lệ
    assert f1.status is Status.PENDING and audit.acted_for == "ceo"
    f2, _ = decide_with_delegation(f1, "a", True, [], NOW)
    assert f2.status is Status.APPROVED
    with pytest.raises(ApprovalError):
        decide_with_delegation(f2, "a", True, [], NOW)  # đã kết thúc


def test_parallel_delegate_can_act_for_any_open_level() -> None:
    f = Flow("req", (Level(frozenset({"a"})), Level(frozenset({"b"}))), Mode.PARALLEL)
    deleg = [Delegation("b", "d", datetime(2026, 1, 1), datetime(2027, 1, 1))]
    f1, audit = decide_with_delegation(f, "d", True, deleg, NOW)
    assert audit.acted_for == "b" and audit.via_delegation and f1.approvals[1] == {"b"}
    assert ser.in_queue(f, "d", deleg, NOW) and not ser.in_queue(f1, "d", deleg, NOW)


def test_sequential_behaviour_is_unchanged() -> None:
    f = Flow("req", (Level(frozenset({"a"})), Level(frozenset({"b"}))))
    with pytest.raises(ApprovalError):  # b chưa tới lượt
        decide_with_delegation(f, "b", True, [], NOW)
    f1, _ = decide_with_delegation(f, "a", True, [], NOW)
    assert f1.current == 1


def test_parallel_t5_state_waits_for_ceo_only_when_others_done() -> None:
    f = Flow("req", (Level(frozenset({"a"})), Level(frozenset({"ceo"}))), Mode.PARALLEL)
    late = datetime(2027, 1, 1)
    assert ser.request_status(f, late, NOW) == ser.PENDING  # còn cấp khác chưa duyệt
    f1, _ = decide_with_delegation(f, "a", True, [], NOW)
    assert ser.request_status(f1, late, NOW) == ser.PENDING_CEO_T5
    assert ser.reminder_recipients(f1) == ["ceo"]


# ---------------- hooks.py + doctype JSON ----------------


def test_hooks_register_approval_handlers_and_trash_hook() -> None:
    assert hooks.vita_approval_handlers
    assert all(
        h.endswith(".approval_handler.on_approval_result") for h in hooks.vita_approval_handlers
    )
    assert hooks.doc_events["Vita Module Config"]["on_trash"].endswith("on_module_config_trash")


# ---------------- frappe_api: chữ ký hook + phạm vi ----------------


@pytest.fixture
def api(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {"matrix": {}, "user": rbac.User("me@x", frozenset({"P"}))}
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(ALL_ON))
    monkeypatch.setattr(frappe_api, "_load_matrix", lambda: state["matrix"])
    monkeypatch.setattr(
        frappe_api,
        "_current_user",
        lambda user_id=None: (
            state["user"]
            if user_id in (None, state["user"].id)
            else rbac.User(user_id, frozenset())
        ),
    )
    frappe_api.state = state  # type: ignore[attr-defined]
    return frappe_api


def _grant(api: Any, module: str, action: str, *scopes: rbac.Scope) -> None:
    grants = api.state["matrix"].setdefault("P", ())
    api.state["matrix"]["P"] = (*grants, rbac.Grant(module, action, frozenset(scopes)))


def _doc(doctype: str = "Vita Contract", **kw: Any) -> Any:
    return SimpleNamespace(doctype=doctype, **kw)


def test_hooks_take_ptype_and_user_names_frappe_passes(api: Any) -> None:
    assert list(inspect.signature(api.has_permission).parameters)[:3] == ["doc", "user", "ptype"]
    assert list(inspect.signature(api.permission_query_conditions).parameters) == [
        "user",
        "doctype",
    ]
    _grant(api, "mod_contracts", "read", rbac.Scope.COMPANY_ALL)
    # Frappe: frappe.call(hook, doc=doc, ptype=ptype, user=user)
    assert api.has_permission(doc=_doc(owner="o"), ptype="read", user="me@x") is True
    assert api.has_permission(doc=_doc(owner="o"), ptype="write", user="me@x") is False


def test_has_permission_keeps_permission_type_alias(api: Any) -> None:
    _grant(api, "mod_contracts", "read", rbac.Scope.COMPANY_ALL)
    assert api.has_permission(_doc(owner="o"), "me@x", permission_type="write") is False
    assert api.has_permission(_doc(owner="o"), "me@x", permission_type="read") is True
    assert (
        api.has_permission(_doc(owner="o"), "me@x", ptype="read", permission_type="write") is True
    )


def test_create_with_empty_owner_counts_as_current_user(api: Any) -> None:
    _grant(api, "mod_contracts", "create", rbac.Scope.OWN_ONLY)
    assert api.has_permission(_doc(owner=None), "me@x", "create") is True  # đang insert
    assert api.has_permission(_doc(owner=""), "me@x", "create") is True
    assert api.has_permission(_doc(owner="someone@x"), "me@x", "create") is False


def test_has_permission_decides_for_the_user_argument_not_session(api: Any) -> None:
    _grant(api, "mod_contracts", "read", rbac.Scope.COMPANY_ALL)
    assert (
        api.has_permission(_doc(owner="o"), "other@x", "read") is False
    )  # user khác: không vị trí


def test_query_condition_approver_queue_for_approval_request(api: Any, fake_frappe: Any) -> None:
    _grant(api, "mod_approvals", "read", rbac.Scope.APPROVER_QUEUE)
    cond = api.permission_query_conditions("me@x", "Vita Approval Request")
    assert cond == "(`tabVita Approval Request`.pending_approvers like '%,me@x,%')"


def test_query_condition_escapes_like_wildcards_in_user(api: Any) -> None:
    api.state["user"] = rbac.User("a_b@x", frozenset({"P"}))
    _grant(api, "mod_approvals", "read", rbac.Scope.APPROVER_QUEUE)
    cond = api.permission_query_conditions("a_b@x", "Vita Approval Request")
    assert "like '%,a\\\\_b@x,%'" in cond  # `_` thoát bằng \, rồi pymysql nhân đôi `\`


def test_query_condition_approver_queue_for_linked_document(api: Any) -> None:
    _grant(api, "mod_purchase", "read", rbac.Scope.APPROVER_QUEUE, rbac.Scope.OWN_ONLY)
    cond = api.permission_query_conditions("me@x", "Vita Purchase Request")
    assert "`tabVita Purchase Request`.owner = 'me@x'" in cond
    assert (
        "`tabVita Purchase Request`.name in (select ar.ref_name from `tabVita Approval Request` ar "
        "where ar.ref_doctype = 'Vita Purchase Request' and ar.pending_approvers like '%,me@x,%')"
    ) in cond


def test_query_condition_without_scopes_is_deny(api: Any) -> None:
    assert api.permission_query_conditions("me@x", "Vita Contract") == "1=0"
    _grant(api, "mod_contracts", "read", rbac.Scope.COMPANY_ALL)
    assert api.permission_query_conditions("me@x", "Vita Contract") == ""
    assert api.permission_query_conditions("me@x", "ToDo") == ""


def test_has_permission_approver_queue_single_documents(api: Any, fake_frappe: Any) -> None:
    _grant(api, "mod_approvals", "read", rbac.Scope.APPROVER_QUEUE)
    _grant(api, "mod_purchase", "read", rbac.Scope.APPROVER_QUEUE)
    mine = _doc("Vita Approval Request", name="R1", owner="x", pending_approvers=",me@x,z@x,")
    other = _doc("Vita Approval Request", name="R2", owner="x", pending_approvers=",z@x,")
    closed = _doc("Vita Approval Request", name="R3", owner="x", pending_approvers="")
    assert [api.has_permission(d, "me@x", "read") for d in (mine, other, closed)] == [
        True,
        False,
        False,
    ]
    fake_frappe.put(
        "Vita Approval Request", "R1", ref_doctype="Vita Purchase Request", ref_name="PR-1",
        pending_approvers=",me@x,",
    )  # fmt: skip
    fake_frappe.put(
        "Vita Approval Request", "R9", ref_doctype="Vita Purchase Request", ref_name="PR-2",
        pending_approvers="",
    )  # fmt: skip
    pr1 = _doc("Vita Purchase Request", name="PR-1", owner="x")
    pr2 = _doc("Vita Purchase Request", name="PR-2", owner="x")
    assert api.has_permission(pr1, "me@x", "read") is True
    assert api.has_permission(pr2, "me@x", "read") is False
    assert api.has_permission(_doc("Vita Purchase Request", owner="x"), "me@x", "read") is False


def test_module_config_trash_hook_drops_cache(api: Any, fake_frappe: Any) -> None:
    fake_frappe.cache().set_value("vita_module_flags", {"mod_hrm": True})
    api.on_module_config_trash(SimpleNamespace(), "on_trash")  # Frappe gọi (doc, method)
    assert fake_frappe.cache().get_value("vita_module_flags") is None
    assert fake_frappe.db.after_commit.callbacks  # xoá lại sau commit


# ---------------- approval_service: handler kết quả, chế độ, pending_approvers ----------------


@pytest.fixture
def svc(fake_frappe: Any) -> Any:
    from vita_erp.modules.approvals.services import approval_service

    for u in ("req@x", "a@x", "b@x", "c@x", "ceo@x"):
        fake_frappe.put("User", u, enabled=1)
    return approval_service


def _submit(svc: Any, levels: list[Any], mode: str | None = None) -> str:
    from decimal import Decimal

    return str(svc.submit("Vita Purchase Request", "PR-1", Decimal(1), "req@x", levels, 48, mode))


def test_submit_stores_pending_approvers_and_default_mode(svc: Any, fake_frappe: Any) -> None:
    name = _submit(svc, [["a@x"], ["ceo@x"]])
    row = fake_frappe.row("Vita Approval Request", name)
    assert row["pending_approvers"] == ",a@x,"
    assert json.loads(row["flow_json"])["mode"] == "SEQUENTIAL"
    svc.act(name, "a@x", True)
    assert fake_frappe.row("Vita Approval Request", name)["pending_approvers"] == ",ceo@x,"
    svc.act(name, "ceo@x", True)
    assert fake_frappe.row("Vita Approval Request", name)["pending_approvers"] == ""


def test_submit_parallel_with_quorum(svc: Any, fake_frappe: Any) -> None:
    name = _submit(svc, [{"approvers": ["a@x", "b@x"], "quorum": 2}, ["c@x"]], "parallel")
    row = fake_frappe.row("Vita Approval Request", name)
    flow = json.loads(row["flow_json"])
    assert flow["mode"] == "PARALLEL" and flow["levels"][0]["quorum"] == 2
    assert row["pending_approvers"] == ",a@x,b@x,c@x,"
    svc.act(name, "c@x", True)  # cấp 2 duyệt trước: hợp lệ ở chế độ song song
    assert svc.act(name, "a@x", True)["status"] == "PENDING"  # cấp 1 mới đủ 1/2
    assert svc.act(name, "b@x", True)["status"] == "APPROVED"


def test_submit_rejects_unknown_mode(svc: Any) -> None:
    with pytest.raises(InvalidArgumentError):
        _submit(svc, [["a@x"]], "ROUND_ROBIN")


def _handlers(fake: Any, calls: list[Any]) -> None:
    def ok(*args: Any) -> None:
        calls.append(args)

    def bad(*_args: Any) -> None:
        raise RuntimeError("handler hỏng")

    fake.hooks["vita_approval_handlers"] = ["h.bad", "h.ok"]
    fake.attrs.update({"h.ok": ok, "h.bad": bad})


def test_terminal_result_dispatches_to_handlers_and_isolates_failures(
    svc: Any, fake_frappe: Any
) -> None:
    calls: list[Any] = []
    _handlers(fake_frappe, calls)
    name = _submit(svc, [["a@x"]])
    assert svc.act(name, "a@x", True)["status"] == "APPROVED"
    assert calls == [("Vita Purchase Request", "PR-1", "APPROVED", name)]  # handler sau handler lỗi
    assert fake_frappe.row("Vita Approval Request", name)["status"] == "APPROVED"  # quyết định giữ
    assert [e[0] for e in fake_frappe.db.savepoints] == ["savepoint", "rollback", "savepoint"]
    assert fake_frappe.db.savepoints[1][1] == fake_frappe.db.savepoints[0][1]  # rollback cùng điểm
    assert len(fake_frappe.error_logs) == 1
    assert fake_frappe.error_logs[0]["reference_name"] == name


def test_rejection_and_non_terminal_steps(svc: Any, fake_frappe: Any) -> None:
    calls: list[Any] = []
    _handlers(fake_frappe, calls)
    first = _submit(svc, [["a@x"], ["ceo@x"]])
    svc.act(first, "a@x", True)
    assert calls == []  # chưa kết thúc: không báo
    svc.act(first, "ceo@x", False)
    assert calls[-1][2] == "REJECTED"


def test_cancel_open_notifies_handlers_with_cancelled(svc: Any, fake_frappe: Any) -> None:
    calls: list[Any] = []
    _handlers(fake_frappe, calls)
    name = _submit(svc, [["a@x"]])
    assert svc.cancel_open("Vita Purchase Request", "PR-1", "CANCELLED", "u@x") == 1
    assert calls == [("Vita Purchase Request", "PR-1", "CANCELLED", name)]
    row = fake_frappe.row("Vita Approval Request", name)
    assert row["status"] == "REJECTED" and row["pending_approvers"] == ""


def test_backfill_pending_approvers(svc: Any, fake_frappe: Any) -> None:
    name = _submit(svc, [["a@x"]])
    fake_frappe.row("Vita Approval Request", name)["pending_approvers"] = ""
    fake_frappe.put("Vita Approval Request", "OLD", status="APPROVED", flow_json="{}")
    assert svc.backfill_pending_approvers() == 1
    assert fake_frappe.row("Vita Approval Request", name)["pending_approvers"] == ",a@x,"


# ---------------- handler của từng module ----------------


def _enable(monkeypatch: pytest.MonkeyPatch, module: Any, on: bool = True) -> None:
    monkeypatch.setattr(module, "requested_modules", lambda: dict(ALL_ON) if on else {})


def _request(fake: Any, name: str, doctype: str, ref: str, status: str) -> None:
    """Phiếu duyệt đã đăng ký của chứng từ (handler chỉ tin phiếu khớp chứng từ + trạng thái)."""
    fake.put("Vita Approval Request", name, ref_doctype=doctype, ref_name=ref, status=status)


def test_purchase_handler_finalizes_pending_request_only(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.services import approval_handler as h

    _enable(monkeypatch, h)
    fake_frappe.put("Vita Purchase Request", "PR-1", status="Pending Approval")
    fake_frappe.put("Vita Purchase Request", "PR-2", status="Cancelled")
    fake_frappe.put("Vita Purchase Request", "PR-3", status="Pending Approval")
    _request(fake_frappe, "R1", "Vita Purchase Request", "PR-1", "APPROVED")
    _request(fake_frappe, "R2", "Vita Purchase Request", "PR-2", "REJECTED")
    _request(fake_frappe, "R3", "Vita Purchase Request", "PR-3", "REJECTED")
    h.on_approval_result("Vita Purchase Request", "PR-1", "APPROVED", "R1")
    h.on_approval_result("Vita Purchase Request", "PR-2", "REJECTED", "R2")  # đã huỷ: bỏ qua
    h.on_approval_result("Vita Purchase Request", "PR-3", "CANCELLED", "R3")  # không đổi
    h.on_approval_result("Vita Sales Quotation", "PR-3", "APPROVED", "R4")  # sai DocType
    h.on_approval_result("Vita Purchase Request", "PR-1", "REJECTED", "R1")  # đã Approved: bỏ qua
    status = {
        n: fake_frappe.row("Vita Purchase Request", n)["status"] for n in ("PR-1", "PR-2", "PR-3")
    }
    assert status == {"PR-1": "Approved", "PR-2": "Cancelled", "PR-3": "Pending Approval"}
    h.on_approval_result("Vita Purchase Request", "PR-3", "REJECTED", "R3")
    assert fake_frappe.row("Vita Purchase Request", "PR-3")["status"] == "Rejected"


def test_handlers_ignore_results_when_module_is_off(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.services import approval_handler as ph
    from vita_erp.modules.sales.services import approval_handler as sh

    _enable(monkeypatch, ph, on=False)
    _enable(monkeypatch, sh, on=False)
    fake_frappe.put("Vita Purchase Request", "PR-1", status="Pending Approval")
    fake_frappe.put("Vita Sales Quotation", "QN-1", status="Pending Approval")
    ph.on_approval_result("Vita Purchase Request", "PR-1", "APPROVED", "R1")
    sh.on_approval_result("Vita Sales Quotation", "QN-1", "APPROVED", "R1")
    assert fake_frappe.row("Vita Purchase Request", "PR-1")["status"] == "Pending Approval"
    assert fake_frappe.row("Vita Sales Quotation", "QN-1")["status"] == "Pending Approval"


def test_sales_handler_sets_approved_or_rejected_idempotently(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.sales.services import approval_handler as h

    _enable(monkeypatch, h)
    for n, st in (
        ("QN-1", "Pending Approval"),
        ("QN-2", "Pending Approval"),
        ("QN-3", "Cancelled"),
    ):
        fake_frappe.put("Vita Sales Quotation", n, status=st)
    _request(fake_frappe, "R1", "Vita Sales Quotation", "QN-1", "APPROVED")
    _request(fake_frappe, "R2", "Vita Sales Quotation", "QN-2", "REJECTED")
    _request(fake_frappe, "R3", "Vita Sales Quotation", "QN-3", "APPROVED")
    h.on_approval_result("Vita Sales Quotation", "QN-1", "APPROVED", "R1")
    h.on_approval_result("Vita Sales Quotation", "QN-2", "REJECTED", "R2")
    h.on_approval_result("Vita Sales Quotation", "QN-3", "APPROVED", "R3")
    h.on_approval_result("Vita Sales Quotation", "QN-1", "REJECTED", "R1")  # đã Approved: giữ
    h.on_approval_result("Vita Sales Quotation", "QN-2", "CANCELLED", "R2")
    got = {
        n: fake_frappe.row("Vita Sales Quotation", n)["status"] for n in ("QN-1", "QN-2", "QN-3")
    }
    assert got == {"QN-1": "Approved", "QN-2": "Rejected", "QN-3": "Cancelled"}


def test_hrm_handler_routes_to_leave_finalize(
    monkeypatch: pytest.MonkeyPatch, fake_frappe: Any
) -> None:
    from vita_erp.modules.hrm.services import approval_handler as h

    _enable(monkeypatch, h)
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        h.leave_service, "finalize_from_approval", lambda n, ok: seen.append((n, ok)) or ""
    )
    _request(fake_frappe, "R1", "Vita Leave Request", "L-1", "APPROVED")
    _request(fake_frappe, "R2", "Vita Leave Request", "L-2", "REJECTED")
    h.on_approval_result("Vita Leave Request", "L-1", "APPROVED", "R1")
    h.on_approval_result("Vita Leave Request", "L-2", "REJECTED", "R2")
    h.on_approval_result("Vita Leave Request", "L-3", "CANCELLED", "R3")
    h.on_approval_result("Vita Purchase Request", "PR-1", "APPROVED", "R4")
    assert seen == [("L-1", True), ("L-2", False)]


def test_hooks_stamp_creator_scope_on_every_vita_doc() -> None:
    assert hooks.doc_events["*"]["before_insert"].endswith("frappe_api.stamp_scope")


class _Doc(SimpleNamespace):
    def get(self, key: str) -> Any:
        return getattr(self, key, None)

    def set(self, key: str, value: Any) -> None:
        setattr(self, key, value)


def test_stamp_scope_fills_department_and_branch_only_when_empty(
    api: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = SimpleNamespace(has_field=lambda f: f in ("department", "branch"))
    monkeypatch.setattr(api.frappe, "get_meta", lambda _dt: meta, raising=False)
    monkeypatch.setattr(api.frappe, "session", SimpleNamespace(user="me@x"), raising=False)
    seen: list[list[str]] = []

    def fake_employee(_user: str, fields: list[str]) -> Any:
        seen.append(list(fields))
        return _Doc(department="Kinh doanh", branch="HCM")

    monkeypatch.setattr(api, "active_employee", fake_employee)
    blank = _Doc(doctype="Vita Sales Quotation", department=None, branch=None)
    api.stamp_scope(blank)
    assert (blank.department, blank.branch) == ("Kinh doanh", "HCM")
    keep = _Doc(doctype="Vita Sales Quotation", department="Kế toán", branch=None)
    api.stamp_scope(keep)
    assert (keep.department, keep.branch) == ("Kế toán", "HCM")  # không ghi đè giá trị đã có
    assert seen[-1] == ["branch"]
    other = _Doc(doctype="Sales Order", department=None, branch=None)
    api.stamp_scope(other)  # không phải DocType Vita: bỏ qua
    assert other.department is None
