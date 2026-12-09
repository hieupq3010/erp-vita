"""Lớp Frappe của vita_core (không chạy được local: thiếu bench). Kiểm bằng FrappeTestCase ở CI.

Không để logic ở đây: mọi quyết định đi qua `registry`/`rbac` (thuần, đã có test + Z3).
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import rbac, registry
from .doctype_map import DOCTYPE_MODULE
from .errors import ModuleDisabledError, PermissionDeniedError
from .observability import aggregate_health, new_request_id
from .settings_defaults import purchase_threshold, resolve

_CACHE_KEY = "vita_module_flags"


def _requested_modules() -> dict[str, bool]:
    cached = frappe.cache().get_value(_CACHE_KEY)
    if cached is not None:
        return dict(cached)
    rows = frappe.get_all("Vita Module Config", fields=["module_id", "enabled"])
    flags = {r.module_id: bool(r.enabled) for r in rows}
    frappe.cache().set_value(_CACHE_KEY, flags)
    return flags


def requested_modules() -> dict[str, bool]:
    """Cờ module người dùng yêu cầu (đã cache), dùng cho composition/ports."""
    return _requested_modules()


SETTINGS_DOCTYPE = "Vita ERP Settings"


def get_setting(key: str) -> Any:
    """Vita ERP Settings -> frappe.conf -> mặc định an toàn (không bao giờ ném lỗi vì thiếu cấu hình)."""
    try:
        from_doc = frappe.db.get_single_value(SETTINGS_DOCTYPE, key)
    except Exception:  # DocType chưa migrate: dùng nguồn kế tiếp
        from_doc = None
    return resolve(key, from_doc, frappe.conf.get(key))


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
    return {
        "modules": eff,
        "permissions": perms,
        "request_id": new_request_id(),
        "user": user.id,
        "position": sorted(user.positions),
        "settings": {
            "purchase_approval_threshold": str(
                purchase_threshold(get_setting("vita_purchase_approval_threshold"))
            )
        },
    }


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


# ---- Hook quyền cho DocType của module (chặn /api/resource, frappe.get_doc, doc_events) ----


def has_permission(doc: Any, user: str | None = None, permission_type: str | None = None) -> bool:
    module = DOCTYPE_MODULE.get(doc.doctype)
    if module is None:
        return True  # Frappe tự quyết; hook chỉ được từ chối thêm
    if not registry.effective_state(_requested_modules()).get(module, False):
        return False
    action = {"read": "read", "write": "write", "create": "create", "delete": "delete",
              "submit": "submit", "cancel": "cancel", "print": "print", "export": "export"}.get(permission_type or "read")  # fmt: skip
    if action is None:
        return False
    rec = rbac.Record(owner=getattr(doc, "owner", "") or "", department=getattr(doc, "department", None),
                      branch=getattr(doc, "branch", None))  # fmt: skip
    return rbac.decide(
        _current_user(), _load_matrix(), _requested_modules(), module, action, rec
    ).allowed


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
    """Danh sách: module tắt hoặc không có quyền read -> không thấy dòng nào."""
    module = DOCTYPE_MODULE.get(doctype or "")
    if module is None:
        return ""
    if not registry.effective_state(_requested_modules()).get(module, False):
        return "1=0"
    u = _current_user()
    d = rbac.decide(u, _load_matrix(), _requested_modules(), module, "read")
    if not d.allowed:
        return "1=0"
    scopes: set[rbac.Scope] = set()
    for pos in u.positions:
        for g in _load_matrix().get(pos, ()):
            if g.module == module and g.action == "read":
                scopes |= g.scopes
    if rbac.Scope.COMPANY_ALL in scopes:
        return ""
    conds = []
    if rbac.Scope.OWN_ONLY in scopes:
        conds.append(f"`tab{doctype}`.owner = {frappe.db.escape(u.id)}")
    if rbac.Scope.DEPARTMENT in scopes and u.departments:
        conds.append(
            f"`tab{doctype}`.department in ({', '.join(frappe.db.escape(x) for x in u.departments)})"
        )
    if rbac.Scope.BRANCH_WAREHOUSE in scopes and u.branches:
        conds.append(
            f"`tab{doctype}`.branch in ({', '.join(frappe.db.escape(x) for x in u.branches)})"
        )
    return "(" + " or ".join(conds) + ")" if conds else "1=0"


@frappe.whitelist()
def set_module(module: str, enabled: int | str) -> dict[str, bool]:
    """Bật/tắt module. Deny-by-default: cần lock_unlock trên mod_core + kiểm phụ thuộc cứng."""
    check("mod_core", "lock_unlock")
    on = bool(int(enabled))
    cur = _requested_modules()
    registry.validate_toggle(cur, module, on)
    name = frappe.db.get_value("Vita Module Config", {"module_id": module})
    doc = (
        frappe.get_doc("Vita Module Config", name) if name else frappe.new_doc("Vita Module Config")
    )
    doc.module_id, doc.enabled = module, int(on)
    doc.save(ignore_permissions=True)  # quyền đã kiểm ở check()
    frappe.cache().delete_value(_CACHE_KEY)
    return registry.effective_state(_requested_modules())
