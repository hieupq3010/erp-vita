"""Ma trận toggle (closure) + RBAC (deny-by-default, vị trí thấp không vượt cao, tự duyệt) cho 12 module parity."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from vita_erp.vita_core import parity_registry as pr
from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import ModuleDisabledError

CORE = ("mod_accounting", "mod_inventory", "mod_hrm", "mod_tender_moq")
ALL_KEYS = (*pr.PARITY_KEYS, *CORE)
SC = list(rbac.Scope)
FIXTURE_OK = [HealthCheck.function_scoped_fixture]

flags = st.fixed_dictionaries({k: st.booleans() for k in ALL_KEYS})


def _core_eff(req: Mapping[str, bool]) -> dict[str, bool]:
    return registry.effective_state({k: req[k] for k in CORE})


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> None:
    """rbac.effective_state lõi chưa biết module parity (chờ wire): nối tạm để kiểm ma trận."""

    def merged(requested: Mapping[str, bool]) -> dict[str, bool]:
        core = registry.effective_state(requested)
        return {**core, **pr.effective_state(requested, core)}

    monkeypatch.setattr(rbac, "effective_state", merged)


@settings(max_examples=300, deadline=None)
@given(req=flags)
def test_toggle_closure_all_combinations(req: dict[str, bool]) -> None:
    core = _core_eff(req)
    eff = pr.effective_state(req, core)
    for m in pr.PARITY_MODULES:
        if eff[m.module_key]:
            assert req[m.module_key]
            assert all(core.get(d, eff.get(d, False)) for d in m.depends_on)
            pr.require_enabled(req, core, m.module_key)
        else:
            with pytest.raises(ModuleDisabledError):
                pr.require_enabled(req, core, m.module_key)


@settings(max_examples=200, deadline=None)
@given(req=flags, mod=st.sampled_from(pr.PARITY_KEYS))
def test_cascade_disable_keeps_closure(req: dict[str, bool], mod: str) -> None:
    out = pr.cascade_disable({k: req[k] for k in pr.PARITY_KEYS}, mod)
    eff = pr.effective_state(out, _core_eff(req))
    assert not eff[mod]
    assert all(not (eff[x] and mod in pr.PARITY_HARD_DEPS.get(x, ())) for x in pr.PARITY_KEYS)


def test_core_dependency_off_disables_module() -> None:
    """Mọi module có dep lõi: lõi tắt => module tắt, bất kể requested."""
    for m in pr.PARITY_MODULES:
        for d in m.depends_on:
            req = dict.fromkeys(ALL_KEYS, True)
            core = {**_core_eff(req), d: False}
            assert not pr.effective_state(req, core)[m.module_key]


def _user(pos: set[str], uid: str = "u1") -> rbac.User:
    return rbac.User(uid, frozenset(pos), frozenset({"D1"}), frozenset({"B1"}))


def _matrix(
    low: Mapping[str, set[rbac.Scope]], extra: Mapping[str, set[rbac.Scope]], module: str
) -> rbac.Matrix:
    """low ⊆ high: high có mọi quyền của low (scope ⊇) cộng thêm."""
    low_g = tuple(rbac.Grant(module, a, frozenset(s)) for a, s in low.items() if s)
    high_g = tuple(
        rbac.Grant(module, a, frozenset(low.get(a, set()) | extra.get(a, set())))
        for a in pr.PARITY_ACTIONS
        if low.get(a) or extra.get(a)
    )
    return {"low": low_g, "high": high_g}


grants = st.dictionaries(
    st.sampled_from(pr.PARITY_ACTIONS), st.sets(st.sampled_from(SC)), max_size=8
)
records = st.one_of(
    st.none(),
    st.builds(
        rbac.Record,
        owner=st.sampled_from(["u1", "u2"]),
        department=st.sampled_from([None, "D1", "D2"]),
        branch=st.sampled_from([None, "B1", "B2"]),
        pending_approvers=st.frozensets(st.sampled_from(["u1", "u2", "u3"])),
    ),
)


@pytest.mark.usefixtures("wired")
@settings(max_examples=250, deadline=None, suppress_health_check=FIXTURE_OK)
@given(mod=st.sampled_from(pr.PARITY_KEYS), low=grants, extra=grants,
       action=st.sampled_from(pr.PARITY_ACTIONS), rec=records)  # fmt: skip
def test_low_position_never_exceeds_high(
    mod: str,
    low: dict[str, set[rbac.Scope]],
    extra: dict[str, set[rbac.Scope]],
    action: str,
    rec: rbac.Record | None,
) -> None:
    on = dict.fromkeys(ALL_KEYS, True)
    matrix = _matrix(low, extra, mod)
    d_low = rbac.decide(_user({"low"}), matrix, on, mod, action, rec)
    d_high = rbac.decide(_user({"high"}), matrix, on, mod, action, rec)
    assert not d_low.allowed or d_high.allowed


@pytest.mark.usefixtures("wired")
@pytest.mark.parametrize("mod", pr.PARITY_KEYS)
def test_deny_by_default_and_module_off(mod: str) -> None:
    on = dict.fromkeys(ALL_KEYS, True)
    for action in pr.PARITY_ACTIONS:
        d = rbac.decide(_user(set()), {}, on, mod, action)
        assert (d.allowed, d.reason) == (False, "NO_PERMISSION")
        d = rbac.decide(_user({"p"}), {"p": ()}, on, mod, action, rbac.Record("u1"))
        assert not d.allowed
    full: rbac.Matrix = {"p": tuple(rbac.Grant(mod, a, frozenset(SC)) for a in pr.PARITY_ACTIONS)}
    assert rbac.decide(_user({"p"}), full, on, mod, "read").allowed
    off = {**on, mod: False}
    assert rbac.decide(_user({"p"}), full, off, mod, "read").reason == "ERR_MODULE_DISABLED"


@pytest.mark.usefixtures("wired")
def test_core_dep_off_denies_even_with_full_grant() -> None:
    on = dict.fromkeys(ALL_KEYS, True)
    for m in pr.PARITY_MODULES:
        for dep in m.depends_on:
            fm: rbac.Matrix = {"p": (rbac.Grant(m.module_key, "read", frozenset(SC)),)}
            d = rbac.decide(_user({"p"}), fm, {**on, dep: False}, m.module_key, "read")
            assert d.reason == "ERR_MODULE_DISABLED"


@pytest.mark.usefixtures("wired")
@settings(max_examples=150, deadline=None, suppress_health_check=FIXTURE_OK)
@given(mod=st.sampled_from(pr.PARITY_KEYS), scopes=st.sets(st.sampled_from(SC), min_size=1),
       dept=st.sampled_from([None, "D1"]), branch=st.sampled_from([None, "B1"]))  # fmt: skip
def test_creator_cannot_approve_own_record(
    mod: str, scopes: set[rbac.Scope], dept: str | None, branch: str | None
) -> None:
    on = dict.fromkeys(ALL_KEYS, True)
    m: rbac.Matrix = {"p": (rbac.Grant(mod, "approve", frozenset(scopes)),)}
    rec = rbac.Record("u1", dept, branch, frozenset({"u1"}))
    d = rbac.decide(_user({"p"}, "u1"), m, on, mod, "approve", rec)
    assert (d.allowed, d.reason) == (False, "SELF_APPROVAL")


@pytest.mark.usefixtures("wired")
@settings(max_examples=150, deadline=None, suppress_health_check=FIXTURE_OK)
@given(mod=st.sampled_from(pr.PARITY_KEYS), rec=records)
def test_no_cross_scope_read(mod: str, rec: rbac.Record | None) -> None:
    """OWN_ONLY chỉ đọc bản ghi của mình; không đọc chéo."""
    on = dict.fromkeys(ALL_KEYS, True)
    m: rbac.Matrix = {"p": (rbac.Grant(mod, "read", frozenset({rbac.Scope.OWN_ONLY})),)}
    d: Any = rbac.decide(_user({"p"}, "u1"), m, on, mod, "read", rec)
    if rec is not None and rec.owner != "u1":
        assert not d.allowed
    else:
        assert d.allowed
