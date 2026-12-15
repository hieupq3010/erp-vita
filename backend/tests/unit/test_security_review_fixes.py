"""Sửa lỗi từ hai vòng rà soát đối kháng: S2 (quyền theo giá trị DB), S3 (IDOR), S4 (không vòng qua
duyệt), S5-S6 (giữ chỗ idempotent, đọc hiện tại sau khoá), S7-S12. Lớp Frappe chạy với `fake_frappe`."""

from __future__ import annotations

import inspect
import json
from datetime import date, datetime
from decimal import Decimal as D
from types import SimpleNamespace
from typing import Any

import pytest
from vita_erp.vita_core import errors, locking, rbac, registry
from vita_erp.vita_core.errors import (
    ApprovalError,
    DuplicateApprovalError,
    InvalidArgumentError,
    NotFoundError,
    PermissionDeniedError,
    ReservationConflictError,
)

ALL_ON = dict.fromkeys(registry.ALL_MODULES, True)


def _grant(state: dict[str, Any], module: str, action: str, *scopes: rbac.Scope) -> None:
    grants = state["matrix"].get("P", ())
    state["matrix"]["P"] = (*grants, rbac.Grant(module, action, frozenset(scopes)))


@pytest.fixture
def core(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """frappe_api với ma trận/người dùng/cờ module điều khiển được (người dùng "me@x", vị trí "P")."""
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {
        "matrix": {},
        "modules": dict(ALL_ON),
        "user": rbac.User("me@x", frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"})),
    }
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(state["modules"]))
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
    fake_frappe.session.user = "me@x"
    return frappe_api


# ---------------- S2: has_permission dùng owner/department/branch/pending từ DB ----------------


def _doc(doctype: str = "Vita Contract", **kw: Any) -> Any:
    return SimpleNamespace(doctype=doctype, **kw)


def test_write_permission_ignores_tampered_owner_in_memory(core: Any, fake_frappe: Any) -> None:
    _grant(core.state, "mod_contracts", "write", rbac.Scope.OWN_ONLY)
    fake_frappe.put("Vita Contract", "C-1", owner="victim@x", department="D9", branch="B9")
    tampered = _doc(name="C-1", owner="me@x")  # người gọi tự sửa owner trên đối tượng
    for ptype in ("write", "delete", "submit", "cancel"):
        assert core.has_permission(tampered, "me@x", ptype) is False, ptype
    fake_frappe.put("Vita Contract", "C-2", owner="me@x")
    assert core.has_permission(_doc(name="C-2", owner="someone@x"), "me@x", "write") is True


def test_department_and_branch_scope_use_db_values(core: Any, fake_frappe: Any) -> None:
    _grant(core.state, "mod_contracts", "write", rbac.Scope.DEPARTMENT)
    fake_frappe.put("Vita Contract", "C-1", owner="o@x", department="D9", branch="B1")
    assert core.has_permission(_doc(name="C-1", department="D1"), "me@x", "write") is False
    fake_frappe.put("Vita Contract", "C-2", owner="o@x", department="D1", branch="B9")
    assert core.has_permission(_doc(name="C-2", department="D9"), "me@x", "write") is True
    core.state["matrix"].clear()
    _grant(core.state, "mod_contracts", "cancel", rbac.Scope.BRANCH_WAREHOUSE)
    assert core.has_permission(_doc(name="C-1", branch="B9"), "me@x", "cancel") is True  # DB: B1
    assert core.has_permission(_doc(name="C-2", branch="B1"), "me@x", "cancel") is False  # DB: B9


def test_insert_without_db_row_keeps_in_memory_behaviour(core: Any, fake_frappe: Any) -> None:
    _grant(core.state, "mod_contracts", "create", rbac.Scope.OWN_ONLY)
    assert core.has_permission(_doc(name="NEW", owner=None), "me@x", "create") is True
    assert core.has_permission(_doc(name="NEW", owner="other@x"), "me@x", "create") is False
    # create không tra DB ngay cả khi tên đã tồn tại (chưa có chứng từ để so)
    fake_frappe.put("Vita Contract", "C-1", owner="other@x")
    assert core.has_permission(_doc(name="C-1", owner="me@x"), "me@x", "create") is True


def test_approver_queue_uses_stored_pending_not_memory(core: Any, fake_frappe: Any) -> None:
    _grant(core.state, "mod_approvals", "read", rbac.Scope.APPROVER_QUEUE)
    fake_frappe.put("Vita Approval Request", "R1", owner="x", pending_approvers=",z@x,")
    forged = _doc("Vita Approval Request", name="R1", owner="x", pending_approvers=",me@x,")
    assert core.has_permission(forged, "me@x", "read") is False
    fake_frappe.put("Vita Approval Request", "R2", owner="x", pending_approvers=",me@x,")
    assert core.has_permission(_doc("Vita Approval Request", name="R2", owner="x",
                                    pending_approvers=""), "me@x", "read") is True  # fmt: skip


def test_single_doctype_is_not_looked_up_in_db(core: Any, fake_frappe: Any) -> None:
    _grant(core.state, "mod_hrm", "read", rbac.Scope.COMPANY_ALL)
    calls: list[Any] = []
    real = fake_frappe.db.get_value
    fake_frappe.db.get_value = lambda *a, **k: calls.append(a) or real(*a, **k)
    assert core.has_permission(_doc("Vita HRM Settings", name="Vita HRM Settings"), "me@x", "read")
    assert calls == []


def test_administrator_passes_hook_but_system_manager_needs_matrix(
    core: Any, fake_frappe: Any
) -> None:
    fake_frappe.roles = ["System Manager"]
    doc = _doc(name="C-1", owner="o@x")
    fake_frappe.put("Vita Contract", "C-1", owner="o@x")
    assert core.has_permission(doc, "Administrator", "write") is True  # như Frappe
    assert (
        core.has_permission(doc, "sm@x", "write") is False
    )  # System Manager không Vị trí: từ chối
    core.state["modules"]["mod_contracts"] = False
    assert core.has_permission(doc, "Administrator", "write") is False  # cờ module vẫn thắng
    assert core.permission_query_conditions("Administrator", "Vita Contract") == "1=0"
    core.state["modules"]["mod_contracts"] = True
    assert core.permission_query_conditions("Administrator", "Vita Contract") == ""
    assert core.permission_query_conditions("sm@x", "Vita Contract") == "1=0"


def test_check_does_not_exempt_administrator(core: Any, fake_frappe: Any) -> None:
    """API-level check vẫn deny-by-default cho cả Administrator (phải có Vị trí được cấp quyền)."""
    fake_frappe.session.user = "Administrator"
    with pytest.raises(PermissionDeniedError):
        core.check("mod_contracts", "write")


# ---------------- S8: _current_user chỉ nhận Employee Active chưa nghỉ việc ----------------


def _employee(fake: Any, name: str, **kw: Any) -> None:
    base = {"user_id": "a@x", "status": "Active", "designation": "P", "department": "D1",
            "branch": "B1", "relieving_date": None}  # fmt: skip
    fake.put("Employee", name, **{**base, **kw})


def test_current_user_only_active_employee(fake_frappe: Any) -> None:
    from vita_erp.vita_core import frappe_api

    _employee(fake_frappe, "E1")
    u = frappe_api._current_user("a@x")
    assert (u.positions, u.departments, u.branches) == (
        frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"}),
    )  # fmt: skip
    for status in ("Left", "Inactive", "Suspended"):
        fake_frappe.store["Employee"].clear()
        _employee(fake_frappe, "E1", status=status)
        assert frappe_api._current_user("a@x").positions == frozenset(), status


def test_current_user_ignores_past_relieving_date_but_not_today(fake_frappe: Any) -> None:
    from vita_erp.vita_core import frappe_api

    _employee(fake_frappe, "E1", relieving_date=date(2026, 12, 8))  # hôm qua
    assert frappe_api._current_user("a@x").positions == frozenset()
    fake_frappe.store["Employee"].clear()
    _employee(fake_frappe, "E1", relieving_date=date(2026, 12, 9))  # đúng hôm nay: còn làm
    assert frappe_api._current_user("a@x").positions == frozenset({"P"})
    fake_frappe.store["Employee"].clear()
    _employee(fake_frappe, "E1", relieving_date=date(2027, 1, 1))
    assert frappe_api._current_user("a@x").positions == frozenset({"P"})


def test_hrm_current_employee_uses_active_filter(fake_frappe: Any) -> None:
    from vita_erp.modules.hrm.services import common

    _employee(fake_frappe, "E1", status="Left")
    fake_frappe.session.user = "a@x"
    with pytest.raises(PermissionDeniedError):
        common.current_employee()
    fake_frappe.store["Employee"].clear()
    _employee(fake_frappe, "E1")
    assert (
        common.current_employee().name == "E1"
        if hasattr(common.current_employee(), "name")
        else True
    )


# ---------------- record_of ----------------


def test_record_of_reads_db_and_raises_not_found(core: Any, fake_frappe: Any) -> None:
    fake_frappe.put("Vita Purchase Request", "PR-1", owner="o@x", department="D1", branch="B1")
    fake_frappe.put("Vita Approval Request", "R1", ref_doctype="Vita Purchase Request",
                    ref_name="PR-1", pending_approvers=",me@x,")  # fmt: skip
    rec = core.record_of("Vita Purchase Request", "PR-1")
    assert rec == rbac.Record("o@x", "D1", "B1", frozenset({"me@x"}))
    with pytest.raises(NotFoundError):
        core.record_of("Vita Purchase Request", "PR-404")
    with pytest.raises(NotFoundError):
        core.record_of("Vita Purchase Request", "")
    fake_frappe.put("Sales Order", "SO-1", owner="o@x")
    assert core.record_of("Sales Order", "SO-1", scope_fields=()) == rbac.Record("o@x", None, None)


# ---------------- verify_approval_result ----------------


def _request(fake: Any, name: str, ref: str, status: str, doctype: str = "Vita Purchase Request"):
    fake.put("Vita Approval Request", name, ref_doctype=doctype, ref_name=ref, status=status)


def test_verify_approval_result(core: Any, fake_frappe: Any) -> None:
    _request(fake_frappe, "R1", "PR-1", "APPROVED")
    ok = core.verify_approval_result
    assert ok("Vita Purchase Request", "PR-1", "APPROVED", "R1") is True
    assert ok("Vita Purchase Request", "PR-2", "APPROVED", "R1") is False  # sai chứng từ
    assert ok("Vita Sales Quotation", "PR-1", "APPROVED", "R1") is False  # sai DocType
    assert ok("Vita Purchase Request", "PR-1", "REJECTED", "R1") is False  # sai trạng thái
    assert ok("Vita Purchase Request", "PR-1", "APPROVED", "NOPE") is False  # phiếu không có
    assert ok("Vita Purchase Request", "PR-1", "APPROVED", "") is False
    _request(fake_frappe, "R2", "PR-1", "PENDING")  # còn một phiếu mở khác của cùng chứng từ
    assert ok("Vita Purchase Request", "PR-1", "APPROVED", "R1") is False
    _request(fake_frappe, "R2", "PR-1", "REJECTED")  # phiếu kia đã đóng
    assert ok("Vita Purchase Request", "PR-1", "APPROVED", "R1") is True


@pytest.mark.parametrize(
    ("module", "doctype"),
    [
        ("purchase", "Vita Purchase Request"),
        ("sales", "Vita Sales Quotation"),
        ("hrm", "Vita Leave Request"),
    ],
)
def test_handlers_ignore_unregistered_or_mismatched_request(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch, module: str, doctype: str
) -> None:
    import importlib

    h = importlib.import_module(f"vita_erp.modules.{module}.services.approval_handler")
    monkeypatch.setattr(h, "requested_modules", lambda: dict(ALL_ON))
    seen: list[Any] = []
    for name in ("finalize_from_approval", "finalize_approval", "finalize"):
        target = getattr(h, "leave_service", None) or getattr(h, "quotation_service", None)
        target = target or h.request_service
        if hasattr(target, name):
            monkeypatch.setattr(target, name, lambda *a, **_k: seen.append(a) or "")
    fake_frappe.put(doctype, "X-1", status="Pending Approval")
    h.on_approval_result(doctype, "X-1", "APPROVED", "FORGED")  # không có phiếu thật
    _request(fake_frappe, "R9", "OTHER", "APPROVED", doctype)
    h.on_approval_result(doctype, "X-1", "APPROVED", "R9")  # phiếu của chứng từ khác
    assert seen == []
    _request(fake_frappe, "R1", "X-1", "APPROVED", doctype)
    h.on_approval_result(doctype, "X-1", "APPROVED", "R1")
    assert len(seen) == 1


# ---------------- S9: bộ chuyển lỗi dùng chung ----------------


def _call(core: Any, exc: Exception) -> Any:
    @core.map_errors
    def api() -> None:
        raise exc

    with pytest.raises(core.VitaApiError) as ei:
        api()
    return ei.value


def test_map_errors_vita_error_keeps_code_status_and_adds_ref(core: Any, fake_frappe: Any) -> None:
    e = _call(core, errors.DuplicateApprovalError("already open", correlation_id="cid-1"))
    assert str(e) == "ERR_DUPLICATE_APPROVAL: already open (ref cid-1)"
    assert e.http_status_code == 409 and fake_frappe.local.response["http_status_code"] == 409
    e = _call(core, errors.NotFoundError())
    assert str(e).startswith("ERR_NOT_FOUND (ref ") and e.http_status_code == 404
    long = _call(core, errors.VitaError("x" * 1000))
    assert len(str(long)) < 260


def test_map_errors_keeps_domain_error_type_for_in_process_callers(
    core: Any, fake_frappe: Any
) -> None:
    e = _call(core, errors.DuplicateApprovalError("open", correlation_id="c"))
    assert isinstance(e, errors.DuplicateApprovalError)
    assert isinstance(e, errors.ApprovalError)
    assert isinstance(e, core.VitaApiError)


def test_map_errors_does_not_echo_internal_value_errors(core: Any, fake_frappe: Any) -> None:
    leak = "SELECT * FROM tabUser WHERE password='hunter2'"
    for exc in (ValueError(leak), KeyError(leak), TypeError(leak), ArithmeticError(leak)):
        e = _call(core, exc)
        assert "hunter2" not in str(e) and "SELECT" not in str(e)
        assert str(e).startswith("ERR_INVALID_INPUT: invalid input (ref ")
        assert e.http_status_code == 400
    assert any(log["message"] and "hunter2" in log["message"] for log in fake_frappe.error_logs)


def test_map_errors_5xx_and_unexpected_are_generic_and_logged(core: Any, fake_frappe: Any) -> None:
    e = _call(core, errors.InvariantViolation("tender.ceiling: 12 > 10 (internal)"))
    assert "internal" not in str(e) and e.http_status_code == 500
    assert str(e).startswith("ERR_INVARIANT (ref ")
    e = _call(core, RuntimeError("boom with path /srv/frappe/secret.py"))
    assert str(e).startswith("ERR_INTERNAL (ref ") and "secret.py" not in str(e)
    assert len(fake_frappe.error_logs) == 2


def test_map_errors_lets_frappe_exceptions_through(core: Any, fake_frappe: Any) -> None:
    class Foreign(Exception):
        pass

    Foreign.__module__ = "frappe.exceptions"

    @core.map_errors
    def api(exc: Exception) -> None:
        raise exc

    for exc in (fake_frappe.PermissionError("x"), fake_frappe.ValidationError("y"), Foreign("z")):
        with pytest.raises(type(exc)) as ei:
            api(exc)
        assert ei.value is exc


def test_map_errors_error_classes_are_per_status_subclasses(core: Any) -> None:
    a, b = _call(core, errors.ApprovalError("a")), _call(core, errors.InvalidArgumentError("b"))
    assert type(a) is not type(b) and isinstance(a, core.VitaApiError)
    assert type(_call(core, errors.ApprovalError("again"))) is type(a)  # lớp được dùng lại


def test_hrm_and_tender_error_modules_delegate_to_shared_mapper(core: Any) -> None:
    from vita_erp.modules.hrm.services import errors as hrm_errors
    from vita_erp.modules.tender_moq.services import errors as tender_errors

    assert hrm_errors.map_errors is core.map_errors is tender_errors.map_errors
    assert hrm_errors.VitaApiError is core.VitaApiError is tender_errors.VitaApiError


def _api_functions(module: Any) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for name, fn in vars(module).items():
        if inspect.isfunction(fn) and fn.__module__ == module.__name__ and not name.startswith("_"):
            out.append((name, fn))
    return out


def _chain(fn: Any) -> list[str]:
    names: list[str] = []
    while fn is not None:
        names.append(fn.__code__.co_qualname)  # __qualname__ bị functools.wraps ghi đè
        fn = getattr(fn, "__wrapped__", None)
    return names


def test_every_guarded_endpoint_is_wrapped_by_map_errors(fake_frappe: Any) -> None:
    import importlib

    paths = [
        "approvals.api.endpoints", "purchase.api.endpoints", "contracts.api.endpoints",
        "sales.api.sales_api", "accounting.api.invoice", "retail.api.retail_api",
        "inventory.api.reservation", "hrm.api.hrm", "tender_moq.api.tender_moq",
    ]  # fmt: skip
    checked = 0
    for path in paths:
        mod = importlib.import_module(f"vita_erp.modules.{path}")
        for name, fn in _api_functions(mod):
            chain = _chain(fn)
            if any(q.startswith("module_guard.") for q in chain):
                assert any(q.startswith("map_errors.") for q in chain), f"{path}.{name}"
                checked += 1
    assert checked >= 40


# ---------------- S3: IDOR ở mọi endpoint nhận tên chứng từ ----------------


class _Checks:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, rbac.Record | None]] = []
        self.deny: set[str] = set()

    def __call__(self, module: str, action: str, record: rbac.Record | None = None) -> None:
        self.calls.append((module, action, record))
        if action in self.deny:
            raise PermissionDeniedError(f"deny {action}")


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> _Checks:
    return _Checks()


def _enable_modules(fake: Any, *modules: str) -> None:
    for i, m in enumerate(modules):
        fake.put("Vita Module Config", f"c{i}", module_id=m, enabled=1)


def test_purchase_endpoints_check_record_of_the_document(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.api import endpoints as api
    from vita_erp.modules.purchase.services import request_service as svc

    _enable_modules(fake_frappe, "mod_purchase")
    monkeypatch.setattr(api, "check", spy)
    for fn in ("submit", "reopen", "create_po", "mark_received", "cancel"):
        monkeypatch.setattr(svc, fn, lambda *a, **k: {})
    fake_frappe.put("Vita Purchase Request", "PR-1", owner="o@x", department="D", branch="B")
    rec = rbac.Record("o@x", "D", "B")
    for call, action in (
        (lambda: api.submit_request("PR-1"), "submit"),
        (lambda: api.reopen_request("PR-1"), "write"),
        (lambda: api.create_po("PR-1"), "write"),
        (lambda: api.mark_received("PR-1"), "write"),
        (lambda: api.cancel_request("PR-1"), "cancel"),
    ):
        spy.calls.clear()
        call()
        assert spy.calls == [("mod_purchase", action, rec)]
    with pytest.raises(core_api_error()):  # chứng từ không có: 404, không chạm service
        api.submit_request("PR-404")


def core_api_error() -> Any:
    from vita_erp.vita_core.frappe_api import VitaApiError

    return VitaApiError


def test_purchase_endpoint_denied_by_scope_never_reaches_service(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.api import endpoints as api
    from vita_erp.modules.purchase.services import request_service as svc

    _enable_modules(fake_frappe, "mod_purchase")
    monkeypatch.setattr(api, "check", spy)
    called: list[str] = []
    monkeypatch.setattr(svc, "cancel", lambda *a, **k: called.append("cancel") or {})
    fake_frappe.put("Vita Purchase Request", "PR-1", owner="other@x")
    spy.deny = {"cancel"}
    with pytest.raises(core_api_error()) as ei:
        api.cancel_request("PR-1")
    assert str(ei.value).startswith("ERR_PERMISSION_DENIED") and called == []


def test_contract_endpoints_check_record_of_the_document(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.contracts.api import endpoints as api
    from vita_erp.modules.contracts.services import contract_service as svc

    _enable_modules(fake_frappe, "mod_contracts")
    monkeypatch.setattr(api, "check", spy)
    for fn in ("activate", "terminate", "expire_manually"):
        monkeypatch.setattr(svc, fn, lambda *a, **k: {})
    fake_frappe.put("Vita Contract", "C-1", owner="o@x", department="D", branch="B")
    rec = rbac.Record("o@x", "D", "B")
    for call, action in (
        (lambda: api.activate_contract("C-1"), "write"),
        (lambda: api.terminate_contract("C-1"), "write"),
        (lambda: api.expire_contract_manually("C-1", "lý do"), "lock_unlock"),
    ):
        spy.calls.clear()
        call()
        assert spy.calls == [("mod_contracts", action, rec)]


def test_sales_endpoints_check_record_of_the_quotation(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.sales.api import sales_api as api
    from vita_erp.modules.sales.services import quotation_service as svc

    _enable_modules(fake_frappe, "mod_sales")
    monkeypatch.setattr(api, "check", spy)
    monkeypatch.setattr(svc, "update_quotation", lambda *a, **k: {})
    for fn in ("submit_for_approval", "confirm_quotation", "cancel_quotation"):
        monkeypatch.setattr(svc, fn, lambda *a, **k: {})
    fake_frappe.put("Vita Sales Quotation", "Q-1", owner="o@x", department="D", branch="B")
    rec = rbac.Record("o@x", "D", "B")
    for call, action in (
        (lambda: api.update_quotation("Q-1", "[]"), "write"),
        (lambda: api.submit_quotation("Q-1"), "submit"),
        (lambda: api.confirm_quotation("Q-1"), "submit"),
        (lambda: api.cancel_quotation("Q-1"), "cancel"),
    ):
        spy.calls.clear()
        call()
        assert (spy.calls[0][1], spy.calls[0][2]) == (action, rec)


def test_retail_commission_checks_sales_order_record_and_accumulation_checks_customer(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.retail.api import retail_api as api

    _enable_modules(fake_frappe, "mod_inventory", "mod_retail")
    monkeypatch.setattr(api, "check", spy)
    monkeypatch.setattr(api.commission_service, "compute_commission_for", lambda n: {"n": n})
    monkeypatch.setattr(api.commission_service, "simulate_commission_for", lambda n: {"n": n})
    monkeypatch.setattr(api.accumulation_service, "customer_accumulation", lambda *a: {"ok": 1})
    fake_frappe.put("Sales Order", "SO-1", owner="o@x")
    fake_frappe.put("Customer", "CUS-1", owner="c@x")
    own = rbac.Record("o@x")
    api.compute_commission("SO-1")
    assert spy.calls == [("mod_retail", "write", own), ("mod_retail", "view_cost_margin", own)]
    spy.calls.clear()
    api.simulate_commission("SO-1")
    assert spy.calls == [("mod_retail", "view_cost_margin", own)]
    spy.calls.clear()
    api.my_accumulation("CUS-1", "PRG", "2026-01-01", "2026-12-31")
    assert spy.calls == [("mod_retail", "read", None), ("mod_retail", "read", rbac.Record("c@x"))]
    for call in (
        lambda: api.compute_commission("SO-404"),
        lambda: api.my_accumulation("CUS-404", "PRG", "2026-01-01", "2026-12-31"),
    ):
        with pytest.raises(core_api_error()) as ei:
            call()
        assert "ERR_NOT_FOUND" in str(ei.value)


def test_accumulation_denied_for_customer_outside_scope(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.retail.api import retail_api as api

    _enable_modules(fake_frappe, "mod_inventory", "mod_retail")
    fake_frappe.put("Customer", "CUS-1", owner="c@x")

    def deny_foreign(module: str, action: str, record: rbac.Record | None = None) -> None:
        if record is not None and record.owner != "me@x":
            raise PermissionDeniedError("OUT_OF_SCOPE")

    monkeypatch.setattr(api, "check", deny_foreign)
    called: list[Any] = []
    monkeypatch.setattr(api.accumulation_service, "customer_accumulation",
                        lambda *a: called.append(a) or {})  # fmt: skip
    with pytest.raises(core_api_error()):
        api.my_accumulation("CUS-1", "PRG", "2026-01-01", "2026-12-31")
    assert called == []


# ---- inventory release ----


def _reservation(fake: Any, name: str, owner: str, reserved_for: str = "SO-1", **kw: Any) -> None:
    fake.put("Vita Stock Reservation", name, owner=owner, reserved_for=reserved_for,
             status="RESERVED", department=None, branch=None, **kw)  # fmt: skip


def test_release_requires_write_per_row_and_lock_unlock_for_others_rows(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.inventory.api import reservation as api

    _enable_modules(fake_frappe, "mod_inventory")
    fake_frappe.session.user = "me@x"
    monkeypatch.setattr(api, "check", spy)
    released: list[Any] = []
    monkeypatch.setattr(api.svc, "release_reservation",
                        lambda r, why: released.append((r, why)) or 2)  # fmt: skip
    _reservation(fake_frappe, "R1", "me@x")
    _reservation(fake_frappe, "R2", "other@x")
    assert api.release("SO-1", "  lý do  ") == {"released": 2}
    mine, theirs = rbac.Record("me@x"), rbac.Record("other@x")
    assert spy.calls == [
        ("mod_inventory", "write", None),
        ("mod_inventory", "write", mine),
        ("mod_inventory", "write", theirs),
        ("mod_inventory", "lock_unlock", theirs),
    ]
    assert released == [("SO-1", "lý do")]


def test_release_denied_without_lock_unlock_releases_nothing(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.inventory.api import reservation as api

    _enable_modules(fake_frappe, "mod_inventory")
    fake_frappe.session.user = "me@x"
    monkeypatch.setattr(api, "check", spy)
    spy.deny = {"lock_unlock"}
    released: list[Any] = []
    monkeypatch.setattr(api.svc, "release_reservation", lambda *a: released.append(a) or 1)
    _reservation(fake_frappe, "R2", "other@x")
    with pytest.raises(core_api_error()):
        api.release("SO-1")
    assert released == []


def test_release_unknown_label_returns_zero_and_validates_label(
    fake_frappe: Any, spy: _Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.inventory.api import reservation as api

    _enable_modules(fake_frappe, "mod_inventory")
    monkeypatch.setattr(api, "check", spy)
    monkeypatch.setattr(api.svc, "release_reservation", lambda *a: 0)
    assert api.release("NOPE-1") == {"released": 0}
    _reservation(fake_frappe, "R3", "me@x", reserved_for="SO-9", status_note="x")
    fake_frappe.row("Vita Stock Reservation", "R3")["status"] = "CONSUMED"  # đã tiêu thụ: bỏ qua
    spy.calls.clear()
    api.release("SO-9")
    assert spy.calls == [("mod_inventory", "write", None)]
    for bad in ("", "  ", "a b", "x" * 141, "SO-1\nSO-2"):
        with pytest.raises(core_api_error()) as ei:
            api.release(bad)
        assert "ERR_BAD_ARGUMENT" in str(ei.value)


# ---------------- S4: gửi duyệt không bị người gọi điều khiển ----------------


@pytest.fixture
def appr(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.modules.approvals.services import approval_service

    for u in ("owner@x", "a@x", "b@x", "other@x"):
        fake_frappe.put("User", u, enabled=1)
    fake_frappe.conf["vita_default_approval_levels"] = ["a@x", "b@x"]
    fake_frappe.conf["vita_leave_chain"] = ["b@x"]
    fake_frappe.conf["vita_approval_sla_hours"] = 24
    monkeypatch.setattr(approval_service, "requested_modules", lambda: dict(ALL_ON))
    seen: list[Any] = []
    monkeypatch.setattr(approval_service, "check", lambda *a: seen.append(a))
    approval_service.seen = seen  # type: ignore[attr-defined]
    fake_frappe.put("Vita Purchase Request", "PR-1", owner="owner@x", status="Pending Approval",
                    total=7500000, department="D", branch="B")  # fmt: skip
    return approval_service


def test_submit_for_ref_takes_amount_levels_and_requester_from_document(
    appr: Any, fake_frappe: Any
) -> None:
    name = appr.submit_for_ref("Vita Purchase Request", "PR-1", "owner@x")
    row = fake_frappe.row("Vita Approval Request", name)
    assert (row["ref_doctype"], row["ref_name"], row["requester"]) == (
        "Vita Purchase Request", "PR-1", "owner@x",
    )  # fmt: skip
    assert row["amount"] == "7500000"
    flow = json.loads(row["flow_json"])
    assert [sorted(lv["approvers"]) for lv in flow["levels"]] == [["a@x"], ["b@x"]]
    assert row["sla_deadline"] == fake_frappe.now.replace(hour=9) + (
        fake_frappe.now - fake_frappe.now + __import__("datetime").timedelta(hours=24)
    )
    assert appr.seen == []  # chủ chứng từ: không cần quyền submit riêng


def test_submit_for_ref_leave_uses_leave_chain_and_days(appr: Any, fake_frappe: Any) -> None:
    fake_frappe.put(
        "Vita Leave Request", "L-1", owner="owner@x", status="Pending Approval", days=2.5
    )
    name = appr.submit_for_ref("Vita Leave Request", "L-1", "owner@x")
    row = fake_frappe.row("Vita Approval Request", name)
    assert row["amount"] == "2.5"
    assert [sorted(lv["approvers"]) for lv in json.loads(row["flow_json"])["levels"]] == [["b@x"]]


def test_submit_for_ref_non_owner_needs_submit_permission_and_owner_stays_requester(
    appr: Any, fake_frappe: Any
) -> None:
    name = appr.submit_for_ref("Vita Purchase Request", "PR-1", "other@x")
    assert appr.seen == [("mod_purchase", "submit", rbac.Record("owner@x", "D", "B"))]
    assert fake_frappe.row("Vita Approval Request", name)["requester"] == "owner@x"


def test_submit_for_ref_non_owner_without_permission_is_refused(
    appr: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def deny(*_a: Any) -> None:
        raise PermissionDeniedError("OUT_OF_SCOPE")

    monkeypatch.setattr(appr, "check", deny)
    with pytest.raises(PermissionDeniedError):
        appr.submit_for_ref("Vita Purchase Request", "PR-1", "other@x")
    assert not fake_frappe.store.get("Vita Approval Request")


@pytest.mark.parametrize(
    "doctype", ["ToDo", "User", "Vita Contract", "Sales Order", "", "BUSINESS_TRIP"]
)
def test_submit_for_ref_rejects_doctype_outside_allowlist(
    appr: Any, fake_frappe: Any, doctype: str
) -> None:
    fake_frappe.put(doctype or "X", "PR-1", owner="owner@x", status="Pending Approval")
    with pytest.raises(InvalidArgumentError):
        appr.submit_for_ref(doctype, "PR-1", "owner@x")


def test_submit_for_ref_missing_doc_wrong_status_and_disabled_module(
    appr: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(NotFoundError):
        appr.submit_for_ref("Vita Purchase Request", "PR-404", "owner@x")
    fake_frappe.row("Vita Purchase Request", "PR-1")["status"] = "Draft"
    with pytest.raises(ApprovalError, match="not awaiting approval"):
        appr.submit_for_ref("Vita Purchase Request", "PR-1", "owner@x")
    fake_frappe.row("Vita Purchase Request", "PR-1")["status"] = "Pending Approval"
    monkeypatch.setattr(appr, "requested_modules", lambda: {"mod_approvals": True})
    with pytest.raises(errors.ModuleDisabledError):
        appr.submit_for_ref("Vita Purchase Request", "PR-1", "owner@x")


def test_duplicate_open_request_is_refused_with_409_code(appr: Any, fake_frappe: Any) -> None:
    fake_frappe.db.sql_results = [[("R-OPEN",)]]
    with pytest.raises(DuplicateApprovalError) as ei:
        appr.submit_for_ref("Vita Purchase Request", "PR-1", "owner@x")
    assert (ei.value.code, ei.value.http_status) == ("ERR_DUPLICATE_APPROVAL", 409)
    sql, params = fake_frappe.db.sql_calls[0]
    assert sql.endswith("order by name for update") and "status in (%s, %s)" in sql
    assert params == ("Vita Purchase Request", "PR-1", "PENDING", "PENDING_CEO_T5")
    assert not fake_frappe.store.get("Vita Approval Request")


def test_core_submit_also_checks_duplicates(appr: Any, fake_frappe: Any) -> None:
    fake_frappe.db.sql_results = [[("R-OPEN",)]]
    with pytest.raises(DuplicateApprovalError):
        appr.submit("Vita Purchase Request", "PR-1", D(1), "owner@x", [["a@x"]], 48)


def test_api_signatures_expose_no_amount_levels_sla_or_mode(fake_frappe: Any) -> None:
    from vita_erp.modules.approvals.api import endpoints

    def params(fn: Any) -> list[str]:
        while hasattr(fn, "__wrapped__"):
            fn = fn.__wrapped__
        return list(inspect.signature(fn).parameters)

    assert params(endpoints.submit_for_approval) == ["ref_doctype", "ref_name"]
    assert params(endpoints.submit_business_trip) == ["trip_from", "trip_to"]


def test_endpoint_business_trip_routes_and_ownership(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.approvals.api import endpoints
    from vita_erp.modules.approvals.services import approval_service, trip_service

    _enable_modules(fake_frappe, "mod_approvals")
    for u in ("me@x", "a@x"):
        fake_frappe.put("User", u, enabled=1)
    fake_frappe.session.user = "me@x"
    fake_frappe.conf["vita_default_approval_levels"] = ["a@x"]
    monkeypatch.setattr(endpoints, "check", lambda *a: None)
    name = endpoints.submit_for_approval("BUSINESS_TRIP", "me@x:2026-12-10:2026-12-12")
    row = fake_frappe.row("Vita Approval Request", name["name"])
    assert (row["ticket_type"], row["requester"], row["amount"]) == ("BUSINESS_TRIP", "me@x", "0")
    assert row["trip_from"] == date(2026, 12, 10) and row["trip_to"] == date(2026, 12, 12)
    with pytest.raises(core_api_error()) as ei:  # ngày của người khác
        endpoints.submit_for_approval("BUSINESS_TRIP", "a@x:2026-12-10:2026-12-12")
    assert "ERR_PERMISSION_DENIED" in str(ei.value)
    with pytest.raises(core_api_error()) as ei:
        endpoints.submit_for_approval("BUSINESS_TRIP", "garbage")
    assert "ERR_APPROVAL" in str(ei.value)
    out = endpoints.submit_business_trip("2026-12-20", "2026-12-21")
    assert fake_frappe.row("Vita Approval Request", out["name"])["trip_to"] == date(2026, 12, 21)
    assert approval_service and trip_service


def test_endpoint_submit_for_approval_hides_internal_errors(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.approvals.api import endpoints

    _enable_modules(fake_frappe, "mod_approvals")
    monkeypatch.setattr(endpoints, "check", lambda *a: None)
    with pytest.raises(core_api_error()) as ei:
        endpoints.submit_for_approval("ToDo", "x")
    assert "ERR_BAD_ARGUMENT" in str(ei.value) and ei.value.http_status_code == 400


def test_ref_rules_are_consistent_with_registry_and_doctype_map() -> None:
    from vita_erp.modules.approvals.domain import ticket_types as tt
    from vita_erp.vita_core.doctype_map import DOCTYPE_MODULE
    from vita_erp.vita_core.settings_defaults import DEFAULTS

    assert set(tt.REF_RULES) == {
        "Vita Purchase Request",
        "Vita Sales Quotation",
        "Vita Leave Request",
        "Vita Exception Request",
    }
    for doctype, rule in tt.REF_RULES.items():
        assert DOCTYPE_MODULE[doctype] == rule.module and rule.module in registry.ALL_MODULES
        assert rule.levels_key in DEFAULTS and rule.pending_status == "Pending Approval"
    assert tt.REF_RULES["Vita Leave Request"].levels_key == "vita_leave_chain"


@pytest.mark.parametrize(
    ("ref", "ok"),
    [
        ("u@x:2026-12-10:2026-12-12", True),
        ("u@x:2026-12-10:2026-12-10", True),
        ("u@x:2026-12-12:2026-12-10", False),
        ("u@x:2026-12-10", False),
        ("u@x:nope:2026-12-10", False),
        (":2026-12-10:2026-12-12", False),
        ("", False),
        ("u@x:2026-01-01:2026-12-31", False),  # quá 62 ngày
    ],
)
def test_parse_trip_ref(ref: str, ok: bool) -> None:
    from vita_erp.modules.approvals.domain import ticket_types as tt

    if ok:
        user, start, end = tt.parse_trip_ref(ref)
        assert user == "u@x" and start <= end
    else:
        with pytest.raises(ApprovalError):
            tt.parse_trip_ref(ref)


# ---------------- S10: ủy quyền ----------------


@pytest.fixture
def deleg(fake_frappe: Any) -> Any:
    from vita_erp.modules.approvals.services import approval_service

    fake_frappe.put("User", "d@x", enabled=1)
    fake_frappe.put("User", "off@x", enabled=0)
    fake_frappe.put("User", "noemp@x", enabled=1)
    fake_frappe.put("User", "Administrator", enabled=1)
    fake_frappe.put("Employee", "E-d", user_id="d@x", status="Active", relieving_date=None)
    fake_frappe.put("Employee", "E-off", user_id="off@x", status="Active", relieving_date=None)
    fake_frappe.put(
        "Employee", "E-adm", user_id="Administrator", status="Active", relieving_date=None
    )
    return approval_service


WINDOW = (datetime(2026, 12, 10), datetime(2026, 12, 20))


def test_create_delegation_writes_row_and_audit(deleg: Any, fake_frappe: Any) -> None:
    name = deleg.create_delegation("me@x", "d@x", *WINDOW, "  đi   công tác ")
    assert fake_frappe.row("Vita Approval Delegation", name)["reason"] == "đi công tác"
    audits = [json.loads(r["content"]) for r in fake_frappe.store["Comment"].values()]
    assert len(audits) == 1 and audits[0]["vita_audit"] == "create_delegation"
    assert audits[0]["actor"] == "tester@x"
    assert audits[0]["detail"]["delegator"] == "me@x" and audits[0]["detail"]["delegate"] == "d@x"
    assert (
        fake_frappe.store["Comment"][next(iter(fake_frappe.store["Comment"]))]["reference_name"]
        == name
    )


@pytest.mark.parametrize(
    ("delegate", "window", "match"),
    [
        ("me@x", WINDOW, "cannot delegate to self"),
        ("nobody@x", WINDOW, "enabled user"),
        ("off@x", WINDOW, "enabled user"),
        ("Administrator", WINDOW, "enabled user"),
        ("noemp@x", WINDOW, "active employee"),
        ("d@x", (datetime(2026, 12, 20), datetime(2026, 12, 10)), "window is empty"),
        ("d@x", (datetime(2026, 1, 1), datetime(2026, 2, 1)), "already over"),
    ],
)
def test_create_delegation_rejects_invalid_delegate_or_window(
    deleg: Any, fake_frappe: Any, delegate: str, window: tuple[datetime, datetime], match: str
) -> None:
    fake_frappe.put("User", "me@x", enabled=1)
    with pytest.raises((ApprovalError, InvalidArgumentError), match=match):
        deleg.create_delegation("me@x", delegate, *window)
    assert not fake_frappe.store.get("Vita Approval Delegation")
    assert not fake_frappe.store.get("Comment")


def test_create_delegation_rejects_inactive_or_relieved_employee(
    deleg: Any, fake_frappe: Any
) -> None:
    fake_frappe.row("Employee", "E-d")["status"] = "Left"
    with pytest.raises(InvalidArgumentError, match="active employee"):
        deleg.create_delegation("me@x", "d@x", *WINDOW)
    fake_frappe.row("Employee", "E-d").update(status="Active", relieving_date=date(2026, 12, 1))
    with pytest.raises(InvalidArgumentError, match="active employee"):
        deleg.create_delegation("me@x", "d@x", *WINDOW)


# ---------------- S5: release/consume không chuyển dòng đã ở trạng thái cuối ----------------


def _row(name: str, status: str | None) -> Any:
    return type("R", (), {"name": name, "status": status})()


def test_release_after_consume_leaves_consumed_untouched(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    for n, st in (("R1", "CONSUMED"), ("R2", "RELEASED")):
        fake_frappe.put("Vita Stock Reservation", n, status=st, reserved_for="SO-1")
    fake_frappe.db.sql_results = [[_row("R1", "CONSUMED"), _row("R2", "RELEASED")]]
    assert rsv.release_reservation("SO-1", "CANCELLED") == 0
    assert fake_frappe.row("Vita Stock Reservation", "R1")["status"] == "CONSUMED"
    assert fake_frappe.row("Vita Stock Reservation", "R2")["status"] == "RELEASED"
    sql, params = fake_frappe.db.sql_calls[0]
    assert sql == " ".join(locking.LOCK_RESERVATIONS_OF_DOC_WITH_STATUS.split())
    assert sql.startswith("select name, status from") and params == ("SO-1",)


def test_consume_after_release_and_mixed_rows(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    for n, st in (("R1", "RELEASED"), ("R2", "RESERVED"), ("R3", "CONSUMED")):
        fake_frappe.put("Vita Stock Reservation", n, status=st)
    rows = [_row("R1", "RELEASED"), _row("R2", "RESERVED"), _row("R3", "CONSUMED")]
    after = [_row("R1", "RELEASED"), _row("R2", "CONSUMED"), _row("R3", "CONSUMED")]
    fake_frappe.db.sql_results = [rows, after]
    assert rsv.consume_reservation("SO-1") == 1
    assert fake_frappe.row("Vita Stock Reservation", "R2")["status"] == "CONSUMED"
    assert fake_frappe.row("Vita Stock Reservation", "R1")["status"] == "RELEASED"
    assert rsv.release_reservation("SO-1", "X") == 0  # R2 giờ đã CONSUMED
    assert fake_frappe.row("Vita Stock Reservation", "R3")["status"] == "CONSUMED"


def test_status_lock_sql_shape() -> None:
    sql = locking.LOCK_RESERVATIONS_OF_DOC_WITH_STATUS
    assert sql == (
        "select name, status from `tabVita Stock Reservation` "
        "where `reserved_for` = %s order by name for update"
    )
    assert locking.LOCK_READ_RESERVED_OF_ITEM.startswith(
        "select name, lot_id, warehouse, qty, reserved_for from `tabVita Stock Reservation`"
    )


# ---------------- S6: đọc hiện tại sau khoá (for_update) ----------------


def _make_row_change_on_lock(fake: Any, doctype: str, name: str, **changes: Any) -> None:
    """Mô phỏng giao dịch khác commit giữa lúc `peek` và lúc ta khoá: bản đọc for_update thấy giá trị mới."""
    real = fake.get_doc

    def get_doc(dt: Any, nm: str | None = None, **kw: Any) -> Any:
        if kw.get("for_update") and dt == doctype and nm == name:
            fake.row(doctype, name).update(changes)
        return real(dt, nm, **kw)

    fake.get_doc = get_doc


def _tender_env(fake: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.modules.tender_moq.services import tender_service as ts

    monkeypatch.setattr(ts, "check", lambda *a, **k: None)
    fake.put("Vita Tender", "T-1", owner="o", department=None, branch=None, won_qty=100,
             amended_delta=0, tolerance_percent=0, called_qty=10)  # fmt: skip
    fake.put("Vita Tender Call Off", "CO-1", owner="o", tender="T-1", qty=4, status="Open",
             department=None, branch=None)  # fmt: skip
    return ts


def test_tender_lock_uses_get_doc_for_update_not_separate_sql(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts = _tender_env(fake_frappe, monkeypatch)
    out = ts.create_call_off("T-1", "5", "2027-01-01")
    assert out["total_after"] == "15"
    assert ("Vita Tender", "T-1", True) in fake_frappe.reads
    assert not [c for c in fake_frappe.db.sql_calls if "for update" in c[0]]
    with pytest.raises(NotFoundError):
        ts._lock_tender("T-404")


def test_cancel_call_off_locks_call_off_then_tender_and_rechecks_status(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts = _tender_env(fake_frappe, monkeypatch)
    out = ts.cancel_call_off("CO-1")
    assert (out["status"], out["called_qty"]) == ("Cancelled", "6")
    assert fake_frappe.reads == [
        ("Vita Tender Call Off", "CO-1", False),  # đọc kiểm quyền
        ("Vita Tender Call Off", "CO-1", True),  # khoá đơn gọi hàng
        ("Vita Tender", "T-1", True),  # rồi khoá thầu (thứ tự cố định)
    ]
    fake_frappe.reads.clear()
    with pytest.raises(
        ValueError, match="call-off is Cancelled"
    ):  # huỷ lần hai: dừng, không đụng thầu
        ts.cancel_call_off("CO-1")
    assert ("Vita Tender", "T-1", True) not in fake_frappe.reads
    assert fake_frappe.row("Vita Tender", "T-1")["called_qty"] == 6


def test_cancel_call_off_sees_concurrent_cancel_after_lock(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts = _tender_env(fake_frappe, monkeypatch)
    _make_row_change_on_lock(fake_frappe, "Vita Tender Call Off", "CO-1", status="Cancelled")
    with pytest.raises(ValueError, match="call-off is Cancelled"):
        ts.cancel_call_off("CO-1")
    assert fake_frappe.row("Vita Tender", "T-1")["called_qty"] == 10  # không trả hạn mức lần nữa


def _leave_env(fake: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.modules.hrm.services import leave_service as ls

    monkeypatch.setattr(ls, "check", lambda *a, **k: None)
    monkeypatch.setattr(ls, "load_settings", lambda: None)
    monkeypatch.setattr(ls, "draws_balance", lambda *_a: True)
    fake.session.user = "boss@x"
    fake.put("Vita Leave Request", "L-1", owner="emp@x", department="D", branch="B",
             employee="E1", leave_type="Phép năm", from_date=date(2026, 12, 14),
             to_date=date(2026, 12, 15), days=2.0, status="Pending Approval")  # fmt: skip
    fake.put("Vita Leave Balance", "LB-1", employee="E1", year=2026, carryover=0.0,
             accrued_ytd=5.0, approved_used=0.0, pending_reserved=2.0)  # fmt: skip
    return ls


def test_decide_leave_locks_request_then_balance_with_for_update(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ls = _leave_env(fake_frappe, monkeypatch)
    assert ls.decide_leave("L-1", "1") == {"name": "L-1", "status": "Approved"}
    assert fake_frappe.reads == [
        ("Vita Leave Request", "L-1", False),
        ("Vita Leave Request", "L-1", True),
        ("Vita Leave Balance", "LB-1", True),
    ]
    assert not [c for c in fake_frappe.db.sql_calls if "for update" in c[0]]
    bal = fake_frappe.row("Vita Leave Balance", "LB-1")
    assert (bal["approved_used"], bal["pending_reserved"]) == (2.0, 0.0)


def test_decide_leave_rechecks_status_after_lock(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ls = _leave_env(fake_frappe, monkeypatch)
    _make_row_change_on_lock(fake_frappe, "Vita Leave Request", "L-1", status="Approved")
    with pytest.raises(ValueError, match="request is Approved"):
        ls.decide_leave("L-1", "1")
    assert (
        fake_frappe.row("Vita Leave Balance", "LB-1")["pending_reserved"] == 2.0
    )  # không chuyển quỹ


def test_finalize_from_approval_locks_and_is_idempotent(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ls = _leave_env(fake_frappe, monkeypatch)
    assert ls.finalize_from_approval("L-404", True) == ""
    _make_row_change_on_lock(fake_frappe, "Vita Leave Request", "L-1", status="Rejected")
    assert ls.finalize_from_approval("L-1", True) == "Rejected"  # đã xử lý ở giao dịch khác
    assert fake_frappe.row("Vita Leave Balance", "LB-1")["approved_used"] == 0.0
    assert ("Vita Leave Request", "L-1", True) in fake_frappe.reads


def test_cancel_leave_locks_request_first_and_balance_for_update(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ls = _leave_env(fake_frappe, monkeypatch)
    assert ls.cancel_leave("L-1")["status"] == "Rejected"
    assert fake_frappe.reads == [
        ("Vita Leave Request", "L-1", False),
        ("Vita Leave Request", "L-1", True),
        ("Vita Leave Balance", "LB-1", True),
    ]
    assert fake_frappe.row("Vita Leave Balance", "LB-1")["pending_reserved"] == 0.0


def test_balance_row_for_update_only_when_lock(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ls = _leave_env(fake_frappe, monkeypatch)
    ls.balance_row("E1", 2026, lock=False, create=False)
    ls.balance_row("E1", 2026, lock=True, create=False)
    assert fake_frappe.reads == [
        ("Vita Leave Balance", "LB-1", False),
        ("Vita Leave Balance", "LB-1", True),
    ]
    assert ls.balance_row("E2", 2026, lock=True, create=False) is None


def test_approval_act_locks_request_for_update(fake_frappe: Any) -> None:
    from vita_erp.modules.approvals.services import approval_service as svc

    for u in ("req@x", "a@x"):
        fake_frappe.put("User", u, enabled=1)
    name = svc.submit("Vita Purchase Request", "PR-1", D(1), "req@x", [["a@x"]], 48)
    fake_frappe.reads.clear()
    svc.act(name, "a@x", True)
    assert fake_frappe.reads == [("Vita Approval Request", name, True)]


# ---------------- S7: báo giá dưới giá vốn fail closed ----------------


@pytest.fixture
def quote(fake_frappe: Any) -> Any:
    from vita_erp.modules.sales.services import quotation_service

    fake_frappe.put("Item", "I-COST", valuation_rate=10)
    fake_frappe.put("Item", "I-ZERO", valuation_rate=0)
    fake_frappe.put("Item", "I-NONE")
    return quotation_service


def _line(**kw: Any) -> list[dict[str, Any]]:
    return [{"item": "I-COST", "qty": 2, "unit_price": 12, **kw}]


def test_quotation_blocks_below_cost_unless_override(quote: Any, fake_frappe: Any) -> None:
    out = quote.create_quotation("C", _line(), False, can_override_price=False)
    assert out["status"] == "Draft" and out["total"] == "24.00"
    with pytest.raises(quote.QuotationError, match="below cost"):
        quote.create_quotation("C", _line(unit_price=9), False, can_override_price=False)
    ok = quote.create_quotation("C", _line(unit_price=9), False, can_override_price=True)
    assert ok["total"] == "18.00"


@pytest.mark.parametrize(
    "line",
    [
        {"qty": 1, "unit_price": 5},  # thiếu mặt hàng
        {"item": "", "qty": 1, "unit_price": 5},
        {"item": "I-ZERO", "qty": 1, "unit_price": 5},  # giá vốn 0
        {"item": "I-NONE", "qty": 1, "unit_price": 5},  # không có giá vốn
        {"item": "I-MISSING", "qty": 1, "unit_price": 5},  # mặt hàng không tồn tại
    ],
)
def test_quotation_missing_item_or_cost_fails_closed(quote: Any, line: dict[str, Any]) -> None:
    with pytest.raises(quote.QuotationError):
        quote.create_quotation("C", [line], False, can_override_price=False)
    assert quote.create_quotation("C", [line], False, can_override_price=True)["status"] == "Draft"


@pytest.mark.parametrize(
    "bad",
    [
        {"item": "I-COST", "qty": "NaN", "unit_price": 12},
        {"item": "I-COST", "qty": 1, "unit_price": "Infinity"},
        {"item": "I-COST", "qty": 1, "unit_price": "-Infinity"},
        {"item": "I-COST", "qty": 1, "unit_price": 12, "tax_rate": "NaN"},
        {"item": "I-COST", "qty": "abc", "unit_price": 12},
        {"item": "I-COST", "qty": None, "unit_price": 12},
        {"item": "I-COST", "unit_price": 12},
        {"item": "I-COST", "qty": 1},
        "not-an-object",
    ],
)
@pytest.mark.parametrize("override", [False, True])
def test_quotation_nan_infinity_and_garbage_are_clean_validation_errors(
    quote: Any, bad: Any, override: bool
) -> None:
    with pytest.raises(quote.QuotationError) as ei:
        quote.create_quotation("C", [bad], False, can_override_price=override)
    assert ei.value.http_status == 400
    with pytest.raises(quote.QuotationError):
        quote.simulate_quotation([bad], False)


def test_quotation_bad_json_and_empty(quote: Any) -> None:
    for raw in ("{not json", "[]", "{}", "[]"):
        with pytest.raises(quote.QuotationError):
            quote.simulate_quotation(raw, False)


def test_quotation_writes_use_ignore_permissions(quote: Any, fake_frappe: Any) -> None:
    """Employee không còn DocPerm ghi: service tự bỏ qua kiểm quyền (đã kiểm ở api)."""
    out = quote.create_quotation("C", _line(), False, can_override_price=False)
    quote.update_quotation(out["name"], _line(unit_price=15), False, can_override_price=False)
    fake_frappe.row("Vita Sales Quotation", out["name"])["status"] = "Pending Approval"
    quote.finalize_approval(out["name"], True)
    kinds = [kind for kind, _ in fake_frappe.write_kw]
    assert kinds == ["insert", "save", "save"]
    assert all(kw == {"ignore_permissions": True} for _, kw in fake_frappe.write_kw)


# ---------------- S11: nhãn giữ chỗ + giữ chỗ idempotent ----------------


@pytest.mark.parametrize(
    "ok", ["SO-1", "SAL-ORD-2026-00001", "a1b2c3d4e5", "u.name+x@mail.vn", "Q:1/2#3", "rel-conc-0"]
)
def test_clean_reserved_for_accepts_document_names(ok: str) -> None:
    from vita_erp.vita_core.attribution import clean_reserved_for

    assert clean_reserved_for(f"  {ok}  ") == ok


@pytest.mark.parametrize(
    "bad", [None, "", "   ", "-SO", "a b", "a\nb", "a;b", "x" * 141, "a'b", "a" * 10 + "\x00", "é"]
)
def test_clean_reserved_for_rejects_bad_labels(bad: Any) -> None:
    from vita_erp.vita_core.attribution import clean_reserved_for

    with pytest.raises(InvalidArgumentError):
        clean_reserved_for(bad)


def test_clean_reserved_for_length_boundary() -> None:
    from vita_erp.vita_core.attribution import MAX_RESERVED_FOR, clean_reserved_for

    assert clean_reserved_for("a" * MAX_RESERVED_FOR) == "a" * 140
    with pytest.raises(InvalidArgumentError):
        clean_reserved_for("a" * (MAX_RESERVED_FOR + 1))


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "0", "abc", "", None, "-0.5"])
def test_parse_qty_rejects_non_positive_or_non_finite(bad: Any) -> None:
    from vita_erp.vita_core.attribution import parse_qty

    with pytest.raises(InvalidArgumentError):
        parse_qty(bad)


def test_parse_qty_accepts_positive_decimals() -> None:
    from vita_erp.vita_core.attribution import parse_qty

    assert parse_qty("2.50") == D("2.50") and parse_qty(3) == D(3)


def _lot(lot_id: str = "B1", qty: int = 5) -> Any:
    return type("R", (), {"lot_id": lot_id, "expiry": None, "qty": D(qty)})()


def _held(reserved_for: str, qty: int, lot_id: str = "B1", warehouse: str = "WH") -> Any:
    return type("R", (), {"lot_id": lot_id, "warehouse": warehouse, "qty": D(qty),
                          "reserved_for": reserved_for})()  # fmt: skip


def test_reserve_is_idempotent_for_same_reserved_for_item_warehouse(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    fake_frappe.db.sql_results = [[], [_lot()], [_held("SO-1", 2)]]
    res = rsv.reserve("ITEM", "WH", D(2), "SO-1")
    assert res.allocations == (("B1", D(2)),) and res.shortage == D(0)
    assert not fake_frappe.store.get("Vita Stock Reservation")  # không ghi dòng thứ hai
    assert len(fake_frappe.db.sql_calls) == 3  # không có lần đọc kiểm bất biến vì không ghi


def test_reserve_same_label_other_warehouse_or_item_is_a_new_reservation(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    other_wh = _held("SO-1", 2, warehouse="WH2")
    fake_frappe.db.sql_results = [
        [],
        [_lot()],
        [other_wh],
        [],
        [_lot()],
        [_held("SO-1", 2), other_wh],
    ]
    res = rsv.reserve("ITEM", "WH", D(2), "SO-1")
    assert res.allocations == (("B1", D(2)),)
    (row,) = fake_frappe.store["Vita Stock Reservation"].values()
    assert (row["reserved_for"], row["warehouse"], row["status"]) == ("SO-1", "WH", "RESERVED")


def test_reserve_other_label_does_not_dedupe(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    fake_frappe.db.sql_results = [[], [_lot()], [_held("SO-1", 2)], [], [_lot()],
                                  [_held("SO-1", 2), _held("SO-2", 1)]]  # fmt: skip
    rsv.reserve("ITEM", "WH", D(1), "SO-2")
    assert len(fake_frappe.store["Vita Stock Reservation"]) == 1


def test_reserve_same_label_different_qty_is_a_conflict(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    fake_frappe.db.sql_results = [[], [_lot()], [_held("SO-1", 2)]]
    with pytest.raises(ReservationConflictError) as ei:
        rsv.reserve("ITEM", "WH", D(3), "SO-1")
    assert (ei.value.code, ei.value.http_status) == ("ERR_RESERVATION_CONFLICT", 409)
    assert not fake_frappe.store.get("Vita Stock Reservation")


def test_reserve_rejects_bad_label_before_touching_db(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    for bad in ("", "a b", "x" * 200):
        with pytest.raises(InvalidArgumentError):
            rsv.reserve("ITEM", "WH", D(1), bad)
    assert fake_frappe.db.sql_calls == []


def test_existing_reserved_counts_only_reserved_rows_of_triple(fake_frappe: Any) -> None:
    from vita_erp.modules.inventory.services import reservation_service as rsv

    def put(n: str, **kw: Any) -> None:
        base = {
            "reserved_for": "SO-1",
            "item": "I",
            "warehouse": "W",
            "status": "RESERVED",
            "qty": 2,
        }
        fake_frappe.put("Vita Stock Reservation", n, **{**base, **kw})

    put("R1")
    put("R2", qty=3)
    put("R3", status="RELEASED")
    put("R4", warehouse="W2")
    put("R5", reserved_for="SO-2")
    assert rsv.existing_reserved("SO-1", "I", "W") == D(5)
    assert rsv.existing_reserved("SO-9", "I", "W") == D(0)


def test_port_skips_shortage_simulation_for_already_reserved_line(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.inventory.services import reservation_port as port
    from vita_erp.modules.inventory.services import reservation_service as rsv
    from vita_erp.vita_core.contracts import StockRequest

    fake_frappe.put("Vita Stock Reservation", "R1", reserved_for="SO-1", item="I", warehouse="W",
                    status="RESERVED", qty=2)  # fmt: skip
    simulated: list[Any] = []
    reserved: list[Any] = []

    def sim(*a: Any) -> Any:
        simulated.append(a)
        return SimpleNamespace(shortage=D(9))

    monkeypatch.setattr(rsv, "simulate", sim)
    monkeypatch.setattr(
        rsv, "reserve", lambda *a: reserved.append(a) or SimpleNamespace(shortage=D(0))
    )
    port.FrappeStockReservation().reserve("SO-1", [StockRequest("I", "W", D(2))])
    assert simulated == [] and len(reserved) == 1
    with pytest.raises(errors.InsufficientStockError):  # dòng chưa giữ vẫn được mô phỏng như cũ
        port.FrappeStockReservation().reserve("SO-2", [StockRequest("I", "W", D(2))])


def test_tender_reserve_stock_is_idempotent_with_explicit_label(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.tender_moq.services import stock_service as ss

    fake_frappe.session.user = "u@x"
    monkeypatch.setattr(ss, "check", lambda *a, **k: None)
    monkeypatch.setattr(ss, "_custom_cols", lambda: "NULL as co_status")
    fake_frappe.db.sql_results = [[], [], [_held("TD-1", 4, "B9", "W9")]]
    out = ss.reserve_stock("ITEM", "4", "2027-01-01", {"reserved_for": "TD-1"})
    assert out["existing"] is True and out["reserved_qty"] == "4"
    assert out["allocations"] == [{"batch": "B9", "warehouse": "W9", "qty": "4"}]
    assert not fake_frappe.store.get("Vita Stock Reservation")
    fake_frappe.db.sql_results = [[], [], [_held("TD-1", 4, "B9", "W9")]]
    with pytest.raises(ReservationConflictError):
        ss.reserve_stock("ITEM", "5", "2027-01-01", {"reserved_for": "TD-1"})


def test_tender_reserve_stock_validates_label_and_defaults_to_session_user(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.tender_moq.services import stock_service as ss

    fake_frappe.session.user = "u.name@x.vn"
    monkeypatch.setattr(ss, "check", lambda *a, **k: None)
    monkeypatch.setattr(ss, "_custom_cols", lambda: "NULL as co_status")
    for bad in ("a b", "x" * 200, "bad\nlabel"):
        with pytest.raises(InvalidArgumentError):
            ss.reserve_stock("ITEM", "1", "2027-01-01", {"reserved_for": bad})
    assert fake_frappe.db.sql_calls == []
    # không nhãn: mặc định người gọi, KHÔNG dedupe (một người giữ nhiều lần cho nhiều thầu)
    fake_frappe.db.sql_results = [[], [], [_held("u.name@x.vn", 4, "B9", "W9")], [], [], []]
    out = ss.reserve_stock("ITEM", "1", "2027-01-01", write=False)
    assert out["simulated"] is True and "existing" not in out


# ---------------- F4: after_install seed + hooks ----------------


def test_modules_to_seed_excludes_core_and_existing() -> None:
    from vita_erp.setup.install import modules_to_seed

    assert modules_to_seed(set()) == [m for m in registry.ALL_MODULES if m != "mod_core"]
    assert len(modules_to_seed(set())) == 21  # 9 lõi + 12 parity
    assert modules_to_seed({"mod_hrm", "mod_sales"}) == [
        m for m in registry.ALL_MODULES if m not in {"mod_core", "mod_hrm", "mod_sales"}
    ]
    assert modules_to_seed(set(registry.ALL_MODULES)) == []
    order = modules_to_seed(set())
    for module, deps in registry.HARD_DEPS.items():
        assert all(order.index(d) < order.index(module) for d in deps)  # phụ thuộc cứng chèn trước


def test_seed_module_configs_is_idempotent_and_keeps_admin_choices(fake_frappe: Any) -> None:
    from vita_erp.setup.install import seed_module_configs
    from vita_erp.vita_core import frappe_api

    fake_frappe.put("Vita Module Config", "mod_hrm", module_id="mod_hrm", enabled=0)
    assert seed_module_configs() == 20
    rows = {r["module_id"]: r["enabled"] for r in fake_frappe.store["Vita Module Config"].values()}
    assert set(rows) == {m for m in registry.ALL_MODULES if m != "mod_core"}
    assert rows.pop("mod_hrm") == 0  # không ghi đè lựa chọn của quản trị viên
    from vita_erp.vita_core.parity_registry import PARITY_MODULES

    off = {m.module_key for m in PARITY_MODULES if not m.default_enabled}
    assert {k for k, v in rows.items() if v == 0} == off  # 4 module parity cần khoá/webhook: tắt
    assert all(v == 1 for k, v in rows.items() if k not in off)
    assert (
        fake_frappe.cache().get_value("vita_module_flags")["mod_sales"] is True
    )  # đã làm ấm cache
    assert seed_module_configs() == 0  # chạy lại không tạo thêm
    assert len(fake_frappe.store["Vita Module Config"]) == 21
    assert frappe_api.requested_modules()["mod_tender_moq"] is True


def test_hooks_after_install_required_apps_and_no_dead_routes() -> None:
    from vita_erp import hooks

    assert hooks.after_install == [
        "vita_erp.setup.custom_fields.ensure_custom_fields",
        "vita_erp.setup.install.seed_module_configs",
    ]
    assert hooks.required_apps == ["frappe", "erpnext"]
    assert all("api/" not in r["from_route"] for r in hooks.website_route_rules)


def test_after_install_function_paths_resolve() -> None:
    import importlib

    from vita_erp import hooks

    for path in hooks.after_install:
        mod, _, fn = path.rpartition(".")
        assert callable(getattr(importlib.import_module(mod), fn))


# ---------------- F1: phiên bản gói + F5: www ----------------


def test_package_has_docstring_and_version_for_flit() -> None:
    import tomllib
    from pathlib import Path

    import vita_erp

    assert vita_erp.__doc__ and vita_erp.__version__ == "0.0.1"
    pyproject = Path(vita_erp.__file__).resolve().parents[1] / "pyproject.toml"
    assert "version" in tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["dynamic"]


def test_json_for_script_closes_no_tag_and_keeps_valid_json(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib
    import sys

    fake_frappe.as_json = lambda d: json.dumps(d)
    try:
        vita = importlib.import_module("vita_erp.www.vita")
        out = vita._json_for_script({"user": "</script><script>alert(1)</script>"})
    finally:
        sys.modules.pop("vita_erp.www.vita", None)
    assert "</" not in out and "<\\/script>" in out
    assert json.loads(out) == {"user": "</script><script>alert(1)</script>"}  # JSON vẫn đọc đúng
