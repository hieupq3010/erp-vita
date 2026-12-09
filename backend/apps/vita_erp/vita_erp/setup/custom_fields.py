"""Custom Field trên DocType ERPNext mà Vita đọc/ghi (idempotent, chạy lúc cài và sau migrate).

CUSTOM_FIELDS là dữ liệu thuần (kiểm bằng unit test); chỉ ensure_custom_fields() chạm Frappe.
"""

from __future__ import annotations

from typing import Any

CO_CQ_STATUS_OPTIONS = "PENDING\nVERIFIED\nREJECTED"

CUSTOM_FIELDS: dict[str, list[dict[str, Any]]] = {
    "Sales Order": [
        {
            "fieldname": "vita_commission_json",
            "label": "Vita Commission (JSON)",
            "fieldtype": "Long Text",
            "options": "JSON",
            "read_only": 1,
            "no_copy": 1,
            "insert_after": "grand_total",
        },
        {
            "fieldname": "shipping_fee",
            "label": "Shipping Fee",
            "fieldtype": "Currency",
            "default": "0",
            "insert_after": "vita_commission_json",
        },
        {
            "fieldname": "voucher_amount",
            "label": "Voucher Amount",
            "fieldtype": "Currency",
            "default": "0",
            "insert_after": "shipping_fee",
        },
        {
            "fieldname": "company_promo_addback",
            "label": "Company Promo Addback",
            "fieldtype": "Currency",
            "default": "0",
            "insert_after": "voucher_amount",
        },
    ],
    "Batch": [
        {
            "fieldname": "custom_co_status",
            "label": "CO Status",
            "fieldtype": "Select",
            "options": CO_CQ_STATUS_OPTIONS,
            "default": "PENDING",
            "insert_after": "expiry_date",
        },
        {
            "fieldname": "custom_cq_status",
            "label": "CQ Status",
            "fieldtype": "Select",
            "options": CO_CQ_STATUS_OPTIONS,
            "default": "PENDING",
            "insert_after": "custom_co_status",
        },
        {
            "fieldname": "custom_registration_number",
            "label": "Registration Number",
            "fieldtype": "Data",
            "insert_after": "custom_cq_status",
        },
        {
            "fieldname": "custom_compliance_ready",
            "label": "Compliance Ready",
            "fieldtype": "Check",
            "read_only": 1,
            "no_copy": 1,
            "default": "0",
            "insert_after": "custom_registration_number",
        },
    ],
    "Warehouse": [
        {
            # Chi nhánh sở hữu kho: phạm vi BRANCH_WAREHOUSE của Thủ kho so khớp theo trường này.
            "fieldname": "branch",
            "label": "Branch",
            "fieldtype": "Link",
            "options": "Branch",
            "insert_after": "company",
        },
    ],
}

# G084: hạn giao + lô chỉ định trên dòng hàng đơn bán / phiếu giao (việc kho đọc lại hai trường này)
_LINE_FIELDS: list[dict[str, Any]] = [
    {
        "fieldname": "vita_han_giao",
        "label": "Hạn giao",
        "fieldtype": "Date",
        "insert_after": "item_code",
    },
    {
        "fieldname": "vita_lo_chi_dinh",
        "label": "Lô chỉ định",
        "fieldtype": "Data",
        "insert_after": "vita_han_giao",
    },
]
CUSTOM_FIELDS["Sales Order Item"] = [dict(f) for f in _LINE_FIELDS]
CUSTOM_FIELDS["Delivery Note Item"] = [dict(f) for f in _LINE_FIELDS]


def ensure_custom_fields() -> None:
    from frappe.custom.doctype.custom_field.custom_field import (  # type: ignore[import-not-found]
        create_custom_fields,
    )

    create_custom_fields(CUSTOM_FIELDS, update=True)
