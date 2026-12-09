from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.approvals.domain.engine import Flow, Level, Mode, Status, decide
from vita_erp.modules.inventory.domain.fefo import Lot, reserve_fefo
from vita_erp.vita_core.errors import ApprovalError
from vita_erp.vita_core.money import largest_remainder
from vita_erp.vita_core.rbac import Grant, Record, Scope, User
from vita_erp.vita_core.rbac import decide as rbac_decide
from vita_erp.vita_core.registry import ALL_MODULES, effective_state

money = st.decimals(min_value=D("0"), max_value=D("1e9"), places=2, allow_nan=False)
weights = st.lists(
    st.decimals(min_value=D("0"), max_value=D("1000"), places=2), min_size=1, max_size=12
).filter(lambda w: sum(w) > 0)


@settings(max_examples=300, deadline=None)
@given(total=money, w=weights)
def test_landed_cost_conservation(total: D, w: list[D]) -> None:
    out = largest_remainder(total, w, 2)
    assert sum(out) == total and all(x >= 0 for x in out)


@settings(max_examples=300, deadline=None)
@given(
    stock=st.lists(st.tuples(st.integers(0, 400), st.integers(0, 3000), st.booleans()), max_size=8),
    req=st.integers(0, 2000),
)
def test_fefo_never_oversells(stock: list[tuple[int, int, bool]], req: int) -> None:
    base = date(2027, 1, 1)
    lots = [Lot(f"L{i}", base + timedelta(days=d), D(q), e) for i, (q, d, e) in enumerate(stock)]
    r = reserve_fefo(lots, D(req))
    eligible_total = sum((lot.available for lot in lots if lot.eligible), D(0))
    got = sum((q for _, q in r.allocations), D(0))
    assert got <= eligible_total and got + r.shortage == D(req)
    by_id = {lot.lot_id: lot for lot in lots}
    assert all(by_id[i].eligible and q <= by_id[i].available for i, q in r.allocations)
    expiries = [by_id[i].expiry for i, _ in r.allocations]
    assert expiries == sorted(expiries)


@settings(max_examples=200, deadline=None)
@given(req=st.dictionaries(st.sampled_from(ALL_MODULES), st.booleans()))
def test_effective_state_closure(req: dict[str, bool]) -> None:
    eff = effective_state(req)
    assert eff["mod_core"]
    for m in ("mod_retail", "mod_tender_moq"):
        assert not eff[m] or eff["mod_inventory"]
    assert all(not eff[m] or req.get(m, False) for m in ALL_MODULES if m != "mod_core")


USERS = ["r", "a", "b", "c", "d"]


@settings(max_examples=300, deadline=None)
@given(
    mode=st.sampled_from(list(Mode)),
    quorums=st.tuples(st.integers(1, 2), st.integers(1, 2)),
    steps=st.lists(st.tuples(st.sampled_from(USERS), st.booleans()), max_size=14),
)
def test_approval_safety(
    mode: Mode, quorums: tuple[int, int], steps: list[tuple[str, bool]]
) -> None:
    levels = (Level(frozenset({"a", "b"}), quorums[0]), Level(frozenset({"c", "d"}), quorums[1]))
    flow = Flow("r", levels, mode)
    for user, ok in steps:
        try:
            flow = decide(flow, user, ok)
        except ApprovalError:
            continue
    assert all("r" not in s for s in flow.approvals)
    if flow.status is Status.APPROVED:
        assert all(len(flow.approvals[i]) >= levels[i].quorum for i in range(2))
    if mode is Mode.SEQUENTIAL and flow.approvals[1]:
        assert len(flow.approvals[0]) >= levels[0].quorum


@settings(max_examples=300, deadline=None)
@given(
    enabled=st.booleans(),
    scopes=st.sets(st.sampled_from(list(Scope)), max_size=5),
    action=st.sampled_from(["read", "write", "approve"]),
    owner=st.sampled_from(["u", "x"]),
    dept=st.sampled_from(["kd", "ke", None]),
    queue=st.booleans(),
)
def test_rbac_fuzz_no_bypass(
    enabled: bool, scopes: set[Scope], action: str, owner: str, dept: str | None, queue: bool
) -> None:
    matrix = {"p": (Grant("mod_sales", action, frozenset(scopes)),)}
    user = User("u", frozenset({"p"}), departments=frozenset({"kd"}))
    rec = Record(owner, dept, None, frozenset({"u"}) if queue else frozenset())
    d = rbac_decide(user, matrix, {"mod_sales": enabled}, "mod_sales", action, rec)
    if not enabled or not scopes:
        assert not d.allowed
    if action == "approve" and owner == "u":
        assert not d.allowed
    if d.allowed:
        ok = (
            Scope.COMPANY_ALL in scopes
            or (Scope.OWN_ONLY in scopes and owner == "u")
            or (Scope.DEPARTMENT in scopes and dept == "kd")
            or (Scope.APPROVER_QUEUE in scopes and queue)
        )
        assert ok
