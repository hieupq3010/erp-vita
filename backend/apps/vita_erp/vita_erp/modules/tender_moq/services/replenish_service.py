"""Cấu hình Min/Max/Lead Time/MOQ theo mặt hàng + "AI Gợi ý Min/Max" (thống kê nhu cầu 12 tuần, có thể áp dụng)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain.forecast_minmax import MTO, MTS
from ..domain.minmax_suggest import DEFAULT_Z, MIN_WEEKS, MinMaxSuggestion, suggest_min_max
from . import common as c
from . import demand_service
from .logic import parse_date, to_dec

STRATEGIES = (MTS, MTO)
_RULE_FIELDS = [
    "name",
    "item",
    "warehouse",
    "strategy",
    "reorder_level",
    "max_qty",
    "lead_production",
    "lead_transit_sea",
    "lead_transit_air",
    "lead_customs_qc",
    "lead_buffer",
    "required_date",
    "moq_qty",
    "supplier",
    "service_level_z",
    "ai_suggested_min",
    "ai_suggested_max",
    "department",
    "branch",
    "owner",
]


def _suggest(rule: Any) -> tuple[MinMaxSuggestion | None, str]:
    weekly = c.weekly_history(rule.item)
    lt, _ = c.lead_times_of(rule)
    z = to_dec(rule.service_level_z) if to_dec(rule.service_level_z) > 0 else DEFAULT_Z
    sug = suggest_min_max(weekly, lt.sea, z, 30, to_dec(rule.moq_qty))
    if sug is None:
        nonzero = sum(1 for w in weekly if w > 0)
        why = (
            f"Chưa đủ dữ liệu: cần ít nhất {MIN_WEEKS} tuần có nhu cầu (hiện {nonzero})."
            if nonzero < MIN_WEEKS
            else "Nhu cầu trung bình bằng 0 nên không đề xuất."
        )
        return None, why
    return sug, ""


def board() -> dict[str, Any]:
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    rules = c.visible_rows(
        frappe.get_all(c.RULE, fields=_RULE_FIELDS, order_by="item asc", limit_page_length=500)
    )
    names = c.item_names(r.item for r in rules)
    today = c.today()
    rows: list[dict[str, Any]] = []
    for r in rules:
        parts = demand_service.forecast_parts(r.item)
        fc = demand_service.forecast_of(parts)
        lt, default = c.lead_times_of(r)
        sug, why = _suggest(r)
        light, slack = "NONE", None
        if r.required_date:
            sla = c.evaluate_sla(parse_date(r.required_date), today, lt)
            light, slack = sla.level, sla.slack_sea
        mn, mx = to_dec(r.reorder_level), to_dec(r.max_qty)
        rows.append({
            "name": r.name, "item": r.item, "item_name": names.get(r.item, r.item), "warehouse": r.warehouse or "", "strategy": r.strategy or MTS,
            "min_qty": c.s(mn), "max_qty": c.s(mx), "moq_qty": c.s(to_dec(r.moq_qty)), "supplier": r.supplier or "", "service_level_z": c.s(to_dec(r.service_level_z) or DEFAULT_Z),
            "lead": {"production": int(r.lead_production or 0), "transit_sea": int(r.lead_transit_sea or 0), "transit_air": int(r.lead_transit_air or 0), "customs_qc": int(r.lead_customs_qc or 0), "buffer": int(r.lead_buffer or 0), "default": default, "total_sea": lt.sea, "total_air": lt.air},
            "eligible": c.s(parts["eligible"]), "forecast": c.s(fc), "below_min": r.strategy == MTS and fc < mn,
            "required_date": str(r.required_date)[:10] if r.required_date else None, "light": light, "slack_sea": slack,
            "suggestion": None if sug is None else {"min_qty": c.s(sug.min_qty), "max_qty": c.s(sug.max_qty), "mean_weekly": c.s(sug.mean_weekly.quantize(Decimal("0.01"))), "sigma_weekly": c.s(sug.sigma_weekly.quantize(Decimal("0.01"))), "safety_stock": c.s(sug.safety_stock), "weeks": sug.weeks, "changed": sug.min_qty != mn or sug.max_qty != mx},
            "suggestion_note": why,
            "can_write": c.allowed(c.MODULE, "write", r),
        })  # fmt: skip
    have = {r.item for r in rules}
    cand = [
        i
        for i in frappe.get_all(c.TENDER_ITEM, pluck="item", limit_page_length=2000)
        if i not in have
    ]
    cn = c.item_names(cand)
    return {
        "rules": rows, "candidates": [{"item": i, "item_name": cn.get(i, i)} for i in sorted(set(cand))],
        "caps": {"write": c.allowed(c.MODULE, "write")},
    }  # fmt: skip


def save_rule(item: str, strategy: str = MTS, reorder_level: Any = 0, max_qty: Any = 0, warehouse: str = "", lead_production: Any = 0, lead_transit_sea: Any = 0, lead_transit_air: Any = 0, lead_customs_qc: Any = 0, lead_buffer: Any = 0, required_date: str = "", moq_qty: Any = 0, supplier: str = "", service_level_z: Any = 0) -> dict[str, Any]:  # fmt: skip
    check(c.MODULE, "write", c.rbac.Record(owner=frappe.session.user))
    item = item.strip()
    if not item:
        raise InvalidArgumentError("Mặt hàng bắt buộc.")
    if strategy not in STRATEGIES:
        raise InvalidArgumentError("Chiến lược không hợp lệ (MTS_MIN_MAX hoặc MTO_TENDER).")
    lv, mx, moq, z = (
        to_dec(reorder_level),
        to_dec(max_qty),
        to_dec(moq_qty),
        to_dec(service_level_z),
    )
    if lv < 0 or mx < lv:
        raise InvalidArgumentError("Mức tối đa phải >= mức tối thiểu >= 0.")
    if moq < 0 or z < 0:
        raise InvalidArgumentError("MOQ và hệ số dịch vụ không được âm.")
    leads = {
        k: int(to_dec(v))
        for k, v in (
            ("lead_production", lead_production),
            ("lead_transit_sea", lead_transit_sea),
            ("lead_transit_air", lead_transit_air),
            ("lead_customs_qc", lead_customs_qc),
            ("lead_buffer", lead_buffer),
        )
    }
    if any(v < 0 for v in leads.values()):
        raise InvalidArgumentError("Lead time không được âm.")
    vals = {"item": item, "warehouse": warehouse, "strategy": strategy, "reorder_level": float(lv), "max_qty": float(mx), **leads, "required_date": required_date or None, "moq_qty": float(moq), "supplier": supplier.strip(), "service_level_z": float(z)}  # fmt: skip
    old = frappe.db.get_value(c.RULE, {"item": item, "warehouse": warehouse}, "name")
    if old:
        doc = frappe.get_doc(c.RULE, old)
        check(c.MODULE, "write", c.rec_of(doc))
        doc.update(vals)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": c.RULE, **vals})
        doc.insert(ignore_permissions=True)
    write_audit(c.RULE, doc.name, "save_rule", {"min": str(lv), "max": str(mx)})
    return {"name": doc.name}


def _rule(name: str) -> Any:
    try:
        return frappe.get_doc(c.RULE, name)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"quy tắc {name} không tồn tại") from e


def simulate_suggestion(rule: str) -> dict[str, Any]:
    """Không ghi DB: gợi ý Min/Max hiện tại của một quy tắc."""
    r = _rule(rule)
    check(c.MODULE, "read", c.rec_of(r))
    sug, why = _suggest(r)
    if sug is None:
        return {"simulated": True, "suggestion": None, "note": why}
    return {
        "simulated": True,
        "suggestion": {
            "min_qty": c.s(sug.min_qty),
            "max_qty": c.s(sug.max_qty),
            "weeks": sug.weeks,
        },
        "note": "",
    }


def apply_suggestion(rule: str) -> dict[str, Any]:
    """Áp dụng gợi ý: server TÍNH LẠI (không tin số từ client), ghi Min/Max và dấu vết gợi ý."""
    r = _rule(rule)
    check(c.MODULE, "write", c.rec_of(r))
    sug, why = _suggest(r)
    if sug is None:
        raise InvalidArgumentError(why)
    old = (to_dec(r.reorder_level), to_dec(r.max_qty))
    r.db_set(
        {
            "reorder_level": float(sug.min_qty),
            "max_qty": float(sug.max_qty),
            "ai_suggested_min": float(sug.min_qty),
            "ai_suggested_max": float(sug.max_qty),
        }
    )
    write_audit(
        c.RULE,
        rule,
        "apply_suggestion",
        {"old": [str(x) for x in old], "new": [str(sug.min_qty), str(sug.max_qty)]},
    )
    return {
        "name": rule,
        "min_qty": c.s(sug.min_qty),
        "max_qty": c.s(sug.max_qty),
        "previous": {"min_qty": c.s(old[0]), "max_qty": c.s(old[1])},
    }
