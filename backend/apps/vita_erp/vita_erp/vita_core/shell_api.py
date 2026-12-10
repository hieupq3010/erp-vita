# pyright: basic
"""API Shell: tìm kiếm chung theo quyền, đã-xem, ghim ứng dụng, menu theo vị trí, tài khoản, khối trang chủ.

Mọi quyết định quyền ở server: tìm kiếm lọc từng bản ghi bằng ma trận Vị trí (scope), không tin FE.
`vita_core` không import `modules.*`: nguồn dữ liệu được tham chiếu bằng tên DocType (chuỗi).
"""

from __future__ import annotations

import json
import logging
from datetime import date
from decimal import Decimal
from typing import Any, cast

import frappe  # type: ignore[import-not-found]

from . import approver_queue, frappe_api, home_catalog, rbac, shell_logic
from .doctype_map import DOCTYPE_MODULE
from .errors import InvalidArgumentError, PermissionDeniedError
from .shell_logic import SearchSource

_LOG = logging.getLogger(__name__)
PREF = "Vita User Pref"
SEEN = "Vita Seen Record"
MENU = "Vita Menu Config"

SOURCES: tuple[SearchSource, ...] = (
    SearchSource("lead", "Lead", "Vita Lead", "mod_crm", "lead_name",
                 ("lead_name", "company_name", "mobile_no", "email_id"), "/vita/crm/leads/{name}", "company_name"),
    SearchSource("deal", "Deal", "Vita Deal", "mod_crm", "title", ("title", "customer"),
                 "/vita/crm/deals/{name}", "customer"),
    SearchSource("contact", "Liên hệ", "Vita CRM Contact", "mod_crm", "first_name",
                 ("first_name", "phone", "email"), "/vita/crm/contacts", "phone"),
    SearchSource("tender", "Gói thầu", "Vita Tender", "mod_tender_moq", "tender_name",
                 ("tender_name", "customer"), "/vita/tender/{name}", "customer"),
    SearchSource("purchase", "Yêu cầu mua", "Vita Purchase Request", "mod_purchase", "title",
                 ("title", "supplier"), "/vita/purchase/{name}", "supplier"),
    SearchSource("sales", "Báo giá", "Vita Sales Quotation", "mod_sales", "customer",
                 ("customer",), "/vita/sales/{name}", "status"),
    SearchSource("contract", "Hợp đồng", "Vita Contract", "mod_contracts", "title",
                 ("title", "party"), "/vita/contracts/{name}", "party"),
    SearchSource("work", "Việc", "Vita Work Item", "mod_projects", "title", ("title",),
                 "/vita/projects/work/{name}", "status"),
)  # fmt: skip
_PER_SOURCE = 25


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _record(row: dict[str, Any]) -> rbac.Record:
    return rbac.Record(
        owner=cast("str", row.get("owner")),
        department=row.get("department"),
        branch=row.get("branch"),
        pending_approvers=approver_queue.parse_pending(row.get("pending_approvers")),
    )


def _is_manager() -> bool:
    return frappe_api.matrix_admin.is_admin(frappe.get_roles())


# ---------------------------------------------------------------- tìm kiếm chung
@frappe.whitelist()
@frappe_api.map_errors
def global_search(q: str, limit: Any = 8) -> dict[str, Any]:
    """Tìm xuyên module. Mỗi bản ghi qua ma trận Vị trí (action read + scope); module tắt không trả."""
    query = shell_logic.clean_query(q)
    cap = max(1, min(int(limit), 20))
    like = f"%{shell_logic.escape_like(query)}%"
    hits: list[dict[str, object]] = []
    groups: dict[str, int] = {}
    effective = frappe_api.registry.effective_state(frappe_api.requested_modules())
    for src in SOURCES:
        if not effective.get(src.module):
            continue
        allow = frappe_api.action_predicate(src.module, "read")
        if not allow(None):
            continue
        or_filters = [[f, "like", like] for f in src.search_fields] + [["name", "like", like]]
        fields = ["name", "owner", src.title_field, "department", "branch"]
        if src.subtitle_field and src.subtitle_field not in fields:
            fields.append(src.subtitle_field)
        if src.doctype in ("Vita Lead", "Vita Deal"):
            fields.append("is_deleted")
        rows = frappe.get_all(src.doctype, fields=fields, or_filters=or_filters,
                              order_by="modified desc", limit_page_length=_PER_SOURCE)  # fmt: skip
        for r in rows:
            if r.get("is_deleted") or not allow(_record(r)):
                continue
            title = _s(r.get(src.title_field)) or _s(r["name"])
            hits.append({"kind": src.key, "label": src.label, "title": title,
                         "subtitle": _s(r.get(src.subtitle_field)) if src.subtitle_field else "",
                         "route": src.route.replace("{name}", _s(r["name"])), "name": _s(r["name"])})  # fmt: skip
    hits += _employee_hits(query, like, effective)
    ranked = shell_logic.rank_hits(query, hits)
    for h in ranked:
        groups[str(h["label"])] = groups.get(str(h["label"]), 0) + 1
    per: dict[str, int] = {}
    out: list[dict[str, object]] = []
    for h in ranked:
        k = str(h["kind"])
        per[k] = per.get(k, 0) + 1
        if per[k] <= cap:
            out.append(h)
    return {"query": query, "hits": out, "groups": groups}


def _employee_hits(query: str, like: str, effective: dict[str, bool]) -> list[dict[str, object]]:
    if not effective.get("mod_hrm"):
        return []
    allow = frappe_api.action_predicate("mod_hrm", "read")
    if not allow(None):
        return []
    rows = frappe.get_all(
        "Employee",
        fields=["name", "employee_name", "designation", "department", "user_id"],
        or_filters=[["employee_name", "like", like], ["name", "like", like]],
        filters={"status": "Active"},
        limit_page_length=_PER_SOURCE,
    )
    out: list[dict[str, object]] = []
    for r in rows:
        rec = rbac.Record(owner=r.get("user_id"), department=r.get("department"), branch=None)
        if allow(rec):
            out.append({"kind": "employee", "label": "Nhân viên", "title": _s(r.get("employee_name")) or _s(r["name"]),
                        "subtitle": _s(r.get("designation")), "route": "/vita/hrm/directory?q=" + _s(r.get("employee_name")),
                        "name": _s(r["name"])})  # fmt: skip
    return out


# ---------------------------------------------------------------- đã xem
def _check_ref(ref_doctype: str, ref_name: str) -> None:
    if ref_doctype not in DOCTYPE_MODULE:
        raise InvalidArgumentError("DocType không hỗ trợ đánh dấu đã xem")
    try:
        doc = frappe.get_doc(ref_doctype, ref_name)
    except frappe.DoesNotExistError as e:
        raise InvalidArgumentError("Bản ghi không tồn tại") from e
    if not frappe.has_permission(ref_doctype, "read", doc=doc):
        raise PermissionDeniedError("Không có quyền xem bản ghi")


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def mark_seen(ref_doctype: str, ref_name: str) -> dict[str, Any]:
    _check_ref(ref_doctype, ref_name)
    user = frappe.session.user
    existing = frappe.get_all(SEEN, filters={"seen_user": user, "ref_doctype": ref_doctype, "ref_name": ref_name},
                              fields=["name"], limit_page_length=1)  # fmt: skip
    now = frappe.utils.now()
    if existing:
        frappe.db.set_value(SEEN, existing[0]["name"], "seen_at", now)
    else:
        frappe.get_doc({"doctype": SEEN, "seen_user": user, "ref_doctype": ref_doctype,
                        "ref_name": ref_name, "seen_at": now}).insert(ignore_permissions=True)  # fmt: skip
    return {"seen": True}


@frappe.whitelist()
@frappe_api.map_errors
def seen_state(ref_doctype: str, ref_name: str) -> dict[str, Any]:
    _check_ref(ref_doctype, ref_name)
    rows = frappe.get_all(SEEN, filters={"ref_doctype": ref_doctype, "ref_name": ref_name},
                          fields=["seen_user", "seen_at"], order_by="seen_at desc", limit_page_length=50)  # fmt: skip
    me = frappe.session.user
    return {"seen_by": [{"user": r["seen_user"], "seen_at": _s(r["seen_at"])} for r in rows],
            "mine": any(r["seen_user"] == me for r in rows)}  # fmt: skip


# ---------------------------------------------------------------- tuỳ chọn người dùng (ghim)
def _pref_get(user: str, key: str) -> Any:
    rows = frappe.get_all(PREF, filters={"pref_user": user, "pref_key": key}, fields=["name", "pref_value"],
                          limit_page_length=1)  # fmt: skip
    if not rows:
        return None, None
    try:
        return rows[0]["name"], json.loads(rows[0]["pref_value"] or "null")
    except ValueError:
        return rows[0]["name"], None


def _pref_set(user: str, key: str, value: Any) -> None:
    if key not in shell_logic.PREF_KEYS:
        raise InvalidArgumentError("Khoá tuỳ chọn không hợp lệ")
    name, _old = _pref_get(user, key)
    raw = json.dumps(value, ensure_ascii=False)
    if name:
        frappe.db.set_value(PREF, name, "pref_value", raw)
    else:
        frappe.get_doc({"doctype": PREF, "pref_user": user, "pref_key": key, "pref_value": raw}).insert(
            ignore_permissions=True)  # fmt: skip


@frappe.whitelist()
@frappe_api.map_errors
def get_pins() -> dict[str, Any]:
    _guard_login()
    _n, v = _pref_get(frappe.session.user, "pinned_apps")
    return {"pinned": shell_logic.normalize_pins(v if isinstance(v, list) else [])}


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def set_pins(pinned: Any) -> dict[str, Any]:
    _guard_login()
    raw = frappe.parse_json(pinned) if isinstance(pinned, str) else pinned
    if not isinstance(raw, list):
        raise InvalidArgumentError("pinned phải là danh sách")
    clean = shell_logic.normalize_pins(raw)
    _pref_set(frappe.session.user, "pinned_apps", clean)
    return {"pinned": clean}


def _guard_login() -> None:
    if frappe.session.user == "Guest":
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("guest")


# ---------------------------------------------------------------- menu theo vị trí
@frappe.whitelist()
@frappe_api.map_errors
def my_menu_config() -> dict[str, Any]:
    """Cấu hình menu áp cho Vị trí của người gọi (vị trí đầu tiên có cấu hình)."""
    _guard_login()
    user = frappe_api._current_user()
    for pos in sorted(user.positions):
        rows = frappe.get_all(MENU, filters={"position": pos}, fields=["items_json", "mobile_pins_json"],
                              limit_page_length=1)  # fmt: skip
        if rows:
            return {"position": pos, "items": json.loads(rows[0]["items_json"] or "[]"),
                    "mobile_pins": json.loads(rows[0]["mobile_pins_json"] or "[]")}  # fmt: skip
    return {"position": "", "items": [], "mobile_pins": []}


@frappe.whitelist()
@frappe_api.map_errors
def get_menu_config(position: str) -> dict[str, Any]:
    frappe_api.require_admin()
    rows = frappe.get_all(MENU, filters={"position": position}, fields=["items_json", "mobile_pins_json"],
                          limit_page_length=1)  # fmt: skip
    if not rows:
        return {"position": position, "items": [], "mobile_pins": []}
    return {"position": position, "items": json.loads(rows[0]["items_json"] or "[]"),
            "mobile_pins": json.loads(rows[0]["mobile_pins_json"] or "[]")}  # fmt: skip


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def save_menu_config(position: str, items: Any, mobile_pins: Any = None) -> dict[str, Any]:
    frappe_api.require_admin()
    if not frappe.db.exists("Designation", position):
        raise InvalidArgumentError("Vị trí không tồn tại")
    items_raw = frappe.parse_json(items) if isinstance(items, str) else (items or [])
    pins_raw = (
        frappe.parse_json(mobile_pins) if isinstance(mobile_pins, str) else (mobile_pins or [])
    )
    clean, pins = shell_logic.validate_menu(items_raw, pins_raw)
    rows = frappe.get_all(
        MENU, filters={"position": position}, fields=["name"], limit_page_length=1
    )
    vals = {
        "items_json": json.dumps(clean, ensure_ascii=False),
        "mobile_pins_json": json.dumps(pins),
    }
    if rows:
        for k, v in vals.items():
            frappe.db.set_value(MENU, rows[0]["name"], k, v)
    else:
        frappe.get_doc({"doctype": MENU, "position": position, **vals}).insert(
            ignore_permissions=True
        )
    frappe_api.write_audit(MENU, position, "save", {"items": len(clean)})
    return {"position": position, "items": clean, "mobile_pins": pins}


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def reset_menu_config(position: str = "") -> dict[str, Any]:
    """Đặt lại menu về mặc định: một vị trí (`position`) hoặc TẤT CẢ (để trống). Chỉ System Manager, có audit."""
    frappe_api.require_admin()
    flt: dict[str, Any] = {"position": position} if position else {}
    names = [
        r["name"] for r in frappe.get_all(MENU, filters=flt, fields=["name"], limit_page_length=500)
    ]
    for n in names:
        frappe.delete_doc(MENU, n, ignore_permissions=True, force=True)
    frappe_api.write_audit(MENU, position or "*", "reset", {"count": len(names)})
    return {"position": position, "reset": len(names)}


# ---------------------------------------------------------------- tài khoản
@frappe.whitelist()
@frappe_api.map_errors
def account_profile() -> dict[str, Any]:
    _guard_login()
    user = frappe.session.user
    u = frappe.db.get_value("User", user, ["full_name", "mobile_no", "email"], as_dict=True) or {}
    emp = frappe_api.active_employee(user, ["employee_name", "designation", "department"])
    _n, bio = _pref_get(user, "bio")
    _a, avatar = _pref_get(user, "avatar")
    return {
        "avatar": _s(avatar),
        "user": user,
        "full_name": _s(u.get("full_name")) or user,
        "email": _s(u.get("email")) or user,
        "mobile_no": _s(u.get("mobile_no")),
        "bio": _s(bio),
        "designation": _s(getattr(emp, "designation", "")) if emp else "",
        "department": _s(getattr(emp, "department", "")) if emp else "",
    }


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def update_profile(fields: Any) -> dict[str, Any]:
    _guard_login()
    raw = frappe.parse_json(fields) if isinstance(fields, str) else (fields or {})
    clean = shell_logic.clean_profile(raw)
    user = frappe.session.user
    if "mobile_no" in clean:
        frappe.db.set_value("User", user, "mobile_no", clean["mobile_no"])
    if "bio" in clean:
        _pref_set(user, "bio", clean["bio"])
    return account_profile()


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def upload_avatar(content: str) -> dict[str, Any]:
    """Đổi ảnh đại diện của CHÍNH MÌNH (base64, PNG/JPEG/WebP, <= 256 KB; kiểm bằng byte đầu, không tin phần mở rộng)."""
    _guard_login()
    data_url = shell_logic.clean_avatar(content)
    _pref_set(frappe.session.user, "avatar", data_url)
    frappe_api.write_audit("User", frappe.session.user, "avatar_set", {"bytes": len(data_url)})
    return account_profile()


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def remove_avatar() -> dict[str, Any]:
    _guard_login()
    _pref_set(frappe.session.user, "avatar", "")
    frappe_api.write_audit("User", frappe.session.user, "avatar_remove", {})
    return account_profile()


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def change_password(old_password: str, new_password: str) -> dict[str, Any]:
    """Đổi mật khẩu của chính mình: bắt buộc nhập đúng mật khẩu cũ; mật khẩu không bao giờ được ghi log."""
    _guard_login()
    user = frappe.session.user
    problem = shell_logic.password_problem(new_password, old_password, user)
    if problem:
        raise InvalidArgumentError(problem)
    from frappe.utils.password import check_password, update_password  # type: ignore[import-not-found]  # frappe chỉ có trên bench/CI

    try:
        check_password(user, old_password)
    except frappe.AuthenticationError as e:
        raise PermissionDeniedError("Mật khẩu hiện tại không đúng") from e
    update_password(user, new_password)
    frappe_api.write_audit("User", user, "change_password", {})
    return {"changed": True}


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def logout_other_devices() -> dict[str, Any]:
    """Đăng xuất mọi phiên khác của chính mình, giữ phiên hiện tại."""
    _guard_login()
    from frappe.sessions import clear_sessions  # type: ignore[import-not-found]  # frappe chỉ có trên bench/CI

    clear_sessions(frappe.session.user, keep_current=True, force=True)
    frappe_api.write_audit("User", frappe.session.user, "logout_other_devices", {})
    return {"done": True}


# ---------------------------------------------------------------- khối trang chủ theo vị trí
_BLOCK_ROWS_MAX = 300


def _block_rows(spec: home_catalog.BlockSpec) -> list[dict[str, Any]]:
    return cast(
        "list[dict[str, Any]]",
        frappe.get_all(spec.doctype, fields=list(spec.fields), order_by="modified desc",
                       limit_page_length=_BLOCK_ROWS_MAX),
    )  # fmt: skip


@frappe.whitelist()
@frappe_api.map_errors
def home_blocks() -> dict[str, Any]:
    """27 khối "Hôm nay" + tối đa 3 nút chính theo persona (suy từ quyền thật).

    Một khối chỉ có mặt khi module bật và vai có quyền `action` của khối; từng bản ghi còn qua
    Data Scope (APPROVER_QUEUE dùng `pending_approvers`). Thiếu bảng/trường không làm hỏng khối khác.
    """
    _guard_login()
    effective = frappe_api.registry.effective_state(frappe_api.requested_modules())
    today = date.today()
    ctx = home_catalog.Ctx(today=today, me=frappe.session.user, now_iso=frappe.utils.now()[:19])
    personas = home_catalog.infer_personas(frappe_api.can)
    blocks: list[dict[str, Any]] = []
    for spec in sorted(home_catalog.BLOCKS, key=lambda b: home_catalog.block_rank(b, personas)):
        if not effective.get(spec.module):
            continue
        allow = frappe_api.action_predicate(spec.module, spec.action)
        if not allow(None):
            continue
        try:
            rows = _block_rows(spec)
        except Exception:  # DocType ngoài (Batch) có thể chưa cài: không làm hỏng cả trang chủ
            _LOG.warning(
                "home_blocks: bỏ qua khối %s (không đọc được %s)",
                spec.id,
                spec.doctype,
                exc_info=True,
            )
            continue
        if spec.scoped:
            rows = [r for r in rows if allow(_record(r))]
        hit, alerts = home_catalog.evaluate(spec, rows, ctx)
        block: dict[str, Any] = {"id": spec.id, "title": spec.title, "module": spec.module, "icon": spec.icon,
                                 "count": len(hit), "alert": alerts, "route": spec.route,
                                 "items": [home_catalog.item_of(spec, r) for r in hit[: home_catalog.ITEMS_SHOWN]]}  # fmt: skip
        if spec.count_amount:
            block["amount"] = str(
                sum((home_catalog.dec(r.get(spec.count_amount)) for r in hit), Decimal(0))
            )
        blocks.append(block)
    actions = home_catalog.pick_actions(personas, frappe_api.can)
    return {"blocks": blocks, "personas": list(personas), "generated": today.isoformat(),
            "actions": [{"id": a.id, "label": a.label, "route": a.route, "icon": a.icon} for a in actions]}  # fmt: skip


NOTE_TYPE = "Comment"


def _note_row(r: dict[str, Any]) -> dict[str, Any]:
    return {"name": r["name"], "author": r.get("owner") or r.get("comment_email") or "", "content": r.get("content") or "",
            "at": _s(r.get("creation")), "mine": (r.get("owner") or "") == frappe.session.user}  # fmt: skip


@frappe.whitelist()
@frappe_api.map_errors
def list_notes(ref_doctype: str, ref_name: str) -> dict[str, Any]:
    """Luồng trao đổi của một chứng từ (chỉ ghi chú người dùng, không gồm audit)."""
    _check_ref(ref_doctype, ref_name)
    rows = frappe.get_all("Comment", filters={"reference_doctype": ref_doctype, "reference_name": ref_name, "comment_type": NOTE_TYPE},
                          fields=["name", "owner", "content", "creation"], order_by="creation asc", limit_page_length=200)  # fmt: skip
    return {"items": [_note_row(r) for r in rows]}


def _check_comment(ref_doctype: str, ref_name: str) -> None:
    """Ghi/sửa/xoá ghi chú cần action `comment` (không phải `read`) trên đúng chứng từ cha, trong Data Scope
    của người gọi (record đọc từ DB). Chỉ có `read` -> 403."""
    frappe_api.check(
        DOCTYPE_MODULE[ref_doctype], "comment", frappe_api.record_of(ref_doctype, ref_name)
    )


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def post_note(ref_doctype: str, ref_name: str, content: str) -> dict[str, Any]:
    _check_ref(ref_doctype, ref_name)
    _check_comment(ref_doctype, ref_name)
    text = shell_logic.clean_note(content)
    doc = frappe.get_doc({"doctype": "Comment", "comment_type": NOTE_TYPE, "reference_doctype": ref_doctype,
                          "reference_name": ref_name, "content": text}).insert(ignore_permissions=True)  # fmt: skip
    return _note_row(
        {
            "name": doc.name,
            "owner": frappe.session.user,
            "content": text,
            "creation": frappe.utils.now(),
        }
    )


def _own_note(name: str) -> Any:
    try:
        doc = frappe.get_doc("Comment", name)
    except frappe.DoesNotExistError as e:
        raise InvalidArgumentError("Ghi chú không tồn tại") from e
    if doc.comment_type != NOTE_TYPE:
        raise InvalidArgumentError("Không phải ghi chú trao đổi")
    if doc.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ sửa/xoá ghi chú của chính mình")
    _check_ref(doc.reference_doctype, doc.reference_name)
    _check_comment(doc.reference_doctype, doc.reference_name)
    return doc


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def edit_note(name: str, content: str) -> dict[str, Any]:
    doc = _own_note(name)
    text = shell_logic.clean_note(content)
    frappe.db.set_value("Comment", name, "content", text)
    return _note_row({"name": name, "owner": doc.owner, "content": text, "creation": doc.creation})


@frappe.whitelist(methods=["POST"])
@frappe_api.map_errors
def delete_note(name: str) -> dict[str, Any]:
    _own_note(name)
    frappe.delete_doc("Comment", name, ignore_permissions=True)
    return {"deleted": True}
