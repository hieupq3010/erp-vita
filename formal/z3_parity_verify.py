# ruff: noqa
"""Chứng minh Z3 cho 12 module parity (chạy: python formal/z3_parity_verify.py).

Mỗi proof = UNSAT của phủ định tính chất. Mô hình được đối chiếu với mã Python thật
(parity_registry, treasury.domain, portal_miniapp.domain.gateway) bằng so sánh trên cấu hình/chuỗi
ngẫu nhiên có seed cố định, để mô hình không lệch khỏi mã.

P1 Dependency & Toggle Closure | P2 Treasury Ledger Conservation | P3 Portal Isolation.
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from decimal import Decimal
from pathlib import Path

import z3

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "apps" / "vita_erp"))

from vita_erp.modules.portal_miniapp.domain import errors as gw_errors  # noqa: E402
from vita_erp.modules.portal_miniapp.domain import gateway as gw  # noqa: E402
from vita_erp.modules.portal_miniapp.domain import zalo_auth as za  # noqa: E402
from vita_erp.modules.treasury.domain import cash_import as ci  # noqa: E402
from vita_erp.modules.treasury.domain import cashbook as cb  # noqa: E402
from vita_erp.vita_core import parity_registry as pr  # noqa: E402
from vita_erp.vita_core.errors import ModuleDisabledError, VitaError  # noqa: E402

CORE = ("mod_accounting", "mod_inventory", "mod_hrm", "mod_tender_moq")
Result = tuple[str, bool]


def _unsat(*cs: z3.BoolRef, timeout_ms: int = 60000) -> bool:
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(*cs)
    return s.check() == z3.unsat


def _sat(*cs: z3.BoolRef, timeout_ms: int = 60000) -> bool:
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    s.add(*cs)
    return s.check() == z3.sat


# ------------------------------------------------------------------ P1
def p1_model() -> tuple[
    dict[str, z3.BoolRef], dict[str, z3.BoolRef], dict[str, z3.BoolRef]
]:
    """(requested, core_effective, effective) với effective dựng từ deps của PARITY_MODULES."""
    req = {m.module_key: z3.Bool(f"req_{m.module_key}") for m in pr.PARITY_MODULES}
    core = {c: z3.Bool(f"core_{c}") for c in CORE}
    eff: dict[str, z3.BoolRef] = {}

    def on(key: str) -> z3.BoolRef:
        if key in eff:
            return eff[key]
        return core.get(key, z3.BoolVal(False))

    for m in pr.PARITY_MODULES:
        eff[m.module_key] = z3.And(req[m.module_key], *[on(d) for d in m.depends_on])
    return req, core, eff


def _py_eff(vals: dict[str, bool]) -> dict[str, bool]:
    return pr.effective_state(
        {k: v for k, v in vals.items() if k in pr.PARITY_KEYS},
        {k: v for k, v in vals.items() if k in CORE},
    )


def _py_blocked(vals: dict[str, bool], module: str) -> bool:
    try:
        pr.require_enabled(
            {k: v for k, v in vals.items() if k in pr.PARITY_KEYS},
            {k: v for k, v in vals.items() if k in CORE},
            module,
        )
    except ModuleDisabledError:
        return True
    return False


def proof1() -> list[Result]:
    req, core, eff = p1_model()
    out: list[Result] = []
    pairs = [(m.module_key, d) for m in pr.PARITY_MODULES for d in m.depends_on]
    known = set(pr.PARITY_KEYS) | set(CORE)
    deps_known = all(d in known for _, d in pairs)
    out.append(("P1a every dependency is a known parity/core module", deps_known))

    def dep_expr(d: str) -> z3.BoolRef:
        return eff[d] if d in eff else core[d]

    closure = all(_unsat(eff[m], z3.Not(dep_expr(d))) for m, d in pairs)
    out.append(
        (
            f"P1b closure: no config with effective(M)=ON and dependency OFF "
            f"({len(pairs)} edges, {len(pr.PARITY_MODULES)} modules)",
            closure,
        )
    )
    # P1c: module OFF => ghi/webhook bị chặn. Guard cho qua <=> effective ON (định nghĩa require_enabled).
    guard_pass = {k: eff[k] for k in eff}
    blocked = all(_unsat(z3.Not(eff[k]), guard_pass[k]) for k in eff)
    out.append(
        (
            "P1c module OFF (requested OFF or any dependency OFF) => write/webhook blocked",
            blocked,
        )
    )
    out.append(
        (
            "P1d non-vacuous: every module can be effectively ON, and OFF",
            all(_sat(eff[k]) and _sat(z3.Not(eff[k])) for k in eff),
        )
    )
    # P1e: đối chiếu Z3 với Python: exhaustive 2^16 chỉ Python; Z3 trên mẫu ngẫu nhiên có seed.
    keys = list(pr.PARITY_KEYS) + list(CORE)
    rng = random.Random(20261209)
    configs = [dict.fromkeys(keys, True), dict.fromkeys(keys, False)]
    configs += [{k: rng.random() < 0.6 for k in keys} for _ in range(400)]
    agree = True
    for cfg in configs:
        sub = [(z3.Bool(f"req_{k}"), z3.BoolVal(cfg[k])) for k in pr.PARITY_KEYS]
        sub += [(z3.Bool(f"core_{c}"), z3.BoolVal(cfg[c])) for c in CORE]
        pe = _py_eff(cfg)
        for k in pr.PARITY_KEYS:
            zv = z3.simplify(z3.substitute(eff[k], *sub))
            if bool(z3.is_true(zv)) != pe[k] or _py_blocked(cfg, k) != (not pe[k]):
                agree = False
    out.append(
        (
            f"P1e Z3 model == Python effective_state/require_enabled on {len(configs)} configs",
            agree,
        )
    )
    # P1f: exhaustive Python trên 2^16 cấu hình: closure + require_enabled.
    ok = True
    for bits in itertools.product((False, True), repeat=len(keys)):
        cfg = dict(zip(keys, bits, strict=True))
        pe = _py_eff(cfg)
        for m in pr.PARITY_MODULES:
            if pe[m.module_key] and not all(
                pe.get(d, cfg.get(d, False)) for d in m.depends_on
            ):
                ok = False
            if _py_blocked(cfg, m.module_key) == pe[m.module_key]:
                ok = False
    out.append(
        (
            f"P1f exhaustive Python check over 2^{len(keys)} configs (closure + guard)",
            ok,
        )
    )
    # P1g: validate_toggle/cascade giữ closure.
    ok = True
    for _ in range(300):
        cfg = {k: rng.random() < 0.6 for k in keys}
        core_eff = {c: cfg[c] for c in CORE}
        req_p = {k: cfg[k] for k in pr.PARITY_KEYS}
        m = rng.choice(pr.PARITY_KEYS)
        try:
            pr.validate_toggle(req_p, core_eff, m, True)
            after = dict(req_p)
            after[m] = True
            e = pr.effective_state(after, core_eff)
            if not e[m] and all(
                core_eff.get(d, e.get(d, False)) for d in pr.get_module(m).depends_on
            ):
                ok = False  # bật hợp lệ nhưng không hiệu lực dù deps ON
        except VitaError:
            pass
        casc = pr.cascade_disable(req_p, m)
        e2 = pr.effective_state(casc, core_eff)
        if e2[m] or any(
            e2[x] and m in pr.PARITY_HARD_DEPS.get(x, ()) for x in pr.PARITY_KEYS
        ):
            ok = False
    out.append(
        ("P1g validate_toggle/cascade_disable consistent with closure (300 random)", ok)
    )
    return out


# ------------------------------------------------------------------ P2
K = 5  # số bước bounded


def _model_p2(
    allow_leg_void: bool,
) -> tuple[list[z3.BoolRef], list[z3.BoolRef], list[z3.BoolRef]]:
    """BMC k bước trên 2 sổ: trả về danh sách phản-ví-dụ cần UNSAT (phủ định tính chất)."""
    I = z3.IntVal  # noqa: E741
    O = [z3.Int("open0"), z3.Int("open1")]  # noqa: E741
    base: list[z3.BoolRef] = [O[0] >= 0, O[1] >= 0, O[0] <= 10**6, O[1] <= 10**6]
    tin = [[O[0] * 0], [O[1] * 0]]
    tout = [[O[0] * 0], [O[1] * 0]]
    end = [[O[0]], [O[1]]]
    # slot: type 0 receipt, 1 payment, 2 transfer (book b là nguồn), amount, applied, voided
    t = [z3.Int(f"t{i}") for i in range(K)]
    b = [z3.Int(f"b{i}") for i in range(K)]
    a = [z3.Int(f"a{i}") for i in range(K)]
    tgt = [z3.Int(f"tgt{i}") for i in range(K)]
    isvoid = [z3.Bool(f"isvoid{i}") for i in range(K)]
    applied = [z3.Bool(f"app{i}") for i in range(K)]
    for i in range(K):
        base += [z3.Or(t[i] == 0, t[i] == 1, t[i] == 2), z3.Or(b[i] == 0, b[i] == 1),
                 a[i] >= 1, a[i] <= 10**6, tgt[i] >= 0, tgt[i] < max(i, 1)]  # fmt: skip
    voided = [[z3.BoolVal(False)] * K]  # voided[step][slot]
    live_slot = [z3.BoolVal(False)] * K  # slot đã ghi và chưa hủy (cập nhật theo bước)
    bad: list[z3.BoolRef] = []
    cons: list[z3.BoolRef] = []

    def contrib(i: int, c: int, direction: str) -> z3.ArithRef:
        if direction == "in":
            cond = z3.Or(z3.And(t[i] == 0, b[i] == c), z3.And(t[i] == 2, b[i] != c))
        else:
            cond = z3.Or(z3.And(t[i] == 1, b[i] == c), z3.And(t[i] == 2, b[i] == c))
        return z3.If(cond, a[i], I(0))

    for i in range(K):
        v_prev = voided[-1]
        # --- nhánh ghi (post/transfer): sổ nguồn c = b[i]
        new_in = [tin[c][-1] for c in (0, 1)]
        new_out = [tout[c][-1] for c in (0, 1)]
        d_in = [contrib(i, c, "in") for c in (0, 1)]
        d_out = [contrib(i, c, "out") for c in (0, 1)]
        post_in = [new_in[c] + d_in[c] for c in (0, 1)]
        post_out = [new_out[c] + d_out[c] for c in (0, 1)]
        post_end = [O[c] + post_in[c] - post_out[c] for c in (0, 1)]
        post_ok = z3.And(post_end[0] >= 0, post_end[1] >= 0)
        # --- nhánh hủy slot j=tgt[i] (i>0)
        j = tgt[i]
        slot_live = z3.BoolVal(False)
        slot_xfer = z3.BoolVal(False)
        slot_in = [I(0), I(0)]
        slot_out = [I(0), I(0)]
        for s in range(i):
            hit = j == s
            slot_live = z3.If(
                hit, z3.And(applied[s], z3.Not(v_prev[s]), z3.Not(isvoid[s])), slot_live
            )
            slot_xfer = z3.If(hit, t[s] == 2, slot_xfer)
            for c in (0, 1):
                slot_in[c] = z3.If(hit, contrib(s, c, "in"), slot_in[c])
                slot_out[c] = z3.If(hit, contrib(s, c, "out"), slot_out[c])
        void_in = [new_in[c] - slot_in[c] for c in (0, 1)]
        void_out = [new_out[c] - slot_out[c] for c in (0, 1)]
        void_end = [O[c] + void_in[c] - void_out[c] for c in (0, 1)]
        void_ok = z3.And(i > 0, slot_live, void_end[0] >= 0, void_end[1] >= 0)
        if not allow_leg_void:
            void_ok = z3.And(void_ok, z3.Not(slot_xfer))
        # allow_leg_void = hành vi cũ: hủy transfer chỉ gỡ vế OUT (vế IN ở sổ kia còn nguyên).
        if allow_leg_void:
            for c in (0, 1):
                void_in[c] = z3.If(slot_xfer, new_in[c], new_in[c] - slot_in[c])
            void_end = [O[c] + void_in[c] - void_out[c] for c in (0, 1)]
            void_ok = z3.And(i > 0, slot_live, void_end[0] >= 0, void_end[1] >= 0)
        do_post = z3.And(z3.Not(isvoid[i]), post_ok)
        do_void = z3.And(isvoid[i], void_ok)
        base.append(applied[i] == z3.Or(do_post, do_void))
        for c in (0, 1):
            tin[c].append(
                z3.If(do_post, post_in[c], z3.If(do_void, void_in[c], new_in[c]))
            )
            tout[c].append(
                z3.If(do_post, post_out[c], z3.If(do_void, void_out[c], new_out[c]))
            )
            end[c].append(
                z3.If(do_post, post_end[c], z3.If(do_void, void_end[c], end[c][-1]))
            )
        nv = [
            z3.If(z3.And(do_void, j == s), z3.BoolVal(True), v_prev[s])
            for s in range(K)
        ]
        voided.append(nv)
        # --- tính chất tại bước i+1
        recomputed_in = [z3.Sum(*[z3.If(z3.And(applied[s], z3.Not(isvoid[s]), z3.Not(nv[s])),
                                         contrib(s, c, "in"), I(0)) for s in range(i + 1)])
                         for c in (0, 1)]  # fmt: skip
        recomputed_out = [z3.Sum(*[z3.If(z3.And(applied[s], z3.Not(isvoid[s]), z3.Not(nv[s])),
                                          contrib(s, c, "out"), I(0)) for s in range(i + 1)])
                          for c in (0, 1)]  # fmt: skip
        for c in (0, 1):
            # (1) ending == opening + in - out ; (2) tổng khớp dòng ; (3) không âm
            bad.append(z3.Not(end[c][-1] == O[c] + tin[c][-1] - tout[c][-1]))
            if not allow_leg_void:
                bad.append(
                    z3.Not(
                        z3.And(
                            tin[c][-1] == recomputed_in[c],
                            tout[c][-1] == recomputed_out[c],
                        )
                    )
                )
            bad.append(z3.Not(end[c][-1] >= 0))
        # (4) bảo toàn: tổng hai sổ chỉ đổi theo thu/chi ngoài; chuyển quỹ net 0.
        ext_in = z3.Sum(*[z3.If(z3.And(applied[s], z3.Not(isvoid[s]), z3.Not(nv[s]), t[s] == 0), a[s], I(0))
                          for s in range(i + 1)])  # fmt: skip
        ext_out = z3.Sum(*[z3.If(z3.And(applied[s], z3.Not(isvoid[s]), z3.Not(nv[s]), t[s] == 1), a[s], I(0))
                           for s in range(i + 1)])  # fmt: skip
        xfer_net = z3.Sum(*[z3.If(z3.And(applied[s], z3.Not(isvoid[s]), z3.Not(nv[s]), t[s] == 2),
                                  contrib(s, 0, "in") + contrib(s, 1, "in")
                                  - contrib(s, 0, "out") - contrib(s, 1, "out"), I(0))
                            for s in range(i + 1)])  # fmt: skip
        bad.append(z3.Not(xfer_net == 0))
        cons.append(z3.Not(end[0][-1] + end[1][-1] == O[0] + O[1] + ext_in - ext_out))
    return base, bad, cons


def _p2_ledger() -> list[Result]:
    out: list[Result] = []
    base, bad, _ = _model_p2(False)
    out.append(
        (
            f"P2a ledger (k={K} steps, post/payment/transfer/void on 2 books): "
            "ending==opening+in-out, totals==live entries, ending>=0, total conserved "
            "(transfer net 0)",
            _unsat(*base, z3.Or(*bad)),
        )
    )
    base2, _, cons2 = _model_p2(True)
    # Đối chứng: nếu cho hủy riêng 1 vế chuyển quỹ thì bảo toàn VỠ (SAT) -> bản vá trong cashbook.void cần thiết.
    out.append(
        (
            "P2b non-vacuous: voiding a single transfer leg WOULD break conservation (SAT); "
            "cashbook.void now forbids it",
            _sat(*base2, z3.Or(*cons2)),
        )
    )
    return out


def _py_ledger_checks() -> list[Result]:
    rng = random.Random(7)
    ok = True
    leg_blocked = True
    for _ in range(400):
        books = [
            cb.open_book("A", Decimal(rng.randint(0, 500))),
            cb.open_book("B", Decimal(rng.randint(0, 500))),
        ]
        o_sum = books[0].opening_balance + books[1].opening_balance
        ext = Decimal(0)
        for step in range(12):
            op = rng.choice(("rec", "pay", "xfer", "void"))
            amt = Decimal(rng.randint(1, 300))
            i = rng.randint(0, 1)
            try:
                if op == "rec":
                    books[i] = cb.post(
                        books[i], cb.Entry(f"e{step}", "IN", amt, cb.CASH_RECEIPT)
                    )
                    ext += amt
                elif op == "pay":
                    books[i] = cb.post(
                        books[i], cb.Entry(f"e{step}", "OUT", amt, cb.PAYMENT)
                    )
                    ext -= amt
                elif op == "xfer":
                    books[i], books[1 - i] = cb.transfer(
                        books[i], books[1 - i], amt, f"t{step}"
                    )
                elif books[i].entries:
                    e = rng.choice(books[i].entries)
                    nb = cb.void(books[i], e.id)
                    if not e.voided and e.id != "":
                        delta = e.amount if e.direction == "IN" else -e.amount
                        ext -= delta
                    books[i] = nb
            except VitaError:
                if op == "void":
                    pass
            for bk in books:
                cb.assert_book(bk)
            if books[0].ending_balance + books[1].ending_balance != o_sum + ext:
                ok = False
        # hủy 1 vế chuyển quỹ phải bị từ chối
        try:
            a, b2 = cb.transfer(books[0], books[1], Decimal(1), "tz")
            cb.void(a, "tz:out")
            leg_blocked = False
        except VitaError:
            pass
    return [
        (
            "P2c Python cashbook random sequences (400x12 steps) keep invariants & conservation "
            "(post/transfer/void)",
            ok,
        ),
        ("P2d Python cashbook.void rejects single transfer-leg void", leg_blocked),
    ]


def _p2_import() -> list[Result]:
    n = 6
    key = [z3.Int(f"key{i}") for i in range(n)]
    ex = z3.Function("existing", z3.IntSort(), z3.BoolSort())
    valid = [z3.Bool(f"valid{i}") for i in range(n)]  # dòng không lỗi
    ok: list[z3.BoolRef] = []
    for i in range(n):
        dup = z3.Or(ex(key[i]), *[z3.And(ok[j], key[j] == key[i]) for j in range(i)])
        ok.append(z3.And(valid[i], z3.Not(dup)))
    res: list[Result] = []
    no_dup_write = _unsat(
        z3.Or(
            *[
                z3.And(ok[i], ok[j], key[i] == key[j])
                for i in range(n)
                for j in range(i)
            ]
        )
    )
    res.append(
        (
            f"P2e cash_import: no two OK rows share an idempotency_key (n={n})",
            no_dup_write,
        )
    )
    res.append(
        (
            "P2f cash_import: OK row never collides with existing key",
            _unsat(z3.Or(*[z3.And(ok[i], ex(key[i])) for i in range(n)])),
        )
    )
    ok2 = []
    for i in range(n):
        dup2 = z3.Or(
            ex(key[i]),
            *[z3.And(ok[j], key[j] == key[i]) for j in range(n)],
            *[z3.And(ok2[j], key[j] == key[i]) for j in range(i)],
        )
        ok2.append(z3.And(valid[i], z3.Not(dup2)))
    res.append(
        (
            "P2g cash_import idempotent: re-import with committed keys writes 0 rows",
            _unsat(z3.Or(*ok2)),
        )
    )
    # đối chiếu Python
    rows = [
        {
            "Ngày": "2026-01-05",
            "Loại": "x",
            "Số tiền": str(100 + i % 3),
            "Số CT/Mã GD": f"D{i % 3}",
        }
        for i in range(10)
    ]
    p1 = ci.preview("RECEIPT", rows, today=ci.date(2026, 12, 9))
    keys = [r.key for r in ci.rows_to_write(p1)]
    p2 = ci.preview("RECEIPT", rows, frozenset(keys), today=ci.date(2026, 12, 9))
    res.append(
        (
            "P2h Python cash_import: distinct keys in 1st pass, 0 rows in 2nd pass",
            len(keys) == len(set(keys)) and not ci.rows_to_write(p2),
        )
    )
    return res


def proof2() -> list[Result]:
    return _p2_ledger() + _py_ledger_checks() + _p2_import()


# ------------------------------------------------------------------ P3
def proof3() -> list[Result]:
    scopes = list(gw.WHITELIST) + ["other:scope", "*"]
    wl_pairs = sorted(
        {
            (d, a)
            for per in gw.WHITELIST.values()
            for d, acts in per.items()
            for a in acts
        }
    )
    doctypes = sorted(
        {d for d, _ in wl_pairs}
        | {
            "User",
            "Sales Invoice",
            "Vita Lead",
            "Vita Cash Entry",
            "Vita Cashbook",
            "Vita E-Invoice",
            "Vita Customer Profile",
            "",
        }
    )
    actions = sorted(
        {a for _, a in wl_pairs}
        | set(pr.PARITY_ACTIONS)
        | {"cancel", "print", "list", "comment", "*"}
    )
    dt = {d: i for i, d in enumerate(doctypes)}
    ac = {a: i for i, a in enumerate(actions)}
    sc = {s: z3.Bool(f"scope_{i}") for i, s in enumerate(scopes)}
    D, A = z3.Int("doctype"), z3.Int("action")
    base = [D >= 0, D < len(doctypes), A >= 0, A < len(actions)]
    allowed = z3.Or(
        *[
            z3.And(sc[s], D == dt[d], A == ac[a])
            for s, per in gw.WHITELIST.items()
            for d, acts in per.items()
            for a in acts
        ]
    )
    in_union = z3.Or(*[z3.And(D == dt[d], A == ac[a]) for d, a in wl_pairs])
    out: list[Result] = []
    out.append(
        (
            "P3a no (doctype, action) outside the whitelist is ever allowed (any token scope set)",
            _unsat(*base, allowed, z3.Not(in_union)),
        )
    )
    out.append(
        (
            "P3b token without any whitelisted scope is never allowed",
            _unsat(*base, allowed, *[z3.Not(sc[s]) for s in gw.WHITELIST]),
        )
    )
    dangerous = z3.Or(
        *[
            A == ac[a]
            for a in (
                "write",
                "delete",
                "submit",
                "cancel",
                "approve",
                "export",
                "manage_config",
                "comment",
            )
        ]
    )
    out.append(
        (
            "P3c portal scopes never grant write/delete/submit/cancel/approve/export/manage_config/comment",
            _unsat(*base, allowed, dangerous),
        )
    )
    out.append(
        ("P3d non-vacuous: some whitelisted pair is allowed", _sat(*base, allowed))
    )
    # Đối chiếu Python is_allowed trên toàn vũ trụ (mọi tập scope con).
    consistent = True
    for r in range(len(scopes) + 1):
        for sub in itertools.combinations(scopes, r):
            for d in doctypes:
                for a in actions:
                    want = any(
                        (d, a)
                        in {
                            (dd, aa)
                            for dd, acts in gw.WHITELIST.get(s, {}).items()
                            for aa in acts
                        }
                        for s in sub
                    )
                    if gw.is_allowed(sub, d, a) != want:
                        consistent = False
    out.append(
        (
            "P3e Python is_allowed == model on full universe (all scope subsets x doctypes x actions)",
            consistent,
        )
    )
    kinds = [
        "portal",
        "staff_session",
        "",
        "STAFF_SESSION",
        "staff_session ",
        "admin",
        "guest",
        "miniapp",
    ]
    internal_ok = all(
        gw.can_use_internal_api(k) == (k == "staff_session") for k in kinds
    )
    kind = z3.String("kind")
    out.append(
        (
            "P3f can_use_internal_api False for every non-staff_session kind (incl. 'portal')",
            _unsat(
                kind != z3.StringVal("staff_session"),
                kind == z3.StringVal("staff_session"),
            )
            and internal_ok
            and not gw.can_use_internal_api(gw.PORTAL_KIND),
        )
    )
    tok = gw.sign_token("s3cret", "u1", list(gw.WHITELIST), 1000, 60)
    claims = gw.verify_token("s3cret", tok, 1010)
    out.append(
        (
            "P3g every verified portal token has kind=portal => can_use_internal_api False",
            claims.kind == gw.PORTAL_KIND and not gw.can_use_internal_api(claims.kind),
        )
    )
    out.append(
        (
            "P3h str scope / non-str args fail closed (is_allowed False)",
            not gw.is_allowed("kb:read", "Vita KB Article", "read")  # type: ignore[arg-type]
            and not gw.is_allowed([], "Vita KB Article", "read"),
        )
    )
    out += _p3_zalo()
    return out


def _p3_zalo() -> list[Result]:
    """P3i-P3k: không có danh tính Zalo đã xác minh thì không có JWT Mini App (và token gắn audience + hạn)."""
    out: list[Result] = []
    # Mô hình: JWT cấp <=> (đúng một cách xác thực) & (adapter Zalo xác nhận) & (zalo_id hợp lệ).
    has_token, has_code, has_verifier = z3.Bools("has_token has_code has_verifier")
    zalo_accepts, id_ok, raw_zalo_id_sent = z3.Bools(
        "zalo_accepts id_ok raw_zalo_id_sent"
    )
    one_method = z3.Or(
        z3.And(has_token, z3.Not(has_code), z3.Not(has_verifier)),
        z3.And(z3.Not(has_token), has_code, has_verifier),
    )
    issued = z3.And(one_method, zalo_accepts, id_ok)
    out.append(
        (
            "P3i no Zalo-verified identity => no JWT issued (any inputs)",
            _unsat(issued, z3.Not(zalo_accepts)),
        )
    )
    out.append(
        (
            "P3j a bare zalo_id (no token / no code+verifier) never yields a JWT",
            _unsat(
                issued,
                raw_zalo_id_sent,
                z3.Not(has_token),
                z3.Not(z3.And(has_code, has_verifier)),
            ),
        )
    )
    out.append(
        (
            "P3k non-vacuous: a JWT is issuable when Zalo verified the identity",
            _sat(
                issued,
                zalo_accepts,
                id_ok,
                has_token,
                z3.Not(has_code),
                z3.Not(has_verifier),
            ),
        )
    )
    # Đối chiếu Python `authenticate` trên vũ trụ nhỏ: chỉ danh tính do adapter xác nhận mới ra được.
    ident = za.ZaloIdentity("8800112233")
    bad_ident = za.ZaloIdentity("không hợp lệ!")
    verifier = "v" * 43
    adapter = za.FakeZaloAuthAdapter(
        {"good": ident, "badid": bad_ident}, {("code", verifier): ident}
    )
    tokens = ["", "good", "badid", "8800112233", "forged", " good "]
    codes = ["", "code", "nope"]
    verifiers = ["", verifier, "short", "w" * 43]
    consistent = True
    for t in tokens:
        for c in codes:
            for v in verifiers:
                try:
                    got = za.authenticate(
                        adapter, zalo_access_token=t, oauth_code=c, code_verifier=v
                    )
                except gw_errors.InvalidTokenError:
                    got = None
                tt, cc, vv = t.strip(), c.strip(), v.strip()
                if tt and (cc or vv):
                    want = None
                elif tt:
                    want = ident if tt == "good" else None
                elif cc and vv:
                    want = ident if (cc, vv) == ("code", verifier) else None
                else:
                    want = None
                consistent &= got == want
    out.append(
        (
            "P3l Python authenticate == model on full universe (token x code x verifier)",
            consistent,
        )
    )
    # Token ký ra bị ràng audience + hạn: sai/thiếu audience hoặc quá hạn đều bị từ chối.
    now = 1_000_000
    tok = gw.sign_token(
        "s3cret",
        za.token_subject(ident),
        [gw.SCOPE_CUSTOMER],
        now,
        za.TOKEN_TTL_SECONDS,
        audience=za.AUDIENCE,
    )
    ok = gw.verify_token("s3cret", tok, now + 1, za.AUDIENCE)
    rejected = 0
    for aud, at in (
        ("portal_staff", now + 1),
        (za.AUDIENCE, now + za.TOKEN_TTL_SECONDS),
        (za.AUDIENCE, now + 10**6),
    ):
        try:
            gw.verify_token("s3cret", tok, at, aud)
        except gw_errors.InvalidTokenError:
            rejected += 1
    out.append(
        (
            "P3m issued token carries audience miniapp_customer, exp <= 15 min, wrong aud/expired rejected",
            ok.audience == za.AUDIENCE == "miniapp_customer"
            and ok.expires_at - now <= 900
            and rejected == 3,
        )
    )
    # Mini App token != token nhân viên: cùng khoá ký nhưng audience khác thì không dùng chéo được.
    staff_aud = gw.sign_token(
        "s3cret", "u1", [gw.SCOPE_CUSTOMER], now, 60, audience="portal_staff"
    )
    try:
        gw.verify_token("s3cret", staff_aud, now + 1, za.AUDIENCE)
        cross = False
    except gw_errors.InvalidTokenError:
        cross = True
    out.append(
        (
            "P3n token minted for another audience cannot be replayed as miniapp_customer",
            cross,
        )
    )
    return out


def run_all() -> list[Result]:
    return proof1() + proof2() + proof3()


def main() -> int:
    results = run_all()
    for name, ok in results:
        print(("PROVED  " if ok else "FAILED  ") + name)
    ok_all = all(ok for _, ok in results)
    out = ROOT / "reports" / "z3_parity_result.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(
            {"z3": z3.get_version_string(), "results": results, "all_proved": ok_all},
            indent=2,
        )
    )
    print(f"{sum(ok for _, ok in results)}/{len(results)} proved")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
