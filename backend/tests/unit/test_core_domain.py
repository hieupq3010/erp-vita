from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from vita_erp.modules.approvals.domain.engine import Flow, Level, Mode, Status, decide
from vita_erp.modules.inventory.domain.fefo import Lot, reserve_fefo
from vita_erp.vita_core.errors import (
    ApprovalError,
    InvariantViolation,
    ModuleDisabledError,
    VitaError,
)
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import largest_remainder, quantize
from vita_erp.vita_core.rbac import Grant, Record, Scope, User
from vita_erp.vita_core.rbac import decide as rbac_decide
from vita_erp.vita_core.registry import effective_state, require_enabled, validate_toggle


# ---------- money ----------
def test_largest_remainder_tc_d3():
    assert largest_remainder(D("10000000"), [D(1), D(1), D(1)], places=0) == [
        D("3333334"), D("3333333"), D("3333333"),
    ]  # fmt: skip


def test_largest_remainder_weighted_and_negative():
    out = largest_remainder(D("100.00"), [D(1), D(2)], places=2)
    assert out == [D("33.33"), D("66.67")]
    assert largest_remainder(D("-10.00"), [D(1), D(1), D(1)]) == [
        D("-3.34"),
        D("-3.33"),
        D("-3.33"),
    ]


def test_largest_remainder_rejects_bad_input():
    with pytest.raises(ValueError):
        largest_remainder(D(1), [])
    with pytest.raises(ValueError):
        largest_remainder(D(1), [D(0), D(0)])
    with pytest.raises(ValueError):
        largest_remainder(D(1), [D(-1), D(2)])
    with pytest.raises(TypeError):
        quantize(1.5)  # type: ignore[arg-type]


def test_invariant_raises_with_code():
    with pytest.raises(InvariantViolation) as e:
        assert_invariant(False, "x", correlation_id="cid")
    assert e.value.code == "ERR_INVARIANT" and e.value.correlation_id == "cid"


# ---------- registry ----------
def test_core_always_on_and_default_off():
    st = effective_state({})
    assert st["mod_core"] is True and not any(v for k, v in st.items() if k != "mod_core")


def test_hard_dependency_cascade():
    st = effective_state({"mod_retail": True, "mod_inventory": False})
    assert st["mod_retail"] is False
    st = effective_state({"mod_retail": True, "mod_inventory": True})
    assert st["mod_retail"] is True


def test_toggle_validation():
    with pytest.raises(VitaError):
        validate_toggle({}, "mod_core", False)
    with pytest.raises(VitaError):
        validate_toggle({}, "mod_retail", True)  # thiếu inventory
    with pytest.raises(VitaError):
        validate_toggle({"mod_inventory": True, "mod_retail": True}, "mod_inventory", False)
    with pytest.raises(VitaError):
        validate_toggle({}, "mod_nope", True)
    validate_toggle({"mod_inventory": True}, "mod_retail", True)
    validate_toggle({"mod_approvals": True}, "mod_approvals", False)  # tắt mềm: ok


def test_require_enabled_403():
    with pytest.raises(ModuleDisabledError) as e:
        require_enabled({}, "mod_sales")
    assert e.value.http_status == 403 and e.value.code == "ERR_MODULE_DISABLED"
    require_enabled({"mod_sales": True}, "mod_sales")


# ---------- rbac ----------
MATRIX = {
    "sales_rep": (
        Grant("mod_sales", "read", frozenset({Scope.OWN_ONLY})),
        Grant("mod_sales", "create", frozenset({Scope.OWN_ONLY})),
    ),
    "sales_mgr": (
        Grant("mod_sales", "read", frozenset({Scope.DEPARTMENT})),
        Grant("mod_sales", "approve", frozenset({Scope.APPROVER_QUEUE})),
    ),
    "ceo": (Grant("mod_sales", "read", frozenset({Scope.COMPANY_ALL})),),
}
ON = {"mod_sales": True}


def test_rbac_scopes():
    rep = User("u1", frozenset({"sales_rep"}))
    assert rbac_decide(rep, MATRIX, ON, "mod_sales", "read", Record(owner="u1")).allowed
    d = rbac_decide(rep, MATRIX, ON, "mod_sales", "read", Record(owner="u2"))
    assert (d.allowed, d.reason) == (False, "OUT_OF_SCOPE")
    assert (
        rbac_decide(rep, MATRIX, ON, "mod_sales", "delete", Record(owner="u1")).reason
        == "NO_PERMISSION"
    )
    assert rbac_decide(rep, MATRIX, ON, "mod_sales", "create").allowed


def test_rbac_module_off_denies_everything():
    ceo = User("c", frozenset({"ceo"}))
    d = rbac_decide(ceo, MATRIX, {}, "mod_sales", "read", Record(owner="x"))
    assert (d.allowed, d.reason) == (False, "ERR_MODULE_DISABLED")


def test_rbac_department_queue_and_self_approval():
    mgr = User("m", frozenset({"sales_mgr"}), departments=frozenset({"kd"}))
    assert rbac_decide(
        mgr, MATRIX, ON, "mod_sales", "read", Record(owner="x", department="kd")
    ).allowed
    assert not rbac_decide(
        mgr, MATRIX, ON, "mod_sales", "read", Record(owner="x", department="ke")
    ).allowed
    assert rbac_decide(
        mgr,
        MATRIX,
        ON,
        "mod_sales",
        "approve",
        Record(owner="x", pending_approvers=frozenset({"m"})),
    ).allowed
    own = Record(owner="m", pending_approvers=frozenset({"m"}))
    assert rbac_decide(mgr, MATRIX, ON, "mod_sales", "approve", own).reason == "SELF_APPROVAL"
    assert not rbac_decide(mgr, MATRIX, ON, "mod_sales", "approve", Record(owner="x")).allowed


def test_rbac_branch_scope_and_union_of_positions():
    m = {"wh": (Grant("mod_sales", "read", frozenset({Scope.BRANCH_WAREHOUSE})),)}
    u = User("w", frozenset({"wh", "unknown"}), branches=frozenset({"HN"}))
    assert rbac_decide(u, m, ON, "mod_sales", "read", Record(owner="x", branch="HN")).allowed
    assert not rbac_decide(u, m, ON, "mod_sales", "read", Record(owner="x", branch="HCM")).allowed
    assert not rbac_decide(u, m, ON, "mod_sales", "read", Record(owner="x")).allowed


# ---------- approvals ----------
def _flow(mode: Mode = Mode.SEQUENTIAL) -> Flow:
    return Flow("req", (Level(frozenset({"a", "b"}), 2), Level(frozenset({"c"}))), mode)


def test_sequential_order_and_quorum():
    f = _flow()
    with pytest.raises(ApprovalError):
        decide(f, "c", True)  # cấp 2 chưa tới lượt
    f = decide(f, "a", True)
    assert f.current == 0
    f = decide(f, "b", True)
    assert f.current == 1 and f.status is Status.PENDING
    f = decide(f, "c", True)
    assert f.status is Status.APPROVED
    with pytest.raises(ApprovalError):
        decide(f, "a", True)  # đã kết thúc


def test_requester_never_approves_and_reject_terminal():
    f = Flow("a", (Level(frozenset({"a", "b"})),))
    with pytest.raises(ApprovalError):
        decide(f, "a", True)
    assert decide(f, "b", False).status is Status.REJECTED


def test_parallel_needs_all_levels():
    f = _flow(Mode.PARALLEL)
    f = decide(decide(f, "c", True), "a", True)
    assert f.status is Status.PENDING
    assert decide(f, "b", True).status is Status.APPROVED


def test_level_validation():
    with pytest.raises(ApprovalError):
        Level(frozenset({"a"}), 2)
    with pytest.raises(ApprovalError):
        Flow("r", ())


# ---------- fefo ----------
def test_tc_a4_fefo_order():
    lots = [
        Lot("A", date(2027, 6, 1), D(100), eligible=False),
        Lot("C", date(2028, 12, 1), D(50)),
        Lot("B", date(2028, 2, 1), D(30)),
    ]
    r = reserve_fefo(lots, D(45))
    assert r.allocations == (("B", D(30)), ("C", D(15))) and r.shortage == 0


def test_fefo_shortage_and_zero():
    r = reserve_fefo([Lot("L2", date(2028, 1, 1), D(40))], D(50))
    assert r.allocations == (("L2", D(40)),) and r.shortage == D(10)
    assert reserve_fefo([], D(0)).allocations == ()
    with pytest.raises(ValueError):
        reserve_fefo([], D(-1))
