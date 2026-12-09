"""Lớp Frappe của vita_core (không chạy được local: thiếu bench). Kiểm bằng FrappeTestCase ở CI.

Không để logic ở đây: mọi quyết định đi qua `registry`/`rbac` (thuần, đã có test + Z3).
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import approver_queue, canary, matrix_admin, rbac, registry
from . import metrics as metrics_lib
from .audit import format_audit
from .doctype_map import APPROVAL_REQUEST_DOCTYPE, DOCTYPE_MODULE
from .errors import (
    InvalidArgumentError,
    ModuleDisabledError,
    PermissionDeniedError,
)
from .observability import aggregate_health, new_request_id
from .request_context import WINDOW
from .settings_defaults import purchase_threshold, resolve

_CACHE_KEY = "vita_module_flags"
_MATRIX_CACHE_KEY = "vita_position_matrix"
MATRIX_DOCTYPE = "Vita Position Role Matrix"
METRICS_TOKEN_HEADER = "X-Vita-Metrics-Token"  # noqa: S105  # tên header, không phải mật khẩu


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


def _drop_module_cache() -> None:
    frappe.cache().delete_value(_CACHE_KEY)


def _drop_matrix_cache() -> None:
    frappe.cache().delete_value(_MATRIX_CACHE_KEY)


def invalidate_module_cache() -> None:
    """Xoá cache cờ module ngay, và xoá lại sau commit.

    Xoá ngay để yêu cầu kế tiếp trong cùng giao dịch không đọc bản cũ; xoá lại sau commit vì một
    yêu cầu khác có thể nạp lại cache từ dòng chưa commit trong khoảng giữa (đọc bản cũ rồi cache).
    """
    _drop_module_cache()
    frappe.db.after_commit.add(_drop_module_cache)


def invalidate_matrix_cache() -> None:
    """Giống invalidate_module_cache nhưng cho ma trận quyền theo vị trí."""
    _drop_matrix_cache()
    frappe.db.after_commit.add(_drop_matrix_cache)


def on_matrix_change(doc: Any = None, _method: str | None = None) -> None:
    """Hook doc_events của Vita Position Role Matrix: sửa tay trên Desk cũng làm mới cache."""
    invalidate_matrix_cache()


def on_module_config_trash(doc: Any = None, _method: str | None = None) -> None:
    """Hook on_trash của Vita Module Config (Frappe gọi (doc, method)).

    Dòng chưa bị xoá khi hook chạy nên không nạp lại cache ở đây: chỉ xoá (ngay và sau commit).
    """
    invalidate_module_cache()


def write_audit(doctype: str, name: str, action: str, detail: dict[str, Any] | None = None) -> None:
    """Ghi audit dạng Comment (loại Info) trên chứng từ `doctype/name`; cùng giao dịch với thay đổi."""
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": doctype,
            "reference_name": name,
            "content": format_audit(action, frappe.session.user, detail),
        }
    ).insert(ignore_permissions=True)


def require_admin() -> None:
    """Chỉ System Manager (không dùng ma trận Vị trí: đây là thao tác cấu hình hệ thống)."""
    if frappe.session.user == "Guest" or not matrix_admin.is_admin(frappe.get_roles()):
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("System Manager only")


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
    cached = matrix_admin.matrix_from_cache(frappe.cache().get_value(_MATRIX_CACHE_KEY))
    if cached is not None:
        return cached
    built = _build_matrix()
    frappe.cache().set_value(_MATRIX_CACHE_KEY, matrix_admin.matrix_to_cache(built))
    return built


def _build_matrix() -> rbac.Matrix:
    out: dict[str, list[rbac.Grant]] = {}
    for r in frappe.get_all(
        MATRIX_DOCTYPE,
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


def _current_user(user_id: str | None = None) -> rbac.User:
    # Vị trí/phòng ban/chi nhánh lấy từ Employee (không dùng Role của Frappe làm Vị trí).
    uid = user_id or frappe.session.user
    emp = frappe.db.get_value(
        "Employee",
        {"user_id": uid},
        ["designation", "department", "branch"],
        as_dict=True,
    )
    return rbac.User(
        id=uid,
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
    invalidate_module_cache()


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
        "canary": canary.canary_payload(user.id, get_setting("vita_canary_percent")),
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
    try:
        canary_state: dict[str, Any] | None = canary.describe(get_setting("vita_canary_percent"))
    except Exception:
        canary_state = None
    # Canary cấu hình sai chỉ cảnh báo (valid=False) và rơi về 100: không làm health "degraded".
    out = aggregate_health(checks, [m for m, on in eff.items() if on], canary_state)
    if frappe.session.user == "Guest":
        return {"status": out["status"]}
    return out


def _metrics_allowed() -> bool:
    if frappe.session.user != "Guest" and matrix_admin.is_admin(frappe.get_roles()):
        return True
    supplied = frappe.get_request_header(METRICS_TOKEN_HEADER)
    return metrics_lib.token_matches(supplied, str(get_setting("vita_metrics_token") or ""))


@frappe.whitelist(allow_guest=True)
def metrics() -> dict[str, Any]:
    """Số đo yêu cầu (2xx/4xx/5xx, p50/p95) + module bật. System Manager hoặc header token.

    Token cấu hình rỗng = từ chối (không có chế độ mở). Công khai qua /api/vita/metrics
    (hooks.website_route_rules) và /api/method/vita_erp.vita_core.frappe_api.metrics.
    """
    if not _metrics_allowed():
        frappe.local.response["http_status_code"] = 403
        raise frappe.PermissionError("ERR_PERMISSION_DENIED")
    eff = registry.effective_state(_requested_modules())
    agg = metrics_lib.aggregate(WINDOW.snapshot(time.time()))
    return {
        **agg,
        "window_seconds": metrics_lib.DEFAULT_WINDOW_SECONDS,
        "scope": "worker",
        "active_modules": [m for m, on in eff.items() if on],
    }


# ---- Hook quyền cho DocType của module (chặn /api/resource, frappe.get_doc, doc_events) ----

_PTYPE_TO_ACTION: dict[str, str] = {
    "read": "read", "write": "write", "create": "create", "delete": "delete",
    "submit": "submit", "cancel": "cancel", "print": "print", "export": "export",
}  # fmt: skip


def _scopes_for(user: rbac.User, matrix: rbac.Matrix, module: str, action: str) -> set[rbac.Scope]:
    scopes: set[rbac.Scope] = set()
    for pos in user.positions:
        for g in matrix.get(pos, ()):
            if g.module == module and g.action == action:
                scopes |= g.scopes
    return scopes


def _pending_approvers_of(doc: Any) -> frozenset[str]:
    """Người đang chờ duyệt liên quan tới chứng từ: chính phiếu duyệt, hoặc chứng từ được phiếu trỏ tới."""
    if doc.doctype == APPROVAL_REQUEST_DOCTYPE:
        return approver_queue.parse_pending(getattr(doc, "pending_approvers", None))
    name = getattr(doc, "name", None)
    if not name:
        return frozenset()
    texts = frappe.get_all(
        APPROVAL_REQUEST_DOCTYPE,
        filters={"ref_doctype": doc.doctype, "ref_name": name},
        pluck="pending_approvers",
    )
    out: set[str] = set()
    for t in texts:
        out |= approver_queue.parse_pending(t)
    return frozenset(out)


def has_permission(
    doc: Any,
    user: str | None = None,
    ptype: str | None = None,
    *,
    permission_type: str | None = None,
) -> bool:
    """Hook has_permission. Frappe v15 gọi `frappe.call(hook, doc=, ptype=, user=)` (lọc kwargs theo
    chữ ký) nên tham số phải tên `ptype`; `permission_type` giữ lại làm bí danh cũ (ưu tiên `ptype`).

    Chứng từ đang tạo (insert) chưa có `owner` lúc kiểm `create`: coi chủ là người đang kiểm.
    """
    module = DOCTYPE_MODULE.get(doc.doctype)
    if module is None:
        return True  # Frappe tự quyết; hook chỉ được từ chối thêm
    requested = _requested_modules()
    if not registry.effective_state(requested).get(module, False):
        return False
    action = _PTYPE_TO_ACTION.get(ptype or permission_type or "read")
    if action is None:
        return False
    actor = _current_user(user)
    matrix = _load_matrix()
    pending = (
        _pending_approvers_of(doc)
        if rbac.Scope.APPROVER_QUEUE in _scopes_for(actor, matrix, module, action)
        else frozenset[str]()
    )
    rec = rbac.Record(
        owner=getattr(doc, "owner", "") or actor.id,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
        pending_approvers=pending,
    )
    return rbac.decide(actor, matrix, requested, module, action, rec).allowed


def _queue_condition(doctype: str, user_id: str) -> str:
    """Điều kiện SQL APPROVER_QUEUE: phiếu duyệt có tên user trong `pending_approvers`, hoặc chứng từ
    được phiếu duyệt như vậy trỏ tới. Giá trị đi qua frappe.db.escape (có thoát ký tự LIKE)."""
    pattern = frappe.db.escape(approver_queue.like_pattern(user_id))
    if doctype == APPROVAL_REQUEST_DOCTYPE:
        return f"`tab{doctype}`.pending_approvers like {pattern}"
    # doctype lấy từ bảng DOCTYPE_MODULE, giá trị đã escape
    return (
        f"`tab{doctype}`.name in (select ar.ref_name from `tab{APPROVAL_REQUEST_DOCTYPE}` ar "  # noqa: S608
        f"where ar.ref_doctype = {frappe.db.escape(doctype)} and ar.pending_approvers like {pattern})"
    )


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
    """Danh sách: module tắt hoặc không có quyền read -> không thấy dòng nào."""
    module = DOCTYPE_MODULE.get(doctype or "")
    if module is None or doctype is None:
        return ""
    requested = _requested_modules()
    if not registry.effective_state(requested).get(module, False):
        return "1=0"
    u = _current_user(user)
    matrix = _load_matrix()
    d = rbac.decide(u, matrix, requested, module, "read")
    if not d.allowed:
        return "1=0"
    scopes = _scopes_for(u, matrix, module, "read")
    if rbac.Scope.COMPANY_ALL in scopes:
        return ""
    conds: list[str] = []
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
    if rbac.Scope.APPROVER_QUEUE in scopes:
        conds.append(_queue_condition(doctype, u.id))
    return "(" + " or ".join(conds) + ")" if conds else "1=0"


@frappe.whitelist()
def set_module(module: str, enabled: int | str) -> dict[str, bool]:
    """Bật/tắt module. Chỉ System Manager. mod_core không tắt được (ERR_CORE_MODULE_LOCKED).

    Thứ tự: kiểm quyền -> kiểm tham số + phụ thuộc cứng (thuần) -> lưu -> audit -> xoá cache
    ngay (và sau commit). Kết quả tính từ cờ vừa đổi, không đọc lại DB/cache giữa giao dịch.
    """
    require_admin()
    on = matrix_admin.parse_flag(enabled)
    cur = _requested_modules()
    registry.validate_toggle(cur, module, on)
    name = frappe.db.get_value("Vita Module Config", {"module_id": module})
    doc = (
        frappe.get_doc("Vita Module Config", name) if name else frappe.new_doc("Vita Module Config")
    )
    was = bool(doc.enabled) if name else False
    doc.module_id, doc.enabled = module, int(on)
    doc.save(ignore_permissions=True)  # quyền đã kiểm ở require_admin()
    write_audit(
        "Vita Module Config", doc.name, "set_module", {"module": module, "from": was, "to": on}
    )
    invalidate_module_cache()
    return registry.effective_state({**cur, module: on})


@frappe.whitelist()
def upsert_position_role_matrix(position: str, grants_json: str) -> dict[str, Any]:
    """Thay toàn bộ quyền của một Vị trí (Designation). Chỉ System Manager.

    `grants_json`: [{"module": "mod_x", "action": "read", "scopes": ["OWN_ONLY"]}, ...]. Không có
    dòng = không có quyền (deny by default); danh sách rỗng = thu hồi hết. Kiểm hợp lệ thuần ở
    matrix_admin.validate_grants; ghi audit và xoá cache ma trận cùng giao dịch.
    """
    require_admin()
    if not position or not frappe.db.exists("Designation", position):
        raise InvalidArgumentError("unknown position")
    wanted = matrix_admin.validate_grants(grants_json)
    existing = [
        matrix_admin.ExistingRow(r.name, r.module_id, r.action, r.scopes or "")
        for r in frappe.get_all(
            MATRIX_DOCTYPE,
            filters={"position": position},
            fields=["name", "module_id", "action", "scopes"],
        )
    ]
    plan = matrix_admin.plan_upsert(existing, wanted)
    for g in plan.inserts:
        frappe.get_doc(
            {
                "doctype": MATRIX_DOCTYPE,
                "position": position,
                "module_id": g.module,
                "action": g.action,
                "scopes": g.scopes_text,
            }
        ).insert(ignore_permissions=True)
    for row_name, g in plan.updates:
        frappe.db.set_value(MATRIX_DOCTYPE, row_name, "scopes", g.scopes_text)
    for row_name in plan.deletes:
        frappe.delete_doc(MATRIX_DOCTYPE, row_name, ignore_permissions=True)
    summary = {
        "position": position,
        "inserted": len(plan.inserts),
        "updated": len(plan.updates),
        "deleted": len(plan.deletes),
    }
    write_audit(
        "Designation",
        position,
        "upsert_position_role_matrix",
        {**summary, "grants": [f"{g.module}/{g.action}={g.scopes_text}" for g in wanted]},
    )
    invalidate_matrix_cache()
    return summary
