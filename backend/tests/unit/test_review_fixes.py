from __future__ import annotations

from datetime import date
from decimal import Context
from decimal import Decimal as D

import pytest
from vita_erp.modules.approvals.domain.engine import Flow, Level, decide
from vita_erp.modules.inventory.domain.fefo import Lot, reserve_fefo
from vita_erp.vita_core.errors import ApprovalError
from vita_erp.vita_core.money import largest_remainder


def test_quorum_unreachable_when_requester_in_approvers():
    with pytest.raises(ApprovalError):
        Flow("r", (Level(frozenset({"r", "a"}), 2),))


def test_four_eyes_across_levels():
    f = Flow("r", (Level(frozenset({"a"})), Level(frozenset({"a", "b"}))))
    f = decide(f, "a", True)
    with pytest.raises(ApprovalError):
        decide(f, "a", True)


def test_money_rejects_bad_totals_and_huge_values_conserve():
    with pytest.raises(ValueError):
        largest_remainder(D("100.005"), [D(1)], 2)
    with pytest.raises(ValueError):
        largest_remainder(D("NaN"), [D(1)], 2)
    assert (
        sum(
            int(x.scaleb(2, context=Context(prec=60)))
            for x in largest_remainder(D("1e30"), [D(1)] * 3, 2)
        )
        == 10**32
    )


def test_fefo_rejects_duplicate_lot_ids():
    with pytest.raises(ValueError):
        reserve_fefo([Lot("x", date(2030, 1, 1), D(1)), Lot("x", date(2030, 1, 2), D(1))], D(1))


def test_frozen_dataclasses():
    import dataclasses

    from vita_erp.modules.inventory.domain.fefo import Reservation
    from vita_erp.vita_core.rbac import Decision, Grant, Record, Scope, User

    objs = [
        Level(frozenset({"a"})),
        Flow("r", (Level(frozenset({"a"})),)),
        Lot("x", date(2030, 1, 1), D(1)),
        Reservation((), D(0)),
        Grant("m", "read", frozenset({Scope.OWN_ONLY})),
        User("u", frozenset()),
        Record("u"),
        Decision(True, "OK"),
    ]
    for o in objs:
        with pytest.raises(dataclasses.FrozenInstanceError):
            o.zzz = 1  # type: ignore[attr-defined]


def test_fefo_exact_fill_and_zero_lots():
    lots = [Lot("L1", date(2030, 1, 1), D(30)), Lot("L2", date(2030, 2, 1), D(50))]
    assert reserve_fefo(lots, D(30)).allocations == (("L1", D(30)),)
    zero = [Lot("Z", date(2029, 1, 1), D(0)), Lot("L", date(2030, 1, 1), D(5))]
    assert reserve_fefo(zero, D(3)).allocations == (("L", D(3)),)
    inel = [Lot("I", date(2029, 1, 1), D(9), eligible=False)]
    assert reserve_fefo(inel, D(3)).shortage == D(3)


def test_parallel_one_user_one_level():
    from vita_erp.modules.approvals.domain.engine import Mode, Status

    f = Flow("r", (Level(frozenset({"a", "b"})), Level(frozenset({"a", "c"}))), Mode.PARALLEL)
    f = decide(f, "a", True)
    assert f.status is Status.PENDING and sum(len(s) for s in f.approvals) == 1


def test_money_defaults_and_signs():
    from vita_erp.vita_core.money import quantize

    assert quantize(D("2.345")) == D("2.35")
    assert quantize(D("2.5"), 0) == D("3")
    assert largest_remainder(D("0"), [D(1), D(1)]) == [D("0.00"), D("0.00")]
    out = largest_remainder(D("-0.01"), [D(1), D(1)])
    assert out == [D("-0.01"), D("0.00")] and out[0].is_signed()
    assert largest_remainder(D("0.02"), [D(1), D(0)]) == [D("0.02"), D("0.00")]


def test_unknown_module_denied():
    from vita_erp.vita_core.errors import ModuleDisabledError
    from vita_erp.vita_core.rbac import Grant, Record, Scope, User
    from vita_erp.vita_core.rbac import decide as rd
    from vita_erp.vita_core.registry import require_enabled

    with pytest.raises(ModuleDisabledError):
        require_enabled({"mod_nope": True}, "mod_nope")
    m = {"p": (Grant("mod_nope", "read", frozenset({Scope.COMPANY_ALL})),)}
    assert not rd(User("u", frozenset({"p"})), m, {"mod_nope": True}, "mod_nope", "read").allowed
    m2 = {"p": (Grant("mod_sales", "read", frozenset({Scope.COMPANY_ALL})),)}
    assert rd(
        User("u", frozenset({"p"})), m2, {"mod_sales": True}, "mod_sales", "read", Record("x")
    ).allowed
