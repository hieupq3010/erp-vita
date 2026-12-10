"""Động cơ lương thưởng theo rule cấu hình (dữ liệu, không hardcode). Decimal, tiền VND làm tròn 0.

Một Rule = (mã, loại, metric, hiệu lực từ ngày, vị trí áp dụng, tham số, điều kiện/gate).
Số liệu đầu vào là `metrics` (doanh số, EBT, T = tháng kể từ comp_start_month...), do service nạp.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, cast

from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.money import largest_remainder, quantize

from .errors import CompRuleError, CompRunClosedError

ZERO = Decimal(0)
HUNDRED = Decimal(100)
_OPS = ("<", "<=", ">", ">=", "==")


class RuleKind(str, Enum):
    PERCENT = "PERCENT"  # metric x rate%
    TIERED = "TIERED"  # lũy tiến từng phần theo `tiers` (rate None = dùng mix)
    BRACKET = "BRACKET"  # số tiền cố định theo bậc của metric (cận trên loại trừ)
    FIXED = "FIXED"  # số tiền cố định
    PER_UNIT = "PER_UNIT"  # metric x số tiền mỗi đơn vị


class Disposition(str, Enum):
    PAY = "PAY"
    HOLD = "HOLD"  # giữ lại/ghi nhận treo
    CUT = "CUT"  # cắt


@dataclass(frozen=True)
class Gate:
    metric: str
    op: str
    value: Decimal

    def holds(self, metrics: Mapping[str, Decimal]) -> bool:
        m = metrics.get(self.metric, ZERO)
        return {
            "<": m < self.value, "<=": m <= self.value, ">": m > self.value,
            ">=": m >= self.value, "==": m == self.value,
        }[self.op]  # fmt: skip


@dataclass(frozen=True)
class Tier:
    upto: Decimal | None  # None = bậc cuối
    value: Decimal | None  # TIERED: rate%; BRACKET: số tiền; multiplier: hệ số; None (TIERED) = mix


@dataclass(frozen=True)
class DispositionTier:
    upto: Decimal | None  # cận trên bao gồm (<=)
    disposition: Disposition


@dataclass(frozen=True)
class Rule:
    code: str
    kind: RuleKind
    effective_from: date
    metric: str = ""
    positions: frozenset[str] = frozenset()  # rỗng = mọi vị trí
    rate: Decimal = ZERO  # PERCENT: %, PER_UNIT: tiền/đơn vị, FIXED: số tiền
    tiers: tuple[Tier, ...] = ()
    mix: tuple[tuple[str, Decimal], ...] = ()  # (metric, rate%) cho TIERED có Tier.value None
    mix_total_metric: str = ""
    metric_min: Decimal | None = None  # metric = max(metric, metric_min)
    floor: Decimal | None = None
    floor_gates: tuple[Gate, ...] = ()  # sàn chỉ áp dụng khi các gate đúng
    cap: Decimal | None = None
    gates: tuple[Gate, ...] = ()  # tất cả đúng mới được nhận, sai -> 0
    multiplier_metric: str = ""
    multiplier_tiers: tuple[Tier, ...] = ()  # cận trên loại trừ (<)
    disposition_metric: str = ""
    disposition_tiers: tuple[DispositionTier, ...] = ()
    manual: bool = False  # nhập tay (kế toán), không tự tính


@dataclass(frozen=True)
class RuleResult:
    code: str
    paid: Decimal
    held: Decimal

    @property
    def total(self) -> Decimal:
        return self.paid + self.held


def _vnd(x: Decimal) -> Decimal:
    return quantize(x, 0)


def validate_rule(r: Rule) -> None:
    if not r.code:
        raise CompRuleError("code required")
    for g in (*r.gates, *r.floor_gates):
        if g.op not in _OPS:
            raise CompRuleError(f"bad gate op {g.op}")
    if r.kind is RuleKind.PERCENT and not r.metric:
        raise CompRuleError("PERCENT needs metric")
    if r.kind in (RuleKind.TIERED, RuleKind.BRACKET):
        if not r.tiers or r.tiers[-1].upto is not None:
            raise CompRuleError("tiers must end with an open-ended tier")
        bounds = [t.upto for t in r.tiers[:-1]]
        if any(b is None for b in bounds) or [b for b in bounds if b is not None] != sorted(
            b for b in bounds if b is not None
        ):
            raise CompRuleError("tier bounds must be ascending")
    if r.kind is RuleKind.TIERED and any(t.value is None for t in r.tiers) and not r.mix:
        raise CompRuleError("mix required when a tier has no rate")
    if r.floor is not None and r.cap is not None and r.floor > r.cap:
        raise CompRuleError("floor > cap")
    if r.rate < 0:
        raise CompRuleError("rate must be >= 0")


def _metric(r: Rule, metrics: Mapping[str, Decimal]) -> Decimal:
    v = metrics.get(r.metric, ZERO)
    return max(v, r.metric_min) if r.metric_min is not None else v


def _mix_rate(r: Rule, metrics: Mapping[str, Decimal]) -> Decimal:
    total = metrics.get(r.mix_total_metric, ZERO)
    if total <= 0:
        return ZERO
    return sum((metrics.get(m, ZERO) * rt for m, rt in r.mix), ZERO) / total


def _tiered(r: Rule, metrics: Mapping[str, Decimal]) -> Decimal:
    x = max(_metric(r, metrics), ZERO)
    lower = ZERO
    out = ZERO
    for t in r.tiers:
        hi = x if t.upto is None else min(x, t.upto)
        size = max(hi - lower, ZERO)
        rate = _mix_rate(r, metrics) if t.value is None else t.value
        out += size * rate / HUNDRED
        if t.upto is None or x <= t.upto:
            break
        lower = t.upto
    return out


def _bracket(r: Rule, metrics: Mapping[str, Decimal]) -> Decimal:
    x = _metric(r, metrics)
    for t in r.tiers:
        if t.upto is None or x < t.upto:
            return t.value or ZERO
    return ZERO


def _multiplier(r: Rule, metrics: Mapping[str, Decimal]) -> Decimal:
    if not r.multiplier_tiers:
        return Decimal(1)
    x = metrics.get(r.multiplier_metric, ZERO)
    for t in r.multiplier_tiers:
        if t.upto is None or x < t.upto:
            return t.value if t.value is not None else Decimal(1)
    return Decimal(1)


def _disposition(r: Rule, metrics: Mapping[str, Decimal]) -> Disposition:
    if not r.disposition_tiers:
        return Disposition.PAY
    x = metrics.get(r.disposition_metric, ZERO)
    for t in r.disposition_tiers:
        if t.upto is None or x <= t.upto:
            return t.disposition
    return Disposition.PAY


def evaluate_rule(r: Rule, metrics: Mapping[str, Decimal]) -> RuleResult:
    """Tính một rule: không âm, làm tròn VND; gate sai -> 0; rule `manual` do kế toán nhập."""
    if r.manual or not all(g.holds(metrics) for g in r.gates):
        return RuleResult(r.code, ZERO, ZERO)
    if r.kind is RuleKind.PERCENT:
        raw = _metric(r, metrics) * r.rate / HUNDRED
    elif r.kind is RuleKind.TIERED:
        raw = _tiered(r, metrics)
    elif r.kind is RuleKind.BRACKET:
        raw = _bracket(r, metrics)
    elif r.kind is RuleKind.FIXED:
        raw = r.rate
    else:
        raw = _metric(r, metrics) * r.rate
    raw = max(raw * _multiplier(r, metrics), ZERO)
    if r.floor is not None and all(g.holds(metrics) for g in r.floor_gates):
        raw = max(raw, r.floor)
    if r.cap is not None:
        raw = min(raw, r.cap)
    amount = _vnd(raw)
    disp = _disposition(r, metrics)
    if disp is Disposition.PAY:
        return RuleResult(r.code, amount, ZERO)
    if disp is Disposition.HOLD:
        return RuleResult(r.code, ZERO, amount)
    return RuleResult(r.code, ZERO, ZERO)


def select_effective(rules: Sequence[Rule], on: date, position: str | None = None) -> list[Rule]:
    """Mỗi mã rule lấy bản có `effective_from` lớn nhất <= `on`; lọc theo vị trí."""
    best: dict[str, Rule] = {}
    for r in rules:
        if r.effective_from > on:
            continue
        cur = best.get(r.code)
        if cur is None or r.effective_from > cur.effective_from:
            best[r.code] = r
    return [
        r
        for r in sorted(best.values(), key=lambda x: x.code)
        if position is None or not r.positions or position in r.positions
    ]


# ---- Bảng thu nhập tháng ----


@dataclass(frozen=True)
class IncomeLine:
    code: str
    paid: Decimal
    held: Decimal = ZERO
    manual: bool = False


@dataclass(frozen=True)
class IncomeSheet:
    employee: str
    base_salary: Decimal
    lines: tuple[IncomeLine, ...]
    gross: Decimal
    held: Decimal
    pit: Decimal
    net: Decimal


@dataclass(frozen=True)
class PitParams:
    """Thuế TNCN khấu trừ cho CTV (tham số theo bảng có hiệu lực, không hardcode)."""

    threshold: Decimal = Decimal(5_000_000)
    rate_pct: Decimal = Decimal(10)


def pit_for(
    gross: Decimal,
    params: PitParams,
    *,
    eligible: bool,
    committed_form08: bool = False,
    requested: bool = False,
) -> Decimal:
    """Chỉ Partner CTV/'Xử lý đơn'; chưa cam kết mẫu 08; gross >= ngưỡng hoặc cá nhân yêu cầu."""
    if not eligible or committed_form08 or gross <= 0:
        return ZERO
    if gross >= params.threshold or requested:
        return _vnd(gross * params.rate_pct / HUNDRED)
    return ZERO


def compute_income(
    employee: str,
    base_salary: Decimal,
    rules: Sequence[Rule],
    metrics: Mapping[str, Decimal],
    *,
    manual_lines: Mapping[str, Decimal] | None = None,
    pit: Decimal = ZERO,
) -> IncomeSheet:
    """gross = lương cứng + Σ khoản trả; net = gross - thuế. Dòng nhập tay (manual) được giữ."""
    if base_salary < 0 or pit < 0:
        raise ValueError("base_salary/pit must be >= 0")
    lines: list[IncomeLine] = []
    for r in rules:
        validate_rule(r)
        if r.manual:
            continue
        res = evaluate_rule(r, metrics)
        lines.append(IncomeLine(res.code, res.paid, res.held))
    for code, amount in sorted((manual_lines or {}).items()):
        lines.append(IncomeLine(code, _vnd(amount), ZERO, manual=True))
    paid = sum((ln.paid for ln in lines), ZERO)
    held = sum((ln.held for ln in lines), ZERO)
    gross = _vnd(base_salary) + paid
    assert_invariant(pit <= gross, "comp.pit_le_gross")
    sheet = IncomeSheet(employee, _vnd(base_salary), tuple(lines), gross, held, pit, gross - pit)
    assert_invariant(sheet.gross == sheet.base_salary + paid, "comp.gross_eq_components")
    return sheet


# ---- Chia quỹ / giải ngân (Largest Remainder, tổng khớp tuyệt đối) ----


def split_pool(total: Decimal, weights: Sequence[Decimal]) -> list[Decimal]:
    """Chia `total` (VND nguyên) theo trọng số; Σ phần == total. Trọng số 0 hết -> chia đều."""
    total = _vnd(total)
    if not weights:
        raise ValueError("weights must not be empty")
    w = list(weights) if any(x > 0 for x in weights) else [Decimal(1)] * len(weights)
    scaled = [(x * 10_000).to_integral_value() for x in w]
    parts = largest_remainder(total, scaled, 0)
    assert_invariant(sum(parts, ZERO) == total, "comp.split_conservation")
    return parts


def installments(total_held: Decimal, n: int) -> list[Decimal]:
    """Giải ngân khoản treo thành n kỳ bằng nhau (kỳ đầu nhận phần dư theo Largest Remainder)."""
    if n <= 0:
        raise ValueError("n must be > 0")
    return split_pool(total_held, [Decimal(1)] * n)


# ---- Hoa hồng kênh (Channel Policy) & giữ lại ----


@dataclass(frozen=True)
class CommissionResult:
    base: Decimal
    cap_amount: Decimal
    parts: Mapping[str, Decimal]
    total: Decimal
    company_keep: Decimal


def commission_base(
    grand_total: Decimal,
    ship: Decimal,
    voucher_sold: Decimal,
    company_promo: Decimal,
) -> Decimal:
    """Giá đã gồm thuế: base = max(grand_total - ship - voucher bán + KM công ty chịu, 0)."""
    return max(grand_total - ship - voucher_sold + company_promo, ZERO)


def compute_commission(
    base: Decimal, paid_ratio: Decimal, rates_pct: Mapping[str, Decimal], total_cap_pct: Decimal
) -> CommissionResult:
    """Mỗi khoản = base x paid_ratio x rate/100; tổng làm tròn rồi chia Largest Remainder
    (Σ khoản == tổng); company_keep = max(cap - tổng, 0), cap = base x total_cap/100."""
    if base < 0 or not (ZERO <= paid_ratio <= 1):
        raise ValueError("base >= 0 and 0 <= paid_ratio <= 1 required")
    keys = sorted(rates_pct)
    exact = [base * paid_ratio * rates_pct[k] / HUNDRED for k in keys]
    total = _vnd(sum(exact, ZERO))
    if total == 0:
        values = [ZERO for _ in keys]
    else:
        values = largest_remainder(total, [(x * 10_000).to_integral_value() for x in exact], 0)
    parts = dict(zip(keys, values, strict=True))
    cap_amount = _vnd(base * total_cap_pct / HUNDRED)
    assert_invariant(sum(values, ZERO) == total, "comp.commission_conservation")
    return CommissionResult(base, cap_amount, parts, total, max(cap_amount - total, ZERO))


def ledger_delta(target: Decimal, written: Decimal) -> Decimal:
    """Sổ cái append-only: dòng chênh = mục tiêu - đã ghi; |delta| < 1 thì không ghi (0)."""
    delta = target - written
    return delta if abs(delta) >= 1 else ZERO


def evaluate_hold(
    hold: Decimal,
    *,
    price_violation: bool,
    shares: int,
    min_shares: int,
    enforce_share: bool,
    return_ratio_pct: Decimal,
    max_ratio_pct: Decimal,
    orders: int,
    min_orders: int,
) -> tuple[Decimal, Decimal]:
    """Khoản giữ lại: vi phạm giá -> mất 100%; thiếu lượt chia sẻ -> mất 50%; trả hàng quá ngưỡng
    -> mất 50%; lost = min(tổng, 1). Trả (số được trả, số bị mất)."""
    if price_violation:
        lost = Decimal(1)
    else:
        lost = ZERO
        if enforce_share and shares < min_shares:
            lost += Decimal("0.5")
        if orders >= min_orders and return_ratio_pct >= max_ratio_pct:
            lost += Decimal("0.5")
        lost = min(lost, Decimal(1))
    forfeit = _vnd(hold * lost)
    return hold - forfeit, forfeit


def quarter_coefficient_pct(actual: Decimal, plan: Decimal) -> Decimal:
    """actual/plan x 100 (plan <= 0 -> 0) để đưa vào metric cho multiplier."""
    if plan <= 0:
        return ZERO
    return actual * HUNDRED / plan


# ---- Chạy lương (idempotent theo kỳ + nhân viên) ----


def run_key(period: str, employee: str) -> str:
    return f"{period}::{employee}"


@dataclass(frozen=True)
class RunPlan:
    create: tuple[str, ...]
    recompute: tuple[str, ...]  # đã có, chưa chốt: tính lại (giữ dòng nhập tay)
    skipped_closed: tuple[str, ...]  # đã chốt: không tính lại


def plan_run(period: str, employees: Sequence[str], existing: Mapping[str, str]) -> RunPlan:
    """`existing`: run_key -> status ('OPEN'|'CLOSED'). Mỗi (kỳ, nhân viên) tối đa một dòng."""
    create: list[str] = []
    recompute: list[str] = []
    skipped: list[str] = []
    for emp in dict.fromkeys(employees):  # khử trùng, giữ thứ tự
        status = existing.get(run_key(period, emp))
        if status is None:
            create.append(emp)
        elif status == "CLOSED":
            skipped.append(emp)
        else:
            recompute.append(emp)
    return RunPlan(tuple(create), tuple(recompute), tuple(skipped))


def assert_run_open(status: str) -> None:
    if status == "CLOSED":
        raise CompRunClosedError("run already closed")


@dataclass(frozen=True)
class RunTotals:
    gross: Decimal
    pit: Decimal
    net: Decimal
    held: Decimal
    employees: int


def run_totals(sheets: Sequence[IncomeSheet]) -> RunTotals:
    """Tổng chi lương == tổng thành phần: Σ net == Σ (lương cứng + khoản trả) - Σ thuế."""
    gross = sum((s.gross for s in sheets), ZERO)
    pit = sum((s.pit for s in sheets), ZERO)
    comp = sum((s.base_salary + sum((ln.paid for ln in s.lines), ZERO) for s in sheets), ZERO)
    net = sum((s.net for s in sheets), ZERO)
    assert_invariant(gross == comp and net == gross - pit, "comp.run_total_eq_components")
    return RunTotals(gross, pit, net, sum((s.held for s in sheets), ZERO), len(sheets))


# ---- (De)serialize rule từ dữ liệu cấu hình ----


def _d(v: Any) -> Decimal:
    return Decimal(str(v))


def _opt(v: Any) -> Decimal | None:
    return None if v is None else _d(v)


def _rows(raw: Any) -> list[Mapping[str, Any]]:
    return [cast("Mapping[str, Any]", x) for x in cast("list[Any]", raw or [])]


def _tiers(raw: Any) -> tuple[Tier, ...]:
    return tuple(Tier(_opt(t.get("upto")), _opt(t.get("value"))) for t in _rows(raw))


def _gates(raw: Any) -> tuple[Gate, ...]:
    return tuple(Gate(str(g["metric"]), str(g["op"]), _d(g["value"])) for g in _rows(raw))


def rule_from_dict(d: Mapping[str, Any]) -> Rule:
    r = Rule(
        code=str(d["code"]),
        kind=RuleKind(str(d["kind"])),
        effective_from=date.fromisoformat(str(d["effective_from"])),
        metric=str(d.get("metric") or ""),
        positions=frozenset(str(p) for p in cast("list[Any]", d.get("positions") or [])),
        rate=_d(d.get("rate", 0)),
        tiers=_tiers(d.get("tiers")),
        mix=tuple((str(m["metric"]), _d(m["rate"])) for m in _rows(d.get("mix"))),
        mix_total_metric=str(d.get("mix_total_metric") or ""),
        metric_min=_opt(d.get("metric_min")),
        floor=_opt(d.get("floor")),
        floor_gates=_gates(d.get("floor_gates")),
        cap=_opt(d.get("cap")),
        gates=_gates(d.get("gates")),
        multiplier_metric=str(d.get("multiplier_metric") or ""),
        multiplier_tiers=_tiers(d.get("multiplier_tiers")),
        disposition_metric=str(d.get("disposition_metric") or ""),
        disposition_tiers=tuple(
            DispositionTier(_opt(t.get("upto")), Disposition(str(t["disposition"])))
            for t in _rows(d.get("disposition_tiers"))
        ),
        manual=bool(d.get("manual", False)),
    )
    validate_rule(r)
    return r


# ---- Hỗ trợ màn Cấu hình quy tắc & Mô phỏng ----


def rule_metrics(r: Rule) -> frozenset[str]:
    """Mọi chỉ tiêu (metric) mà rule đọc: để màn Mô phỏng dựng đúng các ô nhập."""
    names: set[str] = {r.metric, r.mix_total_metric, r.multiplier_metric, r.disposition_metric}
    names.update(g.metric for g in (*r.gates, *r.floor_gates))
    names.update(m for m, _ in r.mix)
    return frozenset(n for n in names if n)


def with_draft_rule(rules: Sequence[Rule], draft: Rule | None) -> list[Rule]:
    """Rule nháp thay bản cùng mã (hoặc thêm mới) để xem trước tác động."""
    if draft is None:
        return list(rules)
    validate_rule(draft)
    kept = [r for r in rules if r.code != draft.code]
    return sorted([*kept, draft], key=lambda x: x.code)


@dataclass(frozen=True)
class RuleTrace:
    """Vì sao rule ra số này (cho màn Mô phỏng)."""

    code: str
    gates_ok: bool
    failed_gates: tuple[str, ...]
    multiplier: Decimal
    disposition: Disposition
    paid: Decimal
    held: Decimal


def trace_rule(r: Rule, metrics: Mapping[str, Decimal]) -> RuleTrace:
    failed = tuple(f"{g.metric} {g.op} {g.value}" for g in r.gates if not g.holds(metrics))
    res = evaluate_rule(r, metrics)
    return RuleTrace(
        r.code,
        not failed,
        failed,
        _multiplier(r, metrics),
        _disposition(r, metrics),
        res.paid,
        res.held,
    )


def simulate_income(
    employee: str,
    base_salary: Decimal,
    rules: Sequence[Rule],
    metrics: Mapping[str, Decimal],
    *,
    manual_lines: Mapping[str, Decimal] | None = None,
    pit: Decimal = ZERO,
) -> tuple[IncomeSheet, tuple[RuleTrace, ...]]:
    """Như `compute_income` kèm vết từng rule (không I/O). Tổng dòng == gross - lương cứng."""
    sheet = compute_income(
        employee, base_salary, rules, metrics, manual_lines=manual_lines, pit=pit
    )
    traces = tuple(trace_rule(r, metrics) for r in rules if not r.manual)
    assert_invariant(
        sum((ln.paid for ln in sheet.lines), ZERO) == sheet.gross - sheet.base_salary,
        "comp.simulate_components",
    )
    return sheet, traces
