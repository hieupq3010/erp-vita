"""Lớp Frappe của vita_core (không chạy được local: thiếu bench). Kiểm bằng FrappeTestCase ở CI.

Không để logic ở đây: mọi quyết định đi qua `registry`/`rbac` (thuần, đã có test + Z3).
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable, Iterable
from typing import Any

import frappe  # type: ignore[import-not-found]

from . import approver_queue, canary, default_matrix, matrix_admin, positions, rbac, registry
from . import metrics as metrics_lib
from .audit import format_audit
from .doctype_map import (
    APPROVAL_OPEN_STATUSES,
    APPROVAL_REQUEST_DOCTYPE,
    DOCTYPE_MODULE,
    SINGLE_DOCTYPES,
)
from .errors import (
    InvalidArgumentError,
    ModuleDisabledError,
    NotFoundError,
    PermissionDeniedError,
    VitaError,
)
from .observability import aggregate_health, get_request_id, new_request_id
from .request_context import WINDOW
from .settings_defaults import purchase_threshold, resolve

_CACHE_KEY = "vita_module_flags"
_MATRIX_CACHE_KEY = "vita_position_matrix"
MATRIX_DOCTYPE = "Vita Position Role Matrix"
METRICS_TOKEN_HEADER = "X-Vita-Metrics-Token"  # tên header, không phải mật khẩu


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
        # Đọc thẳng tabSingles: get_single_value ép trường số chưa lưu thành 0 và che mất mặc định
        rows = frappe.db.sql(
            "select value from `tabSingles` where doctype = %s and field = %s",
            (SETTINGS_DOCTYPE, key),
        )
        from_doc = rows[0][0] if rows else None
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


class VitaApiError(frappe.ValidationError):  # type: ignore[misc]
    """Lỗi API Vita đã chuẩn hoá; lớp con theo mã HTTP do `_error_class` tạo."""

    http_status_code = 400


_ERROR_CLASSES: dict[tuple[int, type | None], type[VitaApiError]] = {}
MAX_PUBLIC_MESSAGE = 200
# Dữ liệu vào sai hình dạng/kiểu (JSON hỏng, thiếu khoá, số không hợp lệ): lỗi của người gọi.
_BAD_INPUT = (ValueError, ArithmeticError, TypeError, KeyError)


def _error_class(status: int, origin: type[VitaError] | None = None) -> type[VitaApiError]:
    """Lớp lỗi API theo mã HTTP; kế thừa thêm lớp lỗi nghiệp vụ gốc để `except ApprovalError` vẫn bắt được."""
    key = (status, origin)
    cls = _ERROR_CLASSES.get(key)
    if cls is None:
        bases: tuple[type, ...] = (VitaApiError,) if origin is None else (VitaApiError, origin)
        if status == 403:  # Frappe và test chờ PermissionError cho mọi lỗi 403
            bases = (*bases[:1], frappe.PermissionError, *bases[1:])
        name = f"VitaApiError{status}" + (f"_{origin.__name__}" if origin else "")
        cls = type(name, bases, {"http_status_code": status})
        _ERROR_CLASSES[key] = cls
    return cls


def _throw(
    status: int,
    code: str,
    text: str,
    correlation_id: str | None,
    origin: type[VitaError] | None = None,
) -> None:
    cid = correlation_id or get_request_id() or new_request_id()
    suffix = f" (ref {cid})"
    message = f"{code}: {text}{suffix}" if text else f"{code}{suffix}"
    frappe.local.response["http_status_code"] = status
    frappe.throw(message, exc=_error_class(status, origin))


def map_errors(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Bộ chuyển lỗi dùng chung cho mọi API (đặt SAU `module_guard`, ngay trên hàm).

    - VitaError -> HTTP theo `http_status`, thông điệp `CODE: <câu do ta soạn> (ref <correlation id>)`;
      lỗi 5xx (InvariantViolation...) chỉ trả mã + ref, chi tiết vào Error Log.
    - ValueError/ArithmeticError/TypeError/KeyError (đầu vào sai) -> 400 ERR_INVALID_INPUT, KHÔNG
      trả lại `str(e)` (có thể lộ cấu trúc nội bộ/chuỗi SQL); lý do thật chỉ ghi log với cùng ref.
    - Ngoại lệ của Frappe (PermissionError, ValidationError, DoesNotExistError, deadlock...) giữ
      nguyên để Frappe xử lý; ngoại lệ lạ khác -> 500 ERR_INTERNAL chung + Error Log.
    """

    @functools.wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> Any:
        try:
            return fn(*a, **kw)
        except VitaError as e:
            cid = e.correlation_id or get_request_id() or new_request_id()
            retry_after = getattr(
                e, "retry_after", None
            )  # lỗi 429 mang số giây: after_request -> Retry-After
            if isinstance(retry_after, int) and retry_after > 0:
                frappe.local.vita_retry_after = retry_after
            if e.http_status >= 500:
                frappe.log_error(title=f"Vita {e.code} ref {cid}", message=frappe.get_traceback())
                _throw(e.http_status, e.code, "", cid)
            text = " ".join(str(e).split())[:MAX_PUBLIC_MESSAGE]
            _throw(e.http_status, e.code, "" if text == e.code else text, cid, type(e))
        except _BAD_INPUT as e:
            cid = get_request_id() or new_request_id()
            frappe.log_error(title=f"Vita ERR_INVALID_INPUT ref {cid}", message=repr(e))
            _throw(400, "ERR_INVALID_INPUT", "invalid input", cid)
        except Exception as e:
            if isinstance(e, frappe.ValidationError | frappe.PermissionError) or (
                type(e).__module__.split(".")[0] == "frappe"
            ):
                raise
            cid = get_request_id() or new_request_id()
            frappe.log_error(title=f"Vita ERR_INTERNAL ref {cid}", message=frappe.get_traceback())
            _throw(500, "ERR_INTERNAL", "", cid)

    return wrapper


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


def active_employee(user_id: str, fields: list[str]) -> Any:
    """Hồ sơ Employee đang làm việc của user, hoặc None.

    Chỉ nhận status = Active và chưa quá `relieving_date` (ngày nghỉ việc còn tính là đang làm).
    Nhân viên đã nghỉ/tạm ngưng/hết hiệu lực không còn vị trí, phòng ban, chi nhánh: mọi quyết định
    quyền dựa trên họ rơi về deny-by-default.
    """
    emp = frappe.db.get_value(
        "Employee",
        {"user_id": user_id, "status": "Active"},
        [*fields, "relieving_date"],
        as_dict=True,
    )
    if not emp:
        return None
    if emp.relieving_date and frappe.utils.getdate(emp.relieving_date) < frappe.utils.getdate():
        return None
    return emp


def _positions_of(uid: str, emp: Any) -> frozenset[str]:
    """Vị trí hiệu lực: chức danh chính + vị trí bổ nhiệm thêm (hợp quyền); nếu người dùng đã chuyển vị trí
    thì thu hẹp về đúng vị trí đó. Nhân viên không còn Active thì không có vị trí nào."""
    if not emp:
        return frozenset()
    rows = frappe.get_all(
        "Vita Employee Position", filters={"user": uid}, fields=["designation", "selected"]
    )
    held = positions.held_positions(emp.designation, [r["designation"] for r in rows])
    chosen = next((r["designation"] for r in rows if r["selected"]), None)
    return positions.effective_positions(held, chosen)


def _current_user(user_id: str | None = None) -> rbac.User:
    # Vị trí/phòng ban/chi nhánh lấy từ Employee (không dùng Role của Frappe làm Vị trí).
    uid = user_id or frappe.session.user
    emp = active_employee(uid, ["designation", "department", "branch"])
    return rbac.User(
        id=uid,
        positions=_positions_of(uid, emp),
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


def grants_of(positions: Iterable[str]) -> list[rbac.Grant]:
    """Mọi quyền ma trận của một tập vị trí (đọc ma trận hiện hành, cache)."""
    matrix = _load_matrix()
    return [g for pos in positions for g in matrix.get(pos, ())]


def caller_grants() -> list[rbac.Grant]:
    return grants_of(_current_user().positions)


def is_system_manager() -> bool:
    return frappe.session.user != "Guest" and matrix_admin.is_admin(frappe.get_roles())


def can(module: str, action: str, record: rbac.Record | None = None) -> bool:
    """Thăm dò quyền: như `check` nhưng không ném và KHÔNG đặt `http_status_code`.
    Dùng thay cho `try: check() except PermissionDeniedError` (ngoại lệ bị nuốt vẫn để lại 403 trên một phản hồi thành công)."""
    if frappe.session.user == "Guest":
        return False
    return rbac.decide(
        _current_user(), _load_matrix(), _requested_modules(), module, action, record
    ).allowed


def can_user(user_id: str, module: str, action: str, record: rbac.Record | None = None) -> bool:
    """Như `can` nhưng cho một user KHÁC người gọi (chia lead, giao việc): không ném, không đặt http_status."""
    if not user_id or user_id == "Guest":
        return False
    return rbac.decide(
        _current_user(user_id), _load_matrix(), _requested_modules(), module, action, record
    ).allowed


def action_predicate(module: str, action: str) -> Callable[[rbac.Record | None], bool]:
    """Bộ lọc không ném lỗi cho danh sách/tìm kiếm: dựng user + ma trận một lần, kiểm từng bản ghi."""
    if frappe.session.user == "Guest":
        return lambda _rec: False
    user = _current_user()
    matrix = _load_matrix()
    requested = _requested_modules()
    return lambda rec: rbac.decide(user, matrix, requested, module, action, rec).allowed


_OWNER_LOOKUP_MAX = 5000


def org_of_owners(owners: Iterable[Any]) -> dict[str, tuple[str | None, str | None]]:
    """(phòng ban, chi nhánh) của Employee đang Active theo `user_id`, cho DocType không có cột này
    (ERPNext Customer...). Owner không có hồ sơ Active -> không có mục (không khớp DEPARTMENT/BRANCH)."""
    ids = sorted({str(o) for o in owners if o})
    if not ids:
        return {}
    rows = frappe.get_all(
        "Employee",
        filters={"user_id": ["in", ids], "status": "Active"},
        fields=["user_id", "department", "branch"],
        limit_page_length=_OWNER_LOOKUP_MAX,
    )
    return {str(r["user_id"]): (r.get("department"), r.get("branch")) for r in rows}


def apply_data_scope(
    module: str,
    action: str,
    rows: Iterable[dict[str, Any]],
    *,
    infer_org_from_owner: bool = False,
) -> list[dict[str, Any]]:
    """Giữ lại các dòng người gọi được `action` theo Data Scope của ma trận Vị trí (5 scope).

    Dùng cho mọi danh sách/tìm kiếm/xuất do service tự dựng (get_all không đi qua hook
    `permission_query_conditions`). Mỗi dòng cần `owner`; `department`/`branch` đọc từ dòng. DocType
    không có hai cột đó (ERPNext Customer) bật `infer_org_from_owner`: lấy phòng/chi nhánh của chủ
    dòng từ hồ sơ Employee. Module tắt, thiếu quyền hoặc khách (Guest) -> danh sách rỗng.
    """
    items = list(rows)
    allow = action_predicate(module, action)
    org = org_of_owners(r.get("owner") for r in items) if infer_org_from_owner else {}
    out: list[dict[str, Any]] = []
    for r in items:
        dept, branch = r.get("department"), r.get("branch")
        if infer_org_from_owner and dept is None and branch is None:
            dept, branch = org.get(str(r.get("owner") or ""), (None, None))
        if allow(rbac.Record(owner=str(r.get("owner") or ""), department=dept, branch=branch)):
            out.append(r)
    return out


@frappe.whitelist(allow_guest=True)
def bootstrap() -> dict[str, Any]:
    # Khách chưa đăng nhập: 200 {guest: true} (không lộ cấu hình) để SPA hiện màn đăng nhập mà
    # trình duyệt không ghi lỗi mạng 401/403 vào console.
    if frappe.session.user == "Guest":
        return {"guest": True}
    eff = registry.effective_state(_requested_modules())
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

    Token cấu hình rỗng = từ chối (không có chế độ mở). Gọi qua
    /api/method/vita_erp.vita_core.frappe_api.metrics (Frappe xử lý /api/* trước website router
    nên không có route /api/vita/metrics trong hooks; nginx có thể rewrite, xem deploy/).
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


def _pending_approvers_for(
    doctype: str, name: str | None, *, stored: bool, memory_text: Any = None
) -> frozenset[str]:
    """Người đang chờ duyệt liên quan tới chứng từ: chính phiếu duyệt, hoặc chứng từ được phiếu trỏ tới.

    `stored`: chứng từ đã có trong DB thì đọc `pending_approvers` của phiếu từ DB, KHÔNG tin bản
    đang nằm trong bộ nhớ (người gọi có thể đã sửa giá trị trên đối tượng trước khi kiểm quyền).
    """
    if doctype == APPROVAL_REQUEST_DOCTYPE:
        text = (
            frappe.db.get_value(doctype, name, "pending_approvers")
            if stored and name
            else memory_text
        )
        return approver_queue.parse_pending(text)
    if not name:
        return frozenset()
    texts = frappe.get_all(
        APPROVAL_REQUEST_DOCTYPE,
        filters={"ref_doctype": doctype, "ref_name": name},
        pluck="pending_approvers",
    )
    out: set[str] = set()
    for t in texts:
        out |= approver_queue.parse_pending(t)
    return frozenset(out)


def stamp_scope(doc: Any, _method: str | None = None) -> None:
    """Hook before_insert cho mọi DocType Vita: đóng dấu phòng ban/chi nhánh của người tạo khi chưa có.

    Không có dấu này, phạm vi DEPARTMENT/BRANCH_WAREHOUSE của ma trận Vị trí không khớp được bản ghi
    (chứng từ bán/mua/hợp đồng/phiếu duyệt) nên Trưởng phòng không thấy chứng từ của phòng mình.
    """
    if not str(doc.doctype).startswith("Vita "):
        return
    meta = frappe.get_meta(doc.doctype)
    wanted = [f for f in ("department", "branch") if meta.has_field(f) and not doc.get(f)]
    if not wanted or frappe.session.user in ("", "Guest"):
        return
    emp = active_employee(frappe.session.user, wanted)
    if emp:
        for f in wanted:
            if emp.get(f):
                doc.set(f, emp.get(f))


def record_of(
    doctype: str, name: str, *, scope_fields: tuple[str, ...] = ("department", "branch")
) -> rbac.Record:
    """Record phạm vi của MỘT chứng từ đã có, đọc từ DB (không từ tham số người gọi).

    Dùng ở mọi API nhận tên chứng từ: `check(module, action, record_of(doctype, name))` để chặn IDOR.
    DocType không có cột phòng ban/chi nhánh (ví dụ Sales Order, Customer của ERPNext) truyền
    `scope_fields=()`: khi đó chỉ phạm vi OWN_ONLY/COMPANY_ALL khớp, DEPARTMENT/BRANCH luôn từ chối.
    Không có chứng từ -> NotFoundError (404).
    """
    row = (
        frappe.db.get_value(doctype, name, ["owner", *scope_fields], as_dict=True) if name else None
    )
    if not row:
        raise NotFoundError(f"{doctype} {name} not found")
    pending = (
        _pending_approvers_for(doctype, name, stored=True)
        if doctype in DOCTYPE_MODULE
        else frozenset[str]()
    )
    return rbac.Record(
        owner=row.owner or "",
        department=getattr(row, "department", None),
        branch=getattr(row, "branch", None),
        pending_approvers=pending,
    )


def verify_approval_result(ref_doctype: str, ref_name: str, status: str, request_name: str) -> bool:
    """Handler kết quả duyệt gọi trước khi đổi chứng từ: phiếu `request_name` phải đúng là phiếu của
    chứng từ này, đúng trạng thái đã báo, và chứng từ không còn phiếu mở nào khác. Sai -> bỏ qua."""
    row = (
        frappe.db.get_value(
            APPROVAL_REQUEST_DOCTYPE,
            request_name,
            ["ref_doctype", "ref_name", "status"],
            as_dict=True,
        )
        if request_name
        else None
    )
    if not row or (row.ref_doctype, row.ref_name, row.status) != (ref_doctype, ref_name, status):
        return False
    others = frappe.get_all(
        APPROVAL_REQUEST_DOCTYPE,
        filters={
            "ref_doctype": ref_doctype,
            "ref_name": ref_name,
            "status": ["in", list(APPROVAL_OPEN_STATUSES)],
        },
        pluck="name",
    )
    return not [n for n in others if n != request_name]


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
    Chứng từ ĐÃ CÓ trong DB: owner/department/branch/pending_approvers lấy từ DB, không từ đối tượng
    trong bộ nhớ (người gọi có thể sửa `doc.owner` rồi mới gọi write/delete/submit/cancel).
    Administrator: Frappe vốn không gọi hook với Administrator; hook cũng cho qua (sau kiểm cờ
    module) để hành vi giống nhau khi gọi trực tiếp. System Manager khác KHÔNG được cho qua: chỉ
    quyền ma trận theo Vị trí mới mở dữ liệu nghiệp vụ (deny by default).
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
    if (user or frappe.session.user) == "Administrator":
        return True
    actor = _current_user(user)
    matrix = _load_matrix()
    name = getattr(doc, "name", None)
    stored = (
        frappe.db.get_value(doc.doctype, name, ["owner", "department", "branch"], as_dict=True)
        if action != "create" and name and doc.doctype not in SINGLE_DOCTYPES
        else None
    )
    if stored:
        owner, department, branch = stored.owner or "", stored.department, stored.branch
    else:  # đang tạo: chưa có owner thì coi người kiểm là chủ
        owner = getattr(doc, "owner", None) or actor.id
        department, branch = getattr(doc, "department", None), getattr(doc, "branch", None)
    pending = (
        _pending_approvers_for(
            doc.doctype,
            name,
            stored=bool(stored),
            memory_text=getattr(doc, "pending_approvers", None),
        )
        if rbac.Scope.APPROVER_QUEUE in _scopes_for(actor, matrix, module, action)
        else frozenset[str]()
    )
    rec = rbac.Record(owner=owner, department=department, branch=branch, pending_approvers=pending)
    return rbac.decide(actor, matrix, requested, module, action, rec).allowed


def _queue_condition(doctype: str, user_id: str) -> str:
    """Điều kiện SQL APPROVER_QUEUE: phiếu duyệt có tên user trong `pending_approvers`, hoặc chứng từ
    được phiếu duyệt như vậy trỏ tới. Giá trị đi qua frappe.db.escape (có thoát ký tự LIKE)."""
    pattern = frappe.db.escape(approver_queue.like_pattern(user_id))
    if doctype == APPROVAL_REQUEST_DOCTYPE:
        return f"`tab{doctype}`.pending_approvers like {pattern}"
    # doctype lấy từ bảng DOCTYPE_MODULE, giá trị đã escape
    return (
        f"`tab{doctype}`.name in (select ar.ref_name from `tab{APPROVAL_REQUEST_DOCTYPE}` ar "
        f"where ar.ref_doctype = {frappe.db.escape(doctype)} and ar.pending_approvers like {pattern})"
    )


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
    """Danh sách: module tắt hoặc không có quyền read -> không thấy dòng nào (Administrator: tất cả)."""
    module = DOCTYPE_MODULE.get(doctype or "")
    if module is None or doctype is None:
        return ""
    requested = _requested_modules()
    if not registry.effective_state(requested).get(module, False):
        return "1=0"
    if (user or frappe.session.user) == "Administrator":
        return ""  # giống has_permission: Administrator thấy mọi dòng (module bật)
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


@frappe.whitelist(methods=["POST"])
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


@frappe.whitelist(methods=["POST"])
def apply_position_template(position: str, template: str) -> dict[str, Any]:
    """Áp mẫu quyền mặc định (vd `warehouse_keeper`) cho một Vị trí. Chỉ System Manager."""
    import json

    return upsert_position_role_matrix(
        position, json.dumps(default_matrix.template_grants(template))
    )


@frappe.whitelist(methods=["POST"])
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
