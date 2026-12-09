"""Chứng minh Z3 cho các bất biến lõi của Vita (chạy: python formal/z3_verify.py).

Mỗi "proof" = chứng minh UNSAT của phủ định tính chất (không tồn tại phản ví dụ).
Phạm vi và giới hạn được ghi rõ ở từng proof; phần lệch giữa mô hình và mã Python được
canh bằng test tương đương (backend/tests/unit/test_formal.py).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import z3

SCOPES = ("own", "dept", "queue", "branch", "all")


# ------------------------------------------------------------------ Proof 1
def rbac_model():
    """Mô hình boolean của rbac.decide. Trả về (biến, allowed, scope_ok, has_grant)."""
    v = {k: z3.Bool(k) for k in (
        "enabled", "rec_present", "is_approve", "is_owner", "m_dept", "m_queue", "m_branch",
        *(f"g_{s}" for s in SCOPES),
    )}  # fmt: skip
    has_grant = z3.Or(*(v[f"g_{s}"] for s in SCOPES))
    scope_ok = z3.Or(
        v["g_all"],
        z3.And(v["g_own"], v["is_owner"]),
        z3.And(v["g_dept"], v["m_dept"]),
        z3.And(v["g_branch"], v["m_branch"]),
        z3.And(v["g_queue"], v["m_queue"]),
    )
    allowed = z3.And(
        v["enabled"],
        has_grant,
        z3.Or(
            z3.Not(v["rec_present"]),
            z3.And(z3.Not(z3.And(v["is_approve"], v["is_owner"])), scope_ok),
        ),
    )
    return v, allowed, scope_ok, has_grant


def _unsat(*constraints: z3.BoolRef, timeout_ms: int = 60000) -> bool:
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(*constraints)
    return s.check() == z3.unsat


def proof1_rbac_and_toggle() -> list[tuple[str, bool]]:
    v, allowed, scope_ok, has_grant = rbac_model()
    return [
        ("P1a module OFF => never allowed (any action)", _unsat(z3.Not(v["enabled"]), allowed)),
        ("P1b allowed on a record => some granted scope matches (no Data Scope bypass)",
         _unsat(v["rec_present"], allowed, z3.Not(scope_ok))),
        ("P1c owner can never approve own record", _unsat(v["rec_present"], v["is_approve"], v["is_owner"], allowed)),
        ("P1d deny-by-default: no grant => not allowed", _unsat(z3.Not(has_grant), allowed)),
        ("P1e non-vacuous: an allowed state exists", not _unsat(allowed)),
    ]  # fmt: skip


# ------------------------------------------------------------------ Proof 2
def _pop(x: z3.BitVecRef) -> z3.ArithRef:
    return z3.Sum(*[z3.If(z3.Extract(i, i, x) == 1, 1, 0) for i in range(4)])


def proof2_approval_bmc(steps: int = 6) -> list[tuple[str, bool]]:
    """BMC: 2 cấp tuần tự, 4 người (bit0 = người tạo), quorum/approver symbolic, `steps` bước."""
    A = [z3.BitVec("A0", 4), z3.BitVec("A1", 4)]
    Q = [z3.Int("q0"), z3.Int("q1")]
    base = [Q[i] >= 1 for i in range(2)] + [Q[i] <= _pop(A[i]) for i in range(2)]
    cur = [z3.Int("cur0")]
    acc = [[z3.BitVec("a0_0", 4), z3.BitVec("a1_0", 4)]]
    st = [z3.Int("st0")]
    cons = list(base) + [cur[0] == 0, acc[0][0] == 0, acc[0][1] == 0, st[0] == 0]

    def bit(x: z3.BitVecRef, u: z3.BitVecRef) -> z3.BoolRef:
        return z3.Extract(0, 0, z3.LShR(x, u)) == 1

    viol: list[z3.BoolRef] = []
    for t in range(steps + 1):
        a0, a1 = acc[t]
        viol += [
            z3.And(st[t] == 1, z3.Not(z3.And(_pop(a0) >= Q[0], _pop(a1) >= Q[1]))),
            z3.Extract(0, 0, a0) == 1,  # người tạo xuất hiện trong danh sách duyệt
            z3.Extract(0, 0, a1) == 1,
            z3.And(a1 != 0, _pop(a0) < Q[0]),  # duyệt cấp 2 khi cấp 1 chưa đủ quorum
        ]
        if t == steps:
            break
        u = z3.BitVec(f"u{t}", 4)
        d = z3.Bool(f"d{t}")
        cons.append(z3.ULE(u, 3))
        c, s_ = cur[t], st[t]
        authorized = z3.And(s_ == 0, u != 0, z3.Or(z3.And(c == 0, bit(A[0], u)), z3.And(c == 1, bit(A[1], u))))
        one = z3.BitVecVal(1, 4) << u
        n0 = z3.If(z3.And(authorized, d, c == 0), a0 | one, a0)
        n1 = z3.If(z3.And(authorized, d, c == 1), a1 | one, a1)
        done = z3.Or(z3.And(c == 0, _pop(n0) >= Q[0]), z3.And(c == 1, _pop(n1) >= Q[1]))
        ncur = z3.If(z3.And(authorized, d, done, c == 0), 1, c)
        nst = z3.If(z3.And(authorized, d, done, c == 1), 1, z3.If(z3.And(authorized, z3.Not(d)), 2, s_))
        cur.append(z3.Int(f"cur{t+1}"))
        st.append(z3.Int(f"st{t+1}"))
        acc.append([z3.BitVec(f"a0_{t+1}", 4), z3.BitVec(f"a1_{t+1}", 4)])
        cons += [cur[t + 1] == ncur, st[t + 1] == nst, acc[t + 1][0] == n0, acc[t + 1][1] == n1]
    reach = z3.Or(*[st[t] == 1 for t in range(steps + 1)])
    return [
        (f"P2a approval safety (<= {steps} steps, 2 levels, 4 users): no APPROVED without quorum, "
         "no requester approval, no skipped level", _unsat(*cons, z3.Or(*viol))),
        ("P2b non-vacuous: APPROVED is reachable", not _unsat(*cons, reach)),
    ]  # fmt: skip


# ------------------------------------------------------------------ Proof 3
def proof3_conservation() -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    # 3a: bổ đề phần dư Largest Remainder (n=3, mọi T>=0, w_i>=1, không chặn trên): 0 <= T - sum(floor) < n
    T = z3.Int("T")
    w = [z3.Int(f"w{i}") for i in range(3)]
    f = [z3.Int(f"f{i}") for i in range(3)]
    r = [z3.Int(f"r{i}") for i in range(3)]
    S = w[0] + w[1] + w[2]
    cons = [T >= 0] + [x >= 1 for x in w]
    cons += [z3.And(r[i] >= 0, r[i] < S, T * w[i] == f[i] * S + r[i]) for i in range(3)]  # f_i = floor(T*w_i/S)
    gap = T - (f[0] + f[1] + f[2])
    out.append(("P3a Largest Remainder: floors never exceed total and leftover < n (n=3, unbounded T,w)",
                _unsat(*cons, z3.Or(gap < 0, gap >= 3))))  # fmt: skip

    # 3b: bất biến tồn kho quy nạp (2 lô): 0 <= reserved_i <= onhand_i qua reserve / cancel / consume
    on = [z3.Int("on0"), z3.Int("on1")]
    rs = [z3.Int("rs0"), z3.Int("rs1")]
    inv = z3.And(*[z3.And(0 <= rs[i], rs[i] <= on[i]) for i in range(2)])
    q = z3.Int("q")
    free = [on[i] - rs[i] for i in range(2)]
    zmin = lambda a, b: z3.If(a < b, a, b)  # noqa: E731
    t0 = zmin(q, free[0])
    t1 = zmin(q - t0, free[1])
    r_new = [rs[0] + t0, rs[1] + t1]
    inv_after = lambda r, o: z3.And(*[z3.And(0 <= r[i], r[i] <= o[i]) for i in range(2)])  # noqa: E731
    out.append(("P3b reserve (FEFO greedy) preserves 0<=reserved<=on_hand and reserved+shortage==request",
                _unsat(inv, q >= 0, z3.Or(z3.Not(inv_after(r_new, on)), t0 + t1 > q, t0 < 0, t1 < 0))))  # fmt: skip
    c = z3.Int("c")
    i = z3.Int("i")
    r_c = [z3.If(i == k, rs[k] - c, rs[k]) for k in range(2)]
    out.append(("P3c cancel reservation preserves invariant",
                _unsat(inv, z3.Or(i == 0, i == 1), c >= 0, z3.Or(*[z3.And(i == k, c <= rs[k]) for k in range(2)]),
                       z3.Not(inv_after(r_c, on)))))  # fmt: skip
    o_c = [z3.If(i == k, on[k] - c, on[k]) for k in range(2)]
    out.append(("P3d consume (delivery) preserves invariant",
                _unsat(inv, z3.Or(i == 0, i == 1), c >= 0, z3.Or(*[z3.And(i == k, c <= rs[k]) for k in range(2)]),
                       z3.Not(inv_after(r_c, o_c)))))  # fmt: skip
    return out


# ------------------------------------------------------------------ Proof 4
def proof4_reservation_release() -> list[tuple[str, bool]]:
    """Trạng thái giữ chỗ: 0=RESERVED, 1=CONSUMED, 2=RELEASED. Một chứng từ có 3 dòng giữ chỗ.

    Khớp inventory.domain.reservation_state: chỉ RESERVED chuyển được; CONSUMED/RELEASED là cuối;
    available = on_hand - (giữ của chứng từ khác) - (dòng RESERVED của chứng từ này).
    """
    n = 3
    st = [z3.Int(f"st{i}") for i in range(n)]
    q = [z3.Int(f"q{i}") for i in range(n)]
    on_hand, other = z3.Int("on_hand"), z3.Int("other")
    dom = [z3.And(0 <= st[i], st[i] <= 2, q[i] >= 0) for i in range(n)]
    held = lambda sts: z3.Sum(*[z3.If(sts[i] == 0, q[i], 0) for i in range(n)])  # noqa: E731
    base = dom + [other >= 0, on_hand >= other + held(st)]  # bất biến trước: không giữ vượt tồn

    release = lambda s: z3.If(s == 0, 2, s)  # noqa: E731  (RESERVED -> RELEASED, còn lại giữ nguyên)
    consume = lambda s: z3.If(s == 0, 1, s)  # noqa: E731
    st_rel = [release(st[i]) for i in range(n)]
    before = on_hand - other - held(st)
    after = on_hand - other - held(st_rel)
    out: list[tuple[str, bool]] = []
    out.append(("P4a cancel restores 100%: available_after == available_before + reserved_by_document",
                _unsat(*base, after != before + held(st))))
    out.append(("P4b cancel keeps available >= 0 and never exceeds on_hand - other",
                _unsat(*base, z3.Or(after < 0, after > on_hand - other))))
    out.append(("P4c release twice == release once (idempotent)",
                _unsat(*base, z3.Or(*[release(st_rel[i]) != st_rel[i] for i in range(n)]))))
    out.append(("P4d CONSUMED/RELEASED are terminal: neither action changes them",
                _unsat(*base, z3.Or(*[z3.And(z3.Or(st[i] == 1, st[i] == 2),
                                             z3.Or(release(st[i]) != st[i], consume(st[i]) != st[i]))
                                      for i in range(n)]))))
    out.append(("P4e a CONSUMED row never becomes RELEASED and a RELEASED row never becomes CONSUMED",
                _unsat(*base, z3.Or(*[z3.Or(z3.And(st[i] == 1, release(st[i]) == 2),
                                            z3.And(st[i] == 2, consume(st[i]) == 1))
                                      for i in range(n)]))))
    out.append(("P4f non-vacuous: a state with reserved_by_document > 0 exists",
                not _unsat(*base, held(st) > 0)))
    return out  # fmt: skip


def run_all() -> list[tuple[str, bool]]:
    return (
        proof1_rbac_and_toggle()
        + proof2_approval_bmc()
        + proof3_conservation()
        + proof4_reservation_release()
    )


def main() -> int:
    results = run_all()
    for name, ok in results:
        print(("PROVED  " if ok else "FAILED  ") + name)
    ok_all = all(ok for _, ok in results)
    out = Path(__file__).resolve().parent.parent / "reports" / "z3_result.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"z3": z3.get_version_string(), "results": results, "all_proved": ok_all}, indent=2))
    print(f"{sum(ok for _, ok in results)}/{len(results)} proved")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
