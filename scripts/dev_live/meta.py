"""Siêu dữ liệu DocType: nạp từ JSON của vita_erp + vài DocType chuẩn ERPNext dựng tối thiểu."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .util import _dict

APP_ROOT = (
    Path(__file__).resolve().parents[2] / "backend" / "apps" / "vita_erp" / "vita_erp"
)

NO_COLUMN = {
    "Section Break", "Column Break", "Tab Break", "Table", "Table MultiSelect", "HTML", "Button",
    "Heading", "Fold", "Image", "Geolocation",
}  # fmt: skip
STANDARD_COLUMNS: dict[str, str] = {
    "name": "TEXT", "owner": "TEXT", "creation": "DATETIME_TEXT", "modified": "DATETIME_TEXT",
    "modified_by": "TEXT", "docstatus": "INTEGER", "idx": "INTEGER", "parent": "TEXT",
    "parentfield": "TEXT", "parenttype": "TEXT",
}  # fmt: skip


def sql_type(fieldtype: str) -> str:
    if fieldtype == "Date":
        return "DATE_TEXT"
    if fieldtype == "Datetime":
        return "DATETIME_TEXT"
    if fieldtype in ("Check", "Int"):
        return "INTEGER"
    if fieldtype in ("Float", "Currency", "Percent", "Rating"):
        return "REAL"
    return "TEXT"


def _f(
    name: str, ftype: str = "Data", options: str | None = None, **kw: Any
) -> dict[str, Any]:
    return {"fieldname": name, "fieldtype": ftype, "options": options, **kw}


def _fields(spec: str) -> list[dict[str, Any]]:
    """'a:Date b c:Check' -> danh sách field (kiểu mặc định Data)."""
    out: list[dict[str, Any]] = []
    for part in spec.split():
        name, _, ftype = part.partition(":")
        out.append(_f(name, {"LongText": "Long Text"}.get(ftype, ftype) or "Data"))
    return out


# Single DocType chuẩn / DocType con chuẩn / DocType thường, mỗi cái chỉ khai các cột mà code đọc.
STANDARD: dict[str, dict[str, Any]] = {
    "User": {
        "autoname": "field:email",
        "fields": _fields(
            "email first_name last_name full_name enabled:Check user_type language send_welcome_email:Check mobile_no"
        )
        + [_f("roles", "Table", "Has Role")],
    },
    "Has Role": {"istable": 1, "fields": _fields("role")},
    "Role": {
        "autoname": "field:role_name",
        "fields": _fields("role_name desk_access:Check"),
    },
    "Designation": {
        "autoname": "field:designation_name",
        "fields": _fields("designation_name description"),
    },
    "Department": {
        "autoname": "field:department_name",
        "fields": _fields("department_name parent_department company is_group:Check"),
    },
    "Branch": {"autoname": "field:branch", "fields": _fields("branch")},
    "Company": {
        "autoname": "field:company_name",
        "fields": _fields("company_name abbr default_currency country"),
    },
    "Employee": {
        "autoname": "series:HR-EMP-.#####",
        "fields": _fields(
            "employee_name first_name middle_name last_name gender date_of_birth:Date "
            "date_of_joining:Date final_confirmation_date:Date relieving_date:Date status user_id "
            "designation department branch company reports_to holiday_list cell_phone cell_number "
            "personal_email company_email naming_series create_user_permission:Check "
            "employment_type grade"
        ),
    },
    "Item": {
        "autoname": "field:item_code",
        "fields": _fields(
            "item_code item_name item_group stock_uom is_stock_item:Check has_batch_no:Check "
            "has_expiry_date:Check create_new_batch:Check valuation_rate:Currency "
            "standard_rate:Currency disabled:Check description brand safety_stock:Float"
        )
        + [_f("uoms", "Table", "UOM Conversion Detail")],
    },
    "UOM Conversion Detail": {
        "istable": 1,
        "fields": _fields("uom conversion_factor:Float"),
    },
    "Item Group": {
        "autoname": "field:item_group_name",
        "fields": _fields("item_group_name is_group:Check parent_item_group"),
    },
    "UOM": {"autoname": "field:uom_name", "fields": _fields("uom_name")},
    "Item Price": {
        "autoname": "hash",
        "fields": _fields(
            "item_code price_list price_list_rate:Currency currency valid_from:Date "
            "valid_upto:Date selling:Check"
        ),
    },
    "Customer": {
        "autoname": "field:customer_name",
        "fields": _fields(
            "customer_name customer_group customer_type tax_id territory market_segment "
            "mobile_no email_id disabled:Check default_currency"
        ),
    },
    "Supplier": {
        "autoname": "field:supplier_name",
        "fields": _fields("supplier_name supplier_group tax_id mobile_no email_id"),
    },
    "Warehouse": {
        "autoname": "field:warehouse_name",
        "fields": _fields(
            "warehouse_name company branch parent_warehouse is_group:Check disabled:Check"
        ),
    },
    "Bin": {
        "autoname": "hash",
        "fields": _fields(
            "item_code warehouse actual_qty:Float reserved_qty:Float projected_qty:Float"
        ),
    },
    "Batch": {
        "autoname": "field:batch_id",
        "fields": _fields(
            "batch_id item expiry_date:Date manufacturing_date:Date disabled:Check "
            "batch_qty:Float description"
        ),
    },
    "Stock Ledger Entry": {
        "autoname": "hash",
        "fields": _fields(
            "item_code warehouse batch_no actual_qty:Float is_cancelled:Check posting_date:Date "
            "posting_datetime:Datetime voucher_type voucher_no serial_and_batch_bundle "
            "incoming_rate:Currency valuation_rate:Currency stock_value:Currency company "
            "stock_value_difference:Currency"
        ),
    },
    "Serial and Batch Bundle": {
        "autoname": "hash",
        "fields": _fields("item_code warehouse total_qty:Float")
        + [_f("entries", "Table", "Serial and Batch Entry")],
    },
    "Serial and Batch Entry": {
        "istable": 1,
        "fields": _fields("batch_no qty:Float warehouse"),
    },
    "Stock Settings": {
        "issingle": 1,
        "fields": _fields("valuation_method stock_uom item_naming_by"),
    },
    "Holiday List": {
        "autoname": "field:holiday_list_name",
        "fields": _fields("holiday_list_name from_date:Date to_date:Date")
        + [_f("holidays", "Table", "Holiday")],
    },
    "Holiday": {"istable": 1, "fields": _fields("holiday_date:Date description")},
    "Sales Order": {
        "autoname": "series:SAL-ORD-.YYYY.-.#####",
        "is_submittable": 1,
        "fields": _fields(
            "customer company transaction_date:Date delivery_date:Date total:Currency "
            "grand_total:Currency status customer_name"
        )
        + [_f("items", "Table", "Sales Order Item")],
    },
    "Sales Order Item": {
        "istable": 1,
        "fields": _fields(
            "item_code qty:Float rate:Currency amount:Currency uom warehouse"
        ),
    },
    "Sales Invoice": {
        "autoname": "series:ACC-SINV-.YYYY.-.#####",
        "is_submittable": 1,
        "fields": _fields(
            "customer company posting_date:Date due_date:Date grand_total:Currency "
            "outstanding_amount:Currency status customer_name net_total:Currency "
            "total_taxes_and_charges:Currency is_return:Check source"
        )
        + [_f("items", "Table", "Sales Invoice Item")],
    },
    "Sales Invoice Item": {
        "istable": 1,
        "fields": _fields(
            "item_code item_name qty:Float net_amount:Currency amount:Currency"
        ),
    },
    "Purchase Invoice": {
        "autoname": "series:ACC-PINV-.YYYY.-.#####",
        "is_submittable": 1,
        "fields": _fields(
            "supplier supplier_name company posting_date:Date grand_total:Currency "
            "outstanding_amount:Currency status"
        ),
    },
    "Payment Entry": {
        "autoname": "series:ACC-PAY-.YYYY.-.#####",
        "is_submittable": 1,
        "fields": _fields(
            "company payment_type party_type party posting_date:Date paid_amount:Currency "
            "unallocated_amount:Currency"
        ),
    },
    "Account": {
        "autoname": "field:account_name",
        "fields": _fields(
            "account_name company root_type account_type is_group:Check parent_account"
        ),
    },
    "GL Entry": {
        "autoname": "hash",
        "fields": _fields(
            "account company posting_date:Date voucher_type voucher_no debit:Currency "
            "credit:Currency is_cancelled:Check remarks party"
        ),
    },
    "Comment": {
        "autoname": "hash",
        "fields": _fields(
            "comment_type reference_doctype reference_name content:LongText comment_email comment_by"
        ),
    },
    "Error Log": {
        "autoname": "hash",
        "fields": _fields("method error:LongText reference_doctype reference_name"),
    },
    "Email Queue": {
        "autoname": "hash",
        "fields": _fields("sender recipients subject message:LongText"),
    },
}


class Meta:
    def __init__(self, doctype: str, raw: dict[str, Any], *, standard: bool) -> None:
        self.name = doctype
        self.standard = standard  # DocType chuẩn dựng tối thiểu: cho phép tự thêm cột
        self.issingle = bool(raw.get("issingle"))
        self.istable = bool(raw.get("istable"))
        self.is_submittable = bool(raw.get("is_submittable"))
        self.autoname = raw.get("autoname") or ""
        self.permissions: list[dict[str, Any]] = list(raw.get("permissions") or [])
        self.fields: list[_dict] = [_dict(f) for f in raw.get("fields", [])]
        self.custom_fields: list[_dict] = []
        self._by_name: dict[str, _dict] = {}
        self._reindex()

    def _reindex(self) -> None:
        self._by_name = {f.fieldname: f for f in [*self.fields, *self.custom_fields]}

    def add_field(self, field: dict[str, Any]) -> None:
        if field["fieldname"] not in self._by_name:
            self.custom_fields.append(_dict(field))
            self._reindex()

    def get_field(self, name: str) -> _dict | None:
        return self._by_name.get(name)

    def has_field(self, name: str) -> bool:
        return name in self._by_name

    def get_table_fields(self) -> list[_dict]:
        return [
            f
            for f in self._by_name.values()
            if f.fieldtype in ("Table", "Table MultiSelect")
        ]

    def column_fields(self) -> list[_dict]:
        return [f for f in self._by_name.values() if f.fieldtype not in NO_COLUMN]

    def columns(self) -> dict[str, str]:
        cols = dict(STANDARD_COLUMNS)
        for f in self.column_fields():
            cols.setdefault(f.fieldname, sql_type(f.fieldtype))
        return cols

    def coltype(self, name: str) -> str | None:
        f = self._by_name.get(name)
        return f.fieldtype if f else None


_JSON_INDEX: dict[str, Path] | None = None
_CACHE: dict[str, Meta] = {}


def _index() -> dict[str, Path]:
    global _JSON_INDEX
    if _JSON_INDEX is None:
        _JSON_INDEX = {}
        for path in APP_ROOT.glob("**/doctype/*/*.json"):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if raw.get("doctype") == "DocType" and raw.get("name"):
                _JSON_INDEX[raw["name"]] = path
    return _JSON_INDEX


def vita_doctypes() -> list[str]:
    return sorted(_index())


def get_meta(doctype: str, cached: bool = True) -> Meta:
    if cached and doctype in _CACHE:
        return _CACHE[doctype]
    path = _index().get(doctype)
    if path is not None:
        meta = Meta(
            doctype, json.loads(path.read_text(encoding="utf-8")), standard=False
        )
    elif doctype in STANDARD:
        meta = Meta(doctype, STANDARD[doctype], standard=True)
    else:  # DocType lạ: giản đồ cho phép (tự thêm cột khi dùng)
        meta = Meta(doctype, {"autoname": "hash", "fields": []}, standard=True)
    if doctype in _CACHE:  # giữ custom field đã thêm
        for f in _CACHE[doctype].custom_fields:
            meta.add_field(f)
    _CACHE[doctype] = meta
    return meta
