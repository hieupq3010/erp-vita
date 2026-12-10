"""Tiện ích dùng chung cho các service bán lẻ/CTV (ORM Frappe, không nghiệp vụ)."""

from __future__ import annotations

import json
import secrets
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import voucher as vc
from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import action_predicate, active_employee, get_setting

MODULE = "mod_retail"


def dec(v: Any, default: str = "0") -> Decimal:
    return Decimal(str(v)) if v not in (None, "") else Decimal(default)


def today() -> date:
    return frappe.utils.getdate()


def now() -> datetime:
    return frappe.utils.now_datetime()


def get_doc(doctype: str, name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(doctype, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{doctype} {name} not found") from e


def scope_of() -> dict[str, Any]:
    """Phòng ban/chi nhánh của người tạo để ma trận (scope DEPARTMENT/BRANCH) áp được lên bản ghi."""
    emp = active_employee(frappe.session.user, ["department", "branch"])
    return (
        {"department": getattr(emp, "department", None), "branch": getattr(emp, "branch", None)}
        if emp
        else {}
    )


def record_of_doc(doc: Any) -> rbac.Record:
    return rbac.Record(
        owner=doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def visible(rows: list[dict[str, Any]], action: str = "read") -> list[dict[str, Any]]:
    allow = action_predicate(MODULE, action)
    return [
        r for r in rows
        if allow(rbac.Record(owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")))
    ]  # fmt: skip


def j(raw: Any, default: Any) -> Any:
    if raw in (None, ""):
        return default
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return default


def need(value: Any, label: str) -> str:
    s = str(value or "").strip()
    if not s:
        raise InvalidArgumentError(f"{label} is required")
    return s


def token8() -> str:
    return "".join(secrets.choice(vc.ALPHABET) for _ in range(8))


def setting_dec(key: str, default: str) -> Decimal:
    try:
        return dec(get_setting(key), default)
    except Exception:  # cấu hình sai kiểu: dùng mặc định, không crash
        return Decimal(default)


def setting_int(key: str, default: int) -> int:
    try:
        v = get_setting(key)
        return int(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default
