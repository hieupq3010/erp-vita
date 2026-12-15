"""M-12: endpoint ghi/quản trị chỉ nhận POST (GET bỏ qua kiểm CSRF của Frappe)."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "apps" / "vita_erp" / "vita_erp"

WRITE_ENDPOINTS = {
    "vita_core/frappe_api.py": ["set_module", "apply_position_template", "upsert_position_role_matrix"],
    "modules/accounting/api/invoice.py": ["create_invoice_draft"],
    "modules/approvals/api/endpoints.py": ["submit_for_approval", "approve", "reject", "create_delegation", "submit_business_trip"],
    "modules/contracts/api/endpoints.py": ["create_contract", "activate_contract", "terminate_contract", "expire_contract_manually"],
    "modules/purchase/api/endpoints.py": ["create_request", "submit_request", "reopen_request", "create_po", "mark_received", "cancel_request"],
    "modules/sales/api/sales_api.py": ["create_quotation", "update_quotation", "submit_quotation", "confirm_quotation", "cancel_quotation"],
    "modules/inventory/api/reservation.py": ["reserve", "release"],
}  # fmt: skip


def _whitelist_src(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and fn.name == name:
            for d in fn.decorator_list:
                seg = ast.get_source_segment(text, d) or ""
                if "whitelist" in seg:
                    return seg
    raise AssertionError(f"{path}:{name} không có @frappe.whitelist")


def test_write_endpoints_are_post_only() -> None:
    bad = []
    for rel, names in WRITE_ENDPOINTS.items():
        for name in names:
            if 'methods=["POST"]' not in _whitelist_src(ROOT / rel, name):
                bad.append(f"{rel}:{name}")
    assert bad == []
