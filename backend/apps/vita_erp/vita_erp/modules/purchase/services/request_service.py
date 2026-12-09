"""Dịch vụ yêu cầu mua hàng (Frappe ORM). Quyết định ở domain/request.py."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe

from vita_erp.vita_core.frappe_api import get_setting
from vita_erp.vita_core.ports_registry import get_ports
from vita_erp.vita_core.settings_defaults import purchase_threshold

from ..domain import request as dom

DOCTYPE = "Vita Purchase Request"


def _threshold() -> Decimal:
    """Ngưỡng từ Vita ERP Settings/site_config, mặc định 5.000.000 (từ ngưỡng trở lên qua duyệt)."""
    return purchase_threshold(get_setting("vita_purchase_approval_threshold"))


def create(title: str, supplier: str, lines_json: str) -> dict[str, Any]:
    total = dom.total_from_lines(dom.lines_from_json(lines_json))
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "title": title,
            "supplier": supplier,
            "lines_json": lines_json,
            "total": str(total),
            "status": dom.DRAFT,
        }
    )
    doc.insert(ignore_permissions=True)  # quyền đã kiểm ở api
    return {"name": doc.name, "total": str(total), "status": doc.status}


def submit(name: str, requester: str) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    doc.status = dom.next_status(doc.status, dom.SUBMIT)
    total = Decimal(str(doc.total))
    if dom.needs_approval(total, _threshold()):
        outcome = get_ports().approval.request(DOCTYPE, name, total, requester)
        if outcome.pending:
            doc.save(ignore_permissions=True)
            return {"name": name, "status": doc.status}
        event = dom.APPROVE if outcome.approved else dom.REJECT
    else:
        event = dom.APPROVE
    doc.status = dom.next_status(doc.status, event)
    doc.save(ignore_permissions=True)
    return {"name": name, "status": doc.status}


def finalize(name: str, approved: bool) -> dict[str, Any]:
    """Nhận kết quả duyệt (qua event bus) cho yêu cầu đang Pending Approval."""
    doc = frappe.get_doc(DOCTYPE, name)
    doc.status = dom.next_status(doc.status, dom.APPROVE if approved else dom.REJECT)
    doc.save(ignore_permissions=True)
    return {"name": name, "status": doc.status}


def reopen(name: str) -> dict[str, Any]:
    doc = frappe.get_doc(DOCTYPE, name)
    doc.status = dom.next_status(doc.status, dom.REOPEN)
    doc.save(ignore_permissions=True)
    return {"name": name, "status": doc.status}
