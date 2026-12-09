"""Job SLA deal: đóng tự động deal quá hạn (Thua, có lý do, audit, báo chủ deal) và mở lại."""

from __future__ import annotations

from datetime import date
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify, registry
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check, get_setting, requested_modules, write_audit

from ..domain import deal as dl
from ..domain import deal_sla as sla
from . import crm_service

MODULE = "mod_crm"
DEAL = "Vita Deal"


def _as_date(v: Any) -> date:
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def scan(dry_run: bool = True, today: date | None = None) -> dict[str, Any]:
    """Liệt kê (dry_run) hoặc đóng deal quá hạn SLA >= ân hạn ngày; cần quyền approve."""
    check(MODULE, "approve")
    return _scan(dry_run, today)


def _scan(dry_run: bool, today: date | None) -> dict[str, Any]:
    now = today or date.today()
    grace = sla.clean_grace(get_setting("vita_crm_deal_grace_days"))
    rows = frappe.get_all(
        DEAL,
        filters={"status": sla.OPEN},
        fields=[
            "name",
            "pipeline",
            "stage",
            "stage_since",
            "status",
            "sales_person",
            "title",
            "is_deleted",
        ],
        limit_page_length=5000,
    )
    live = [r for r in rows if not r.get("is_deleted") and r.get("stage_since")]
    found = sla.overdue_deals(
        [
            sla.SlaDeal(
                r["name"], r["pipeline"], r["stage"], _as_date(r["stage_since"]), r["status"]
            )
            for r in live
        ],
        now,
        grace,
    )
    by_name = {r["name"]: r for r in live}
    closed: list[str] = []
    if not dry_run:
        for o in found:
            doc = frappe.get_doc(DEAL, o.name)
            change = dl.check_stage_change(doc.pipeline, doc.stage, dl.LOST, lost_reason=o.reason)
            doc.stage, doc.stage_since = change.stage, now
            doc.probability, doc.status, doc.lost_reason = (
                change.probability,
                change.status,
                change.lost_reason,
            )
            doc.save(ignore_permissions=True)
            write_audit(DEAL, o.name, "auto_close_sla", {"days_over": o.days_over, "from": o.stage})
            owner = by_name[o.name].get("sales_person")
            notify.notify(
                [owner] if owner else [],
                "deal.sla_closed",
                f"Deal quá hạn SLA đã đóng: {by_name[o.name].get('title') or o.name}",
                o.reason,
                f"/vita/crm/deals/{o.name}",
                dedupe_key=f"deal-sla:{o.name}:{now.isoformat()}",
            )
            closed.append(o.name)
    return {
        "dry_run": dry_run,
        "grace_days": grace,
        "candidates": [{"name": o.name, "stage": o.stage, "days_over": o.days_over} for o in found],
        "closed": closed,
    }


def run_daily() -> None:
    """Scheduler hằng ngày (hook). Module tắt thì bỏ qua; không dùng quyền người dùng."""
    if not registry.effective_state(requested_modules()).get(MODULE, False):
        return
    _scan(False, None)


def reopen(name: str) -> dict[str, Any]:
    """Mở lại deal đã Thua/Thắng về bước đầu của luồng (cần quyền write theo bản ghi)."""
    row = frappe.db.get_value(DEAL, name, ["pipeline", "status"], as_dict=True)
    if not row:
        raise InvalidArgumentError("Deal không tồn tại")
    if row["status"] == sla.OPEN:
        raise InvalidArgumentError("Deal đang mở, không cần mở lại")
    return crm_service.move_deal(name, dl.first_stage(row["pipeline"]).name, reopen=True)
