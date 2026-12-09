"""Lớp Frappe của vita_core (không chạy được local: thiếu bench). Kiểm bằng FrappeTestCase ở CI.

Không để logic ở đây: mọi quyết định đi qua `registry`/`rbac` (thuần, đã có test + Z3).
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import rbac, registry
from .errors import ModuleDisabledError, PermissionDeniedError
from .observability import aggregate_health, new_request_id

_CACHE_KEY = "vita_module_flags"


def _requested_modules() -> dict[str, bool]:
    cached = frappe.cache().get_value(_CACHE_KEY)
    if cached is not None:
        return dict(cached)
    rows = frappe.get_all("Vita Module Config", fields=["module_id", "enabled"])
    flags = {r.module_id: bool(r.enabled) for r in rows}
    frappe.cache().set_value(_CACHE_KEY, flags)
    return flags


def warm_module_cache() -> None:
    frappe.cache().delete_value(_CACHE_KEY)
    _requested_modules()


def module_guard(module: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*a: Any, **kw: Any) -> Any:
            try:
                registry.require_enabled(_requested_modules(), module)
            except ModuleDisabledError as e:
                frappe.local.response["http_status_code"] = 403
                raise frappe.PermissionError(e.code) from e
            return fn(*a, **kw)

        return wrapper

    return deco


def _load_matrix() -> rbac.Matrix:
    out: dict[str, list[rbac.Grant]] = {}
    for r in frappe.get_all(
        "Vita Position Role Matrix",
        fields=["position", "module_id", "action", "scopes"],
    ):
        try:
            scopes = frozenset(
                rbac.Scope(s.strip()) for s in (r.scopes or "").split(",") if s.strip()
            )
        except ValueError:
            continue  # dòng hỏng: bỏ qua (deny)
        out.setdefault(r.position, []).append(rbac.Grant(r.module_id, r.action, scopes))
    return {k: tuple(v) for k, v in out.items()}


def _current_user() -> rbac.User:
    # Vị trí/phòng ban/chi nhánh lấy từ Employee (không dùng Role của Frappe làm Vị trí).
    emp = frappe.db.get_value(
        "Employee",
        {"user_id": frappe.session.user},
        ["designation", "department", "branch"],
        as_dict=True,
    )
    return rbac.User(
        id=frappe.session.user,
        positions=frozenset([emp.designation]) if emp and emp.designation else frozenset(),
        departments=frozenset([emp.department]) if emp and emp.department else frozenset(),
        branches=frozenset([emp.branch]) if emp and emp.branch else frozenset(),
    )


def on_module_config_change(doc: Any, _method: str | None = None) -> None:
    """Hook Vita Module Config: kiểm phụ thuộc cứng rồi làm mới cache."""
    rows = frappe.get_all("Vita Module Config", fields=["module_id", "enabled"])
    flags = {r.module_id: bool(r.enabled) for r in rows}
    flags[doc.module_id] = bool(doc.enabled)
    registry.validate_toggle(flags, doc.module_id, bool(doc.enabled))
    frappe.cache().delete_value(_CACHE_KEY)


def check(module: str, action: str, record: rbac.Record | None = None) -> None:
    if frappe.session.user == "Guest":
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("guest")
    user = _current_user()
    d = rbac.decide(user, _load_matrix(), _requested_modules(), module, action, record)
    if not d.allowed:
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError(d.reason)


@frappe.whitelist()
def bootstrap() -> dict[str, Any]:
    eff = registry.effective_state(_requested_modules())
    if frappe.session.user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    user = _current_user()
    matrix = _load_matrix()
    perms: dict[str, list[str]] = {}
    for m, on in eff.items():
        if on:
            perms[m] = [
                a
                for a in rbac.ACTIONS
                if rbac.decide(user, matrix, _requested_modules(), m, a).allowed
            ]
    return {"modules": eff, "permissions": perms, "request_id": new_request_id(), "user": user.id}


@frappe.whitelist(allow_guest=True)
def health() -> dict[str, Any]:
    checks: dict[str, bool] = {}
    try:
        frappe.db.sql("select 1")
        checks["db"] = True
    except Exception:
        checks["db"] = False
    try:
        frappe.cache().ping()
        checks["redis"] = True
    except Exception:
        checks["redis"] = False
    try:
        eff = registry.effective_state(_requested_modules())
        checks["module_registry"] = eff.get("mod_core", False)
    except Exception:
        checks["module_registry"] = False
        eff = {}
    out = aggregate_health(checks, [m for m, on in eff.items() if on])
    if frappe.session.user == "Guest":
        return {"status": out["status"]}
    return out
