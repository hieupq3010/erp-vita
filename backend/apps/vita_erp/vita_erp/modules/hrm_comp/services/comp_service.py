"""Dịch vụ lương thưởng: rule cấu hình (có hiệu lực theo ngày), chạy lương idempotent, chốt kỳ."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import ApprovalError, InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import can, check, write_audit
from vita_erp.vita_core.rbac import Record

from ..domain import compensation as comp
from . import common as c

D = Decimal


def _rules_on(on: date, position: str | None) -> list[comp.Rule]:
    rows = frappe.get_all(c.RULE, fields=["definition"])
    rules = [comp.rule_from_dict(json.loads(r.definition)) for r in rows]
    return comp.select_effective(rules, on, position)


def save_rule(definition: dict[str, Any]) -> dict[str, Any]:
    """Rule mới = bản mới theo (mã, ngày hiệu lực); không sửa đè bản cũ."""
    check(c.M, "write")
    rule = comp.rule_from_dict(definition)  # validate
    key = f"{rule.code}@{rule.effective_from.isoformat()}"
    if frappe.db.exists(c.RULE, key):
        raise InvalidArgumentError("rule version already exists; use a new effective_from")
    frappe.get_doc({
        "doctype": c.RULE, "rule_key": key, "code": rule.code,
        "effective_from": rule.effective_from.isoformat(), "definition": c.dumps(definition),
    }).insert()  # fmt: skip
    write_audit(c.RULE, key, "create", {"code": rule.code})
    return {"rule_key": key}


def _require_comp_staff(*extra: str) -> None:
    """Quy tắc lương/mô phỏng lộ công thức thu nhập: chỉ người có `view_cost_margin`, `write` hoặc `approve`
    của module (nhân viên thường chỉ có `read` để xem phiếu thu nhập của chính mình)."""
    if any(can(c.M, a) for a in ("view_cost_margin", "write", "approve", *extra)):
        return
    check(c.M, "view_cost_margin")  # ném 403 chuẩn


def list_rules(on: str | None = None) -> list[dict[str, Any]]:
    check(c.M, "read")
    _require_comp_staff("create")
    when = date.fromisoformat(on) if on else date.today()
    return [
        {"code": r.code, "kind": r.kind.value, "effective_from": r.effective_from.isoformat(),
         "metric": r.metric, "positions": sorted(r.positions), "manual": r.manual}
        for r in _rules_on(when, None)
    ]  # fmt: skip


def rule_versions() -> list[dict[str, Any]]:
    """Mọi phiên bản quy tắc (mã + ngày hiệu lực) kèm định nghĩa đầy đủ: nguồn của màn Soạn quy tắc."""
    check(c.M, "read")
    _require_comp_staff("create")
    today = date.today()
    rows = frappe.get_all(c.RULE, fields=["rule_key", "code", "effective_from", "definition"])
    out: list[dict[str, Any]] = []
    for r in sorted(rows, key=lambda x: (str(x.code), str(x.effective_from)), reverse=False):
        d = json.loads(r.definition)
        rule = comp.rule_from_dict(d)
        out.append({
            "rule_key": r.rule_key, "code": r.code, "kind": rule.kind.value,
            "effective_from": rule.effective_from.isoformat(), "metric": rule.metric,
            "positions": sorted(rule.positions), "manual": rule.manual, "definition": d,
            "metrics": sorted(comp.rule_metrics(rule)),
            "in_effect": rule.effective_from <= today,
        })  # fmt: skip
    return out


def simulate_employee(
    period: str, position: str | None, base_salary: Any, metrics: Any,
    manual_lines: Any = None, pit: Any = 0, draft_rule: Any = None,
) -> dict[str, Any]:  # fmt: skip
    """Mô phỏng thu nhập 1 nhân viên giả định (không ghi DB, không cần hồ sơ nhân viên).

    Chỉ người có `view_cost_margin` (công thức thu nhập là dữ liệu nhạy cảm). `draft_rule` là rule
    đang soạn: thay bản cùng mã trong tập rule hiệu lực để xem trước tác động trước khi lưu."""
    check(c.M, "view_cost_margin")
    year, month = c.parse_period(period)
    on = date(year, month, 1)
    pos = (position or "").strip() or None
    rules = _rules_on(on, pos)
    draft = (
        comp.rule_from_dict(json.loads(draft_rule) if isinstance(draft_rule, str) else draft_rule)
        if draft_rule
        else None
    )
    if draft is not None and draft.effective_from > on:
        draft = replace(
            draft, effective_from=on
        )  # xem trước như thể đã có hiệu lực trong kỳ mô phỏng
    if draft is not None and pos is not None and draft.positions and pos not in draft.positions:
        draft = None  # rule nháp không áp dụng cho vị trí này: chỉ mô phỏng các rule còn lại
    rules = comp.with_draft_rule(rules, draft)
    sheet, traces = comp.simulate_income(
        "SIMULATION", D(str(base_salary or 0)), rules, _metrics(metrics),
        manual_lines=_metrics(manual_lines), pit=D(str(pit or 0)),
    )  # fmt: skip
    return {
        "period": period, "position": pos or "", "base_salary": str(sheet.base_salary),
        "gross": str(sheet.gross), "pit": str(sheet.pit), "net": str(sheet.net), "held": str(sheet.held),
        "lines": [{"code": ln.code, "paid": str(ln.paid), "held": str(ln.held), "manual": ln.manual} for ln in sheet.lines],
        "trace": [
            {"code": t.code, "gates_ok": t.gates_ok, "failed_gates": list(t.failed_gates),
             "multiplier": str(t.multiplier), "disposition": t.disposition.value}
            for t in traces
        ],
        "metrics_used": sorted({m for r in rules for m in comp.rule_metrics(r)}),
        "draft_applied": draft is not None,
    }  # fmt: skip


def _metrics(raw: Any) -> dict[str, Decimal]:
    data: dict[str, Any] = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    return {str(k): D(str(v)) for k, v in data.items()}


def _sheet(
    employee: str, period: str, base: Decimal, metrics: dict[str, Decimal],
    manual: dict[str, Decimal], pit: Decimal,
) -> comp.IncomeSheet:  # fmt: skip
    year, month = c.parse_period(period)
    row = c.employee_row(employee)
    rules = _rules_on(date(year, month, 1), str(row.designation or "") or None)
    return comp.compute_income(employee, base, rules, metrics, manual_lines=manual, pit=pit)


def _inputs(rows: Any) -> dict[str, dict[str, Any]]:
    data: Any = json.loads(rows) if isinstance(rows, str) else rows
    out: dict[str, dict[str, Any]] = {}
    for r in data or []:
        out[str(r["employee"])] = dict(r)
    return out


def _to_json(s: comp.IncomeSheet) -> str:
    return c.dumps(
        [{"code": ln.code, "paid": str(ln.paid), "held": str(ln.held), "manual": ln.manual}
         for ln in s.lines]
    )  # fmt: skip


def simulate_run(period: str, rows: Any, company_metrics: Any = None) -> dict[str, Any]:
    """Không ghi DB. `rows`: [{employee, base_salary, metrics?, manual_lines?, pit?}]."""
    check(c.M, "read")
    _require_comp_staff("create")  # HR chạy kỳ lương (create) phải mô phỏng được
    shared = _metrics(company_metrics)
    sheets: list[comp.IncomeSheet] = []
    for emp, r in _inputs(rows).items():
        sheets.append(
            _sheet(emp, period, D(str(r.get("base_salary", 0))), {**shared, **_metrics(r.get("metrics"))},
                   _metrics(r.get("manual_lines")), D(str(r.get("pit", 0))))
        )  # fmt: skip
    t = comp.run_totals(sheets)
    return {
        "period": period,
        "totals": {"gross": str(t.gross), "pit": str(t.pit), "net": str(t.net),
                   "held": str(t.held), "employees": t.employees},
        "sheets": [{"employee": s.employee, "gross": str(s.gross), "net": str(s.net),
                    "held": str(s.held), "lines": json.loads(_to_json(s))} for s in sheets],
    }  # fmt: skip


def run_period(period: str, rows: Any, company_metrics: Any = None) -> dict[str, Any]:
    """Chạy lương idempotent theo (kỳ, nhân viên): mới thì tạo, chưa chốt thì tính lại (giữ dòng
    nhập tay), đã chốt thì bỏ qua."""
    check(c.M, "create")
    c.parse_period(period)
    shared = _metrics(company_metrics)
    inputs = _inputs(rows)
    existing = {
        str(r.run_key): str(r.status)
        for r in frappe.get_all(
            c.RUN,
            filters={"period": period, "employee": ["in", list(inputs)]},
            fields=["run_key", "status"],
        )
    }
    plan = comp.plan_run(period, list(inputs), existing)
    for emp in (*plan.create, *plan.recompute):
        key = comp.run_key(period, emp)
        r = inputs[emp]
        manual = _metrics(r.get("manual_lines"))
        if emp in plan.recompute:  # giữ dòng nhập tay đã có
            old = frappe.get_doc(c.RUN, key, for_update=True)
            comp.assert_run_open(str(old.status))
            manual = {**_metrics(old.manual_lines), **manual}
        metrics = {**shared, **_metrics(r.get("metrics"))}
        s = _sheet(
            emp, period, D(str(r.get("base_salary", 0))), metrics, manual, D(str(r.get("pit", 0)))
        )
        values = {
            "period": period, "employee": emp, "status": "OPEN", "base_salary": str(s.base_salary),
            "gross": str(s.gross), "pit": str(s.pit), "net": str(s.net), "held": str(s.held),
            "lines": _to_json(s), "metrics": c.dumps({k: str(v) for k, v in metrics.items()}),
            "manual_lines": c.dumps({k: str(v) for k, v in manual.items()}),
        }  # fmt: skip
        if emp in plan.recompute:
            doc = frappe.get_doc(c.RUN, key)
            doc.update(values)
            doc.save()
        else:
            frappe.get_doc({"doctype": c.RUN, "run_key": key, **values}).insert()
    write_audit(
        c.RUN, period, "run", {"created": len(plan.create), "recomputed": len(plan.recompute)}
    )
    return {"period": period, "created": list(plan.create), "recomputed": list(plan.recompute),
            "skipped_closed": list(plan.skipped_closed)}  # fmt: skip


def close_run(period: str) -> dict[str, Any]:
    """Chốt bảng lương kỳ: người tạo không tự duyệt cấp cuối của chính mình (check approve)."""
    c.parse_period(period)
    rows = frappe.get_all(c.RUN, filters={"period": period}, fields=["name", "owner", "status"])
    if not rows:
        raise NotFoundError("comp run")
    for r in rows:
        check(c.M, "approve", Record(owner=str(r.owner)))
    n = 0
    for r in rows:
        if str(r.status) == "OPEN":
            doc = frappe.get_doc(c.RUN, r.name, for_update=True)
            doc.status = "CLOSED"
            doc.save()
            n += 1
    write_audit(c.RUN, period, "close", {"lines": n})
    return {"period": period, "closed": n}


def get_run(period: str) -> dict[str, Any]:
    """Bảng thu nhập tháng: số liệu lương là nhạy cảm -> cần `view_cost_margin`."""
    check(c.M, "view_cost_margin")
    c.parse_period(period)
    rows = frappe.get_all(
        c.RUN, filters={"period": period},
        fields=["employee", "status", "base_salary", "gross", "pit", "net", "held", "lines"],
    )  # fmt: skip
    sheets = [
        {"employee": r.employee, "status": r.status, "base_salary": str(r.base_salary),
         "gross": str(r.gross), "pit": str(r.pit), "net": str(r.net), "held": str(r.held),
         "lines": json.loads(r.lines or "[]")}
        for r in rows
    ]  # fmt: skip
    total_net = sum((D(str(s["net"])) for s in sheets), D(0))
    return {"period": period, "sheets": sheets, "total_net": str(total_net)}


def my_income(period: str) -> dict[str, Any]:
    """Nhân viên tự xem bảng thu nhập của mình (không cần quyền xem toàn bộ)."""
    c.parse_period(period)
    me = c.current_employee()
    if me is None:
        raise ApprovalError("no active employee for current user")
    row = c.employee_row(me)
    check(c.M, "read", Record(owner=str(row.user_id or frappe.session.user)))
    key = comp.run_key(period, me)
    if not frappe.db.exists(c.RUN, key):
        raise NotFoundError("comp run line")
    doc = frappe.get_doc(c.RUN, key)
    return {"period": period, "status": doc.status, "gross": str(doc.gross), "pit": str(doc.pit),
            "net": str(doc.net), "lines": json.loads(doc.lines or "[]")}  # fmt: skip
