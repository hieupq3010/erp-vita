# ruff: noqa: E501
"""Triển khai TenderPort bằng ORM Frappe trên DocType "Vita Tender Package" (gói thầu)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import NotFoundError, VitaError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain.kanban import MovePlan, TenderCard

DOCTYPE = "Vita Tender Package"
MODULE = "mod_tender_kanban"
_FIELDS = [
    "name", "tender_name", "customer", "status", "giai_doan", "bid_close", "handler", "phu_trach",
    "sales_person", "notice_no", "bid_value", "guarantee_amount", "guarantee_bank",
    "guarantee_expiry", "competitor_prices", "result_note",
]  # fmt: skip


def _dec(v: Any) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v))


def _card(r: dict[str, Any], watchers: frozenset[str], assignees: frozenset[str]) -> TenderCard:
    return TenderCard(
        name=r["name"], tender_name=r.get("tender_name") or "", customer=r.get("customer") or "",
        status=r["status"], giai_doan=r.get("giai_doan") or "", bid_close=r.get("bid_close"),
        handler=r.get("handler") or "", phu_trach=r.get("phu_trach") or "",
        sales_person=r.get("sales_person") or "", watchers=watchers, task_assignees=assignees,
        notice_no=r.get("notice_no") or "", bid_value=_dec(r.get("bid_value")),
        guarantee_amount=_dec(r.get("guarantee_amount")),
        guarantee_bank=r.get("guarantee_bank") or "",
        guarantee_expiry=r.get("guarantee_expiry"),
        competitor_prices=r.get("competitor_prices") or "", result_note=r.get("result_note") or "",
    )  # fmt: skip


def _people(name: str) -> tuple[frozenset[str], frozenset[str]]:
    watchers = frozenset(
        w["user"] for w in frappe.get_all("Vita Tender Package Watcher",
                                          filters={"parent": name}, fields=["user"])
    )  # fmt: skip
    assignees = frozenset(
        t["assignee"] for t in frappe.get_all("Vita Tender Package Task",
                                              filters={"package": name}, fields=["assignee"])
        if t.get("assignee")
    )  # fmt: skip
    return watchers, assignees


class FrappeTenderPort:
    def list_cards(self) -> Sequence[TenderCard]:
        rows = frappe.get_all(DOCTYPE, fields=_FIELDS, order_by="bid_close asc",
                              limit_page_length=1000)  # fmt: skip
        return [_card(r, *_people(r["name"])) for r in rows]

    def get_card(self, name: str) -> TenderCard:
        if not frappe.db.exists(DOCTYPE, name):
            raise NotFoundError(f"tender package {name} not found")
        r = frappe.get_doc(DOCTYPE, name).as_dict()
        return _card(r, *_people(name))

    def can_write(self, name: str, actor: str) -> bool:
        """Quyền ghi theo ma trận, hoặc là người phụ trách / Sale phụ trách của gói."""
        doc = frappe.get_doc(DOCTYPE, name)
        if actor in (doc.get("handler"), doc.get("phu_trach"), doc.get("sales_person")):
            return True
        record = rbac.Record(owner=doc.owner, department=getattr(doc, "department", None))
        try:
            check(MODULE, "write", record)
        except (VitaError, frappe.PermissionError):
            return False
        return True

    def apply_move(self, name: str, plan: MovePlan, actor: str) -> None:
        try:
            doc = frappe.get_doc(DOCTYPE, name, for_update=True)
        except frappe.DoesNotExistError as e:
            raise NotFoundError(f"tender package {name} not found") from e
        before = doc.status
        doc.status = plan.status
        doc.giai_doan = plan.giai_doan
        doc.save()
        write_audit(DOCTYPE, name, "kanban_move", {"from": before, "to": plan.status,
                                                   "by": actor, "on": str(date.today())})  # fmt: skip
