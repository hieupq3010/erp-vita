from __future__ import annotations

import itertools
import sys
from pathlib import Path

import z3

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "formal"))
import z3_verify
from vita_erp.vita_core.rbac import Grant, Record, Scope, User
from vita_erp.vita_core.rbac import decide as rbac_decide


def test_all_z3_proofs_hold():
    results = z3_verify.run_all()
    failed = [n for n, ok in results if not ok]
    assert not failed, failed


def test_z3_rbac_model_matches_python_implementation():
    """Mô hình Z3 phải trùng hành vi `rbac.decide` trên toàn bộ tổ hợp boolean."""
    v, allowed, _, _ = z3_verify.rbac_model()
    order = list(Scope)
    checked = 0
    for gs in itertools.product([False, True], repeat=5):
        granted = frozenset(s for s, g in zip(order, gs, strict=True) if g)
        for enabled, rec_present, is_approve, is_owner, m_dept, m_queue in itertools.product(
            [False, True], repeat=6
        ):
            action = "approve" if is_approve else "read"
            matrix = {"p": (Grant("mod_sales", action, granted),)}
            user = User("u", frozenset({"p"}), departments=frozenset({"kd"}))
            rec = (
                Record(
                    owner="u" if is_owner else "x",
                    department="kd" if m_dept else "other",
                    branch=None,
                    pending_approvers=frozenset({"u"}) if m_queue else frozenset(),
                )
                if rec_present
                else None
            )
            py = rbac_decide(user, matrix, {"mod_sales": enabled}, "mod_sales", action, rec).allowed
            sub = {
                v["enabled"]: z3.BoolVal(enabled), v["rec_present"]: z3.BoolVal(rec_present),
                v["is_approve"]: z3.BoolVal(is_approve), v["is_owner"]: z3.BoolVal(is_owner),
                v["m_dept"]: z3.BoolVal(m_dept), v["m_queue"]: z3.BoolVal(m_queue),
                v["m_branch"]: z3.BoolVal(False),
                **{v[f"g_{n}"]: z3.BoolVal(g) for n, g in zip(z3_verify.SCOPES, gs, strict=True)},
            }  # fmt: skip
            model = z3.is_true(z3.simplify(z3.substitute(allowed, *sub.items())))
            assert model == py, (gs, enabled, rec_present, is_approve, is_owner, m_dept, m_queue)
            checked += 1
    assert checked == 2048
