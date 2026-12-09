"""Lead time SLA và khoá rổ MOQ/co-purchase."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.frappe_api import check

from ..domain.lead_time_sla import evaluate_sla
from ..domain.moq_copurchase import can_lock_pool, moq_met
from .logic import build_lead_times, parse_date, parse_pool_lines, to_dec

MODULE = "mod_tender_moq"
POOL = "Vita Purchase Pool"


def lead_time_status(
    required_date: Any,
    production: Any = 0,
    transit_sea: Any = 0,
    transit_air: Any = 0,
    customs_qc: Any = 0,
    internal_buffer: Any = 0,
    today: Any = None,
) -> dict[str, Any]:
    check(MODULE, "read", rbac.Record(owner=frappe.session.user))
    lt = build_lead_times(production, transit_sea, transit_air, customs_qc, internal_buffer)
    r = evaluate_sla(
        parse_date(required_date), parse_date(today) if today else frappe.utils.getdate(), lt
    )
    return {
        "level": r.level,
        "slack_sea": r.slack_sea,
        "slack_air": r.slack_air,
        "latest_po_sea": r.latest_po_sea.isoformat(),
        "latest_po_air": r.latest_po_air.isoformat(),
        "recommended_mode": r.recommended_mode,
        "needs_exception_approval": r.needs_exception_approval,
        "suggest_extension_request": r.suggest_extension_request,
    }


def lock_pool(
    pool: str,
    total_qty: Any = None,
    total_amount: Any = None,
    lines: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    doc = frappe.get_doc(POOL, pool)
    check(
        MODULE,
        "lock_unlock",
        rbac.Record(owner=doc.owner, department=doc.department, branch=doc.branch),
    )
    if doc.locked:
        return {"name": pool, "locked": True, "reasons": []}
    ok_moq = total_qty is not None and moq_met(
        to_dec(total_qty), to_dec(doc.moq_qty), to_dec(total_amount), to_dec(doc.mov_amount)
    )
    ok, reasons = can_lock_pool(
        doc.pool_type,
        doc.importer_entity_name or "",
        parse_pool_lines(lines),
        ok_moq,
        bool(doc.exception_approved),
    )
    if ok:
        doc.db_set("locked", 1)
    return {"name": pool, "locked": ok, "reasons": list(reasons)}
