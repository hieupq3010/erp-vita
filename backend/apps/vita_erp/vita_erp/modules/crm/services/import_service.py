# ruff: noqa: E501
"""Nhập lead hàng loạt: dry-run trước, commit chỉ tạo dòng hợp lệ qua `create_lead` (đã kiểm quyền)."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import lead_import as li
from ..domain.party import canonical_phone
from . import crm_service

MODULE = "mod_crm"
LEAD = "Vita Lead"


def _existing_phones() -> frozenset[str]:
    rows = frappe.get_all(LEAD, fields=["mobile_no"], limit_page_length=20000)
    found = (canonical_phone(r["mobile_no"]) for r in rows if r.get("mobile_no"))
    return frozenset(p for p in found if p)


def import_leads(rows: list[dict[str, Any]], dry_run: bool = True) -> dict[str, Any]:
    """Dry-run (mặc định) chỉ trả kế hoạch. Commit tạo dòng OK, bỏ dòng trùng/sai và báo từng dòng."""
    check(MODULE, "create")
    if not isinstance(rows, list) or not rows:
        raise InvalidArgumentError("Không có dòng dữ liệu để nhập")
    plan = li.plan_import(rows, _existing_phones())
    created = 0
    if not dry_run:
        for r in plan.rows:
            if r.status == "OK":
                crm_service.create_lead(dict(r.fields))
                created += 1
        write_audit(
            LEAD,
            "import",
            "import_leads",
            {"created": created, "skipped": len(plan.rows) - created},
        )
    return {
        "dry_run": dry_run,
        "total": len(plan.rows),
        "ok": plan.count("OK"),
        "duplicate": plan.count("DUPLICATE"),
        "invalid": plan.count("INVALID"),
        "created": created,
        "rows": [
            {
                "line": r.line,
                "status": r.status,
                "reason": r.reason,
                "lead_name": r.fields.get("lead_name", ""),
            }
            for r in plan.rows
        ],
    }
