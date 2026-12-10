"""Phễu nâng cao: mục tiêu quý/tháng, chuyển bước 365 ngày, tỷ lệ thắng 12 tháng, Deal đứng yên.

Mọi dòng deal/sự kiện đi qua Data Scope (`action_predicate`): `scope_all` chỉ mở rộng trong phạm vi
người gọi được đọc, không bao giờ lộ chéo phạm vi. Tiền/tỷ lệ là Decimal, trả về dạng chuỗi.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import action_predicate, check, write_audit

from ..domain import deal as dl
from ..domain import funnel as fn

MODULE = "mod_crm"
DEAL = "Vita Deal"
TARGET = "Vita Sales Target"
_SCAN_MAX = 5000
_EVENT_MAX = 20000
_FIELDS = ["name", "title", "pipeline", "stage", "stage_since", "amount", "probability", "status",
           "sales_person", "is_deleted", "owner", "department", "branch"]  # fmt: skip


def _as_date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def visible_deals(scope_all: bool) -> list[dict[str, Any]]:
    """Mọi deal còn sống trong Data Scope; không `scope_all` -> chỉ deal của chính người gọi."""
    allow = action_predicate(MODULE, "read")
    rows = frappe.get_all(DEAL, fields=_FIELDS, limit_page_length=_SCAN_MAX)
    me = frappe.session.user
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("is_deleted") or not allow(
            rbac.Record(
                owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")
            )
        ):
            continue
        if not scope_all and r.get("sales_person") != me:
            continue
        out.append(r)
    return out


def _stage_events(deals: list[dict[str, Any]]) -> list[fn.StageEvent]:
    """Sự kiện chuyển bước từ audit `stage` (và `auto_close_sla` = Thua) của các deal đã lọc scope."""
    pipeline_of = {str(d["name"]): str(d["pipeline"]) for d in deals}
    if not pipeline_of:
        return []
    rows = frappe.get_all(
        "Comment",
        filters={"reference_doctype": DEAL, "comment_type": "Info"},
        fields=["reference_name", "content", "creation"],
        limit_page_length=_EVENT_MAX,
    )
    out: list[fn.StageEvent] = []
    for r in rows:
        name = str(r.get("reference_name") or "")
        if name not in pipeline_of:
            continue
        try:
            body = json.loads(str(r.get("content") or ""))
        except ValueError:
            continue
        if not isinstance(body, dict):
            continue
        action, detail = body.get("vita_audit"), body.get("detail") or {}
        when = _as_date(r.get("creation"))
        if when is None:
            continue
        if action == "stage" and detail.get("from") and detail.get("to"):
            out.append(
                fn.StageEvent(name, pipeline_of[name], str(detail["from"]), str(detail["to"]), when)
            )
        elif action == "auto_close_sla" and detail.get("from"):
            out.append(fn.StageEvent(name, pipeline_of[name], str(detail["from"]), dl.LOST, when))
    return out


def _targets(people: set[str]) -> list[dict[str, Any]]:
    if not people:
        return []
    return frappe.get_all(
        TARGET,
        filters={"sales_person": ["in", sorted(people)]},
        fields=["name", "sales_person", "period_type", "year", "period_index", "amount"],
        limit_page_length=2000,
    )


def advanced(scope_all: bool, today: date | None = None) -> dict[str, Any]:
    """Phần mở rộng của `crm.funnel`: quý hiện tại, bảng theo sale, chuyển bước, tỷ lệ thắng, đứng yên."""
    check(MODULE, "read")
    now = today or date.today()
    year, quarter = fn.quarter_of(now)
    deals = visible_deals(scope_all)
    me = frappe.session.user
    people = {str(d.get("sales_person") or "") for d in deals} | {me}
    tgt_rows = _targets({p for p in people if p})
    by_person: dict[str, list[fn.Target]] = {}
    for t in tgt_rows:
        by_person.setdefault(str(t["sales_person"]), []).append(
            fn.Target(
                str(t["period_type"]),
                int(t["year"]),
                int(t.get("period_index") or 0),
                Decimal(str(t["amount"] or 0)),
            )
        )
    q_target = {p: fn.quarter_target(ts, year, quarter) for p, ts in by_person.items()}
    sales = fn.sale_rows(deals, {p: v[0] for p, v in q_target.items()}, now)
    sales = [s for s in sales if scope_all or s.sales_person == me]
    own_target = q_target.get(me, (None, ""))
    events = _stage_events(deals)
    conversion: list[dict[str, Any]] = []
    for pipe in dl.PIPELINES:
        open_by: dict[str, int] = {}
        for d in deals:
            if d["pipeline"] == pipe and d["status"] == "Open":
                open_by[d["stage"]] = open_by.get(d["stage"], 0) + 1
        if not any(e.pipeline == pipe for e in events) and not open_by:
            continue
        conversion.append({"pipeline": pipe, "stages": [
            {"stage": r.stage, "advanced": r.advanced, "lost": r.lost, "pending": r.pending,
             "rate": None if r.rate is None else str(r.rate)} for r in fn.stage_conversion(pipe, events, open_by, now)]})  # fmt: skip
    closed = [
        (str(d["status"]), c)
        for d in deals
        if d["status"] in ("Won", "Lost") and (c := _as_date(d.get("stage_since")))
    ]
    wr = fn.win_rate(closed, now)
    stalled = fn.stalled_deals(deals, now)
    return {
        "quarter": {
            "year": year,
            "q": quarter,
            "target": _opt(own_target[0]),
            "source": own_target[1],
        },
        "sales": [_sale_json(s) for s in sales],
        "conversion": conversion,
        "win_rate": {"won": wr.won, "lost": wr.lost, "rate": _opt(wr.rate)},
        "stalled": {
            "days": fn.STALLED_DAYS,
            "count": len(stalled),
            "items": [_stalled_json(s) for s in stalled[:50]],
        },
    }


def _opt(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def _sale_json(s: fn.SaleRow) -> dict[str, Any]:
    return {"sales_person": s.sales_person, "target": _opt(s.target), "signed": str(s.signed), "weighted": str(s.weighted),
            "coverage": _opt(s.coverage), "open_deals": s.open_deals, "stalled": s.stalled}  # fmt: skip


def _stalled_json(s: fn.StalledDeal) -> dict[str, Any]:
    return {
        "name": s.name,
        "title": s.title,
        "stage": s.stage,
        "sales_person": s.sales_person,
        "amount": str(s.amount),
        "days": s.days,
    }


def set_sales_target(
    sales_person: str, period_type: str, year: int, index: int, amount: Any
) -> dict[str, Any]:
    """Đặt/đổi mục tiêu (upsert theo người + kỳ). Cần quyền `approve` (quản lý), có audit."""
    check(MODULE, "approve")
    try:
        value = Decimal(str(amount))
    except ArithmeticError:
        raise InvalidArgumentError("Số tiền mục tiêu không hợp lệ") from None
    t = fn.validate_target(period_type, int(year), int(index), value)
    person = str(sales_person or "").strip()
    if not person or not frappe.db.exists("User", person):
        raise InvalidArgumentError("Người dùng không tồn tại")
    existing = frappe.db.get_value(
        TARGET,
        {"sales_person": person, "period_type": t.period, "year": t.year, "period_index": t.index},
        "name",
    )
    if existing:
        frappe.db.set_value(TARGET, existing, "amount", str(t.amount))
        name = str(existing)
    else:
        doc = frappe.get_doc({"doctype": TARGET, "sales_person": person, "period_type": t.period, "year": t.year,
                              "period_index": t.index, "amount": str(t.amount)})  # fmt: skip
        doc.insert()
        name = str(doc.name)
    write_audit(
        TARGET,
        name,
        "set_target",
        {
            "person": person,
            "period": t.period,
            "year": t.year,
            "index": t.index,
            "amount": str(t.amount),
        },
    )
    return {"name": name, "sales_person": person, "period_type": t.period, "year": t.year, "period_index": t.index, "amount": str(t.amount)}  # fmt: skip


def list_sales_targets(year: int | None = None) -> list[dict[str, Any]]:
    """Mục tiêu của những người trong Data Scope của người gọi (deal đọc được + chính mình)."""
    check(MODULE, "read")
    people = {str(d.get("sales_person") or "") for d in visible_deals(True)} | {frappe.session.user}
    rows = _targets({p for p in people if p})
    y = int(year) if year else date.today().year
    return [
        {"name": r["name"], "sales_person": r["sales_person"], "period_type": r["period_type"],
         "year": int(r["year"]), "period_index": int(r.get("period_index") or 0), "amount": str(r["amount"] or 0)}
        for r in rows if int(r["year"]) == y
    ]  # fmt: skip
