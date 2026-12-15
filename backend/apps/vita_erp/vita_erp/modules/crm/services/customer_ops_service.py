"""Vận hành khách hàng: tab chăm sóc, nhóm động (segment), quyền sở hữu, đề nghị cập nhật dữ liệu nhạy cảm.

Mọi danh sách khách đi qua `customer_scope.visible_customer_names` (Data Scope 5 loại). Nhóm động chỉ
chạy trên khách người gọi được đọc: cùng điều kiện, người khác nhau thấy tập khác nhau, không lộ chéo.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify, rbac, registry
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import (
    action_predicate,
    can,
    check,
    get_setting,
    requested_modules,
    write_audit,
)

from ..domain import customerops as co
from ..domain import provinces as prov
from ..domain.party import Party, canonical_phone, find_duplicates, require_text, tax_key
from . import customer_scope as cs

MODULE = "mod_crm"
CUSTOMER = "Customer"
DEAL = "Vita Deal"
SEGMENT = "Vita Customer Segment"
OWNERSHIP = "Vita Customer Ownership"
CHANGE = "Vita Data Change Request"
TABS = ("care", "mine", "all", "dealer")
_DEALER_WORDS = ("đại lý", "npp", "nhà phân phối", "distributor", "dealer")


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _d(v: Any) -> date | None:
    try:
        return date.fromisoformat(_s(v)[:10]) if v else None
    except ValueError:
        return None


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(
        owner=doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def _stamp() -> dict[str, Any]:
    from vita_erp.vita_core.frappe_api import active_employee

    emp = active_employee(frappe.session.user, ["department", "branch"])
    return (
        {"department": getattr(emp, "department", None), "branch": getattr(emp, "branch", None)}
        if emp
        else {}
    )


def ownership_days() -> int:
    try:
        return max(1, int(get_setting("vita_crm_ownership_days")))
    except (TypeError, ValueError):
        return co.DEFAULT_OWNERSHIP_DAYS


# ---------------------------------------------------------------- dữ kiện + danh sách
def _active_owners(names: list[str]) -> dict[str, dict[str, Any]]:
    if not names:
        return {}
    rows = frappe.get_all(OWNERSHIP, filters={"customer": ["in", names], "status": "ACTIVE"},
                          fields=["name", "customer", "owner_user", "valid_until", "assigned_on"],
                          limit_page_length=cs.SCAN_MAX)  # fmt: skip
    return {_s(r["customer"]): r for r in rows}


def _scoped_customers(search: str = "") -> list[dict[str, Any]]:
    kw: dict[str, Any] = {
        "fields": ["name", "customer_name", "customer_type", "tax_id", "mobile_no", "email_id", "customer_group",
                   "territory", "owner", "creation", "modified"],
        "order_by": "modified desc", "limit_page_length": cs.SCAN_MAX,
    }  # fmt: skip
    needle = search.strip()[:100]
    if needle:
        like = f"%{needle}%"
        kw["or_filters"] = [
            ["customer_name", "like", like],
            ["tax_id", "like", like],
            ["mobile_no", "like", like],
        ]
    rows = frappe.get_all(CUSTOMER, **kw)
    keep = cs.visible_customer_names(rows)
    return [r for r in rows if r["name"] in keep]


def _deal_facts(names: set[str]) -> dict[str, dict[str, Any]]:
    allow = action_predicate(MODULE, "read")
    rows = frappe.get_all(DEAL, fields=["customer", "status", "amount", "modified", "is_deleted", "owner", "department", "branch"],
                          limit_page_length=cs.SCAN_MAX)  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = _s(r.get("customer"))
        if (
            c not in names
            or r.get("is_deleted")
            or not allow(
                rbac.Record(
                    owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")
                )
            )
        ):
            continue
        f = out.setdefault(c, {"open": 0, "won": Decimal(0), "last": None})
        if r["status"] == "Open":
            f["open"] += 1
        elif r["status"] == "Won":
            f["won"] += Decimal(str(r.get("amount") or 0))
        m = _d(r.get("modified"))
        if m and (f["last"] is None or m > f["last"]):
            f["last"] = m
    return out


def _facts(
    r: dict[str, Any], deal: dict[str, Any] | None, own: dict[str, Any] | None, today: date
) -> dict[str, object]:
    created, touched = _d(r.get("creation")), _d(r.get("modified"))
    last = max([x for x in (touched, (deal or {}).get("last")) if x], default=created)
    return {
        "customer_group": _s(r.get("customer_group")) or None, "customer_type": _s(r.get("customer_type")) or None,
        "territory": _s(r.get("territory")) or None, "owner_user": _s(own["owner_user"]) if own else "",
        "has_tax_id": bool(tax_key(_s(r.get("tax_id")))), "open_deals": (deal or {}).get("open", 0),
        "won_amount": str((deal or {}).get("won", Decimal(0))),
        "customer_age_days": (today - created).days if created else None,
        "idle_days": (today - last).days if last else None, "owned": own is not None,
    }  # fmt: skip


def list_customers(tab: str = "all", search: str = "") -> list[dict[str, Any]]:
    """Danh sách khách có sở hữu + lý do cần chăm; `tab`: care | mine | all | dealer."""
    check(MODULE, "read")
    if tab not in TABS:
        raise InvalidArgumentError("Tab khách không hợp lệ")
    today, me = date.today(), frappe.session.user
    rows = _scoped_customers(search)
    names = [r["name"] for r in rows]
    owners, deals = _active_owners(names), _deal_facts(set(names))
    out: list[dict[str, Any]] = []
    for r in rows:
        own = owners.get(r["name"])
        valid = _d(own["valid_until"]) if own else None
        state = co.ownership_state(valid, today) if own else "NONE"
        f = _facts(r, deals.get(r["name"]), own, today)
        mine = bool(own and own["owner_user"] == me)
        idle, open_n = f["idle_days"], f["open_deals"]
        reasons = (
            co.care_reasons(state, idle if isinstance(idle, int) else None, int(str(open_n)))
            if mine
            else []
        )
        if tab == "mine" and not mine:
            continue
        if tab == "care" and not reasons:
            continue
        if tab == "dealer" and not any(
            w in _s(r.get("customer_group")).casefold() for w in _DEALER_WORDS
        ):
            continue
        out.append({
            "name": r["name"], "customer_name": r["customer_name"], "customer_type": _s(r.get("customer_type")),
            "tax_id": _s(r.get("tax_id")), "mobile_no": _s(r.get("mobile_no")), "customer_group": _s(r.get("customer_group")),
            "open_deals": f["open_deals"], "idle_days": f["idle_days"],
            "owner_user": _s(own["owner_user"]) if own else "", "ownership": state,
            "valid_until": _s(valid) if valid else "", "mine": mine, "care": reasons,
        })  # fmt: skip
    return out[:500]


# ---------------------------------------------------------------- nhóm động
def _clean_rules(raw: Any) -> list[dict[str, object]]:
    return co.rules_to_json(co.validate_rules(raw))


def save_segment(
    segment_name: str, rules: Any, description: str = "", is_shared: Any = 0, name: str = ""
) -> dict[str, Any]:
    check(MODULE, "write")
    title = " ".join(_s(segment_name).split())
    if not title or len(title) > 80:
        raise InvalidArgumentError("Tên nhóm từ 1 đến 80 ký tự")
    clean = _clean_rules(rules)
    shared = 1 if str(is_shared).lower() in ("1", "true") else 0
    if name:
        doc = frappe.get_doc(SEGMENT, name, for_update=True)
        if doc.owner != frappe.session.user:
            raise PermissionDeniedError("Chỉ người tạo mới sửa được nhóm")
        doc.update({"segment_name": title, "description": _s(description)[:300], "rules_json": json.dumps(clean, ensure_ascii=False),
                    "is_shared": shared})  # fmt: skip
        doc.save()
    else:
        doc = frappe.get_doc({"doctype": SEGMENT, "segment_name": title, "description": _s(description)[:300],
                              "rules_json": json.dumps(clean, ensure_ascii=False), "is_shared": shared, **_stamp()})  # fmt: skip
        doc.insert()
    write_audit(SEGMENT, doc.name, "save", {"rules": len(clean), "shared": shared})
    return {"name": doc.name, "segment_name": title}


def list_segments() -> list[dict[str, Any]]:
    check(MODULE, "read")
    me = frappe.session.user
    allow = action_predicate(MODULE, "read")
    rows = frappe.get_all(SEGMENT, fields=["name", "segment_name", "description", "rules_json", "is_shared", "owner", "department", "branch"],
                          order_by="modified desc", limit_page_length=300)  # fmt: skip
    out = []
    for r in rows:
        if r["owner"] != me and not (
            r.get("is_shared")
            and allow(
                rbac.Record(
                    owner=r["owner"], department=r.get("department"), branch=r.get("branch")
                )
            )
        ):
            continue
        out.append({"name": r["name"], "segment_name": r["segment_name"], "description": _s(r.get("description")),
                    "rules": json.loads(r.get("rules_json") or "[]"), "is_shared": bool(r.get("is_shared")), "mine": r["owner"] == me})  # fmt: skip
    return out


def delete_segment(name: str) -> dict[str, Any]:
    check(MODULE, "write")
    row = frappe.db.get_value(SEGMENT, name, ["owner"], as_dict=True)
    if not row:
        raise NotFoundError(f"{SEGMENT} {name} not found")
    if row.owner != frappe.session.user:
        raise PermissionDeniedError("Chỉ người tạo mới xoá được nhóm")
    frappe.delete_doc(SEGMENT, name, ignore_permissions=True)
    write_audit(SEGMENT, name, "delete", {})
    return {"name": name, "deleted": True}


def preview_segment(rules: Any) -> dict[str, Any]:
    """Không ghi DB: đếm + liệt kê khách (trong Data Scope của người gọi) khớp các điều kiện."""
    check(MODULE, "read")
    parsed = co.validate_rules(rules)
    return _run(parsed)


def segment_customers(name: str) -> dict[str, Any]:
    check(MODULE, "read")
    rows = [s for s in list_segments() if s["name"] == name]
    if not rows:
        raise NotFoundError(f"{SEGMENT} {name} not found")
    return {**_run(co.validate_rules(rows[0]["rules"])), "segment": rows[0]["segment_name"]}


def _run(rules: tuple[co.Rule, ...]) -> dict[str, Any]:
    today = date.today()
    rows = _scoped_customers()
    names = [r["name"] for r in rows]
    owners, deals = _active_owners(names), _deal_facts(set(names))
    hits = [
        r
        for r in rows
        if co.segment_matches(rules, _facts(r, deals.get(r["name"]), owners.get(r["name"]), today))
    ]
    return {"count": len(hits), "total": len(rows),
            "customers": [{"name": r["name"], "customer_name": r["customer_name"], "customer_group": _s(r.get("customer_group")),
                           "mobile_no": _s(r.get("mobile_no"))} for r in hits[:200]]}  # fmt: skip


# ---------------------------------------------------------------- quyền sở hữu
def _lock_active(customer: str) -> Any:
    rows = frappe.get_all(
        OWNERSHIP,
        filters={"customer": customer, "status": "ACTIVE"},
        fields=["name"],
        limit_page_length=5,
    )
    return [frappe.get_doc(OWNERSHIP, r["name"], for_update=True) for r in rows]


def assign_owner(
    customer: str, owner_user: str = "", days: Any = None, note: str = ""
) -> dict[str, Any]:
    """Nhận khách (bỏ trống `owner_user` = chính mình) hoặc giao khách cho người khác (cần `approve`)."""
    check(MODULE, "write")
    cs.require_customer_visible(customer)
    me = frappe.session.user
    target = owner_user.strip() or me
    n = int(days) if days not in (None, "") else ownership_days()
    active = _lock_active(customer)
    current = _s(active[0].owner_user) if active else None
    if target != me and not can(MODULE, "approve"):
        raise PermissionDeniedError("Chỉ quản lý mới giao khách cho người khác")
    co.check_claim(current, me, can(MODULE, "approve"))
    if not frappe.db.exists("User", target):
        raise InvalidArgumentError("Người nhận không tồn tại")
    today = date.today()
    for a in active:
        a.status = "RELEASED"
        a.save(ignore_permissions=True)
    doc = frappe.get_doc({"doctype": OWNERSHIP, "customer": customer, "owner_user": target, "status": "ACTIVE", "assigned_on": today,
                          "valid_until": co.default_valid_until(today, n), "assigned_by": me, "note": _s(note)[:200], **_stamp()})  # fmt: skip
    doc.insert()
    write_audit(CUSTOMER, customer, "ownership", {"to": target, "from": current or "", "days": n})
    if target != me:
        notify.notify([target], "customer.assigned", f"Bạn được giao khách {customer}", "", f"/vita/crm/customers/{quote(customer, safe='')}",
                      dedupe_key=f"cust-assign:{doc.name}")  # fmt: skip
    return {
        "name": doc.name,
        "customer": customer,
        "owner_user": target,
        "valid_until": _s(doc.valid_until)[:10],
    }


def _own_or_manage(customer: str) -> list[Any]:
    cs.require_customer_visible(customer)
    active = _lock_active(customer)
    if not active:
        raise InvalidArgumentError("Khách chưa có người sở hữu")
    if active[0].owner_user != frappe.session.user and not can(MODULE, "approve"):
        raise PermissionDeniedError("Chỉ chủ sở hữu hoặc quản lý mới thao tác được")
    return active


def extend_owner(customer: str, days: Any = None) -> dict[str, Any]:
    check(MODULE, "write")
    active = _own_or_manage(customer)
    n = int(days) if days not in (None, "") else ownership_days()
    new_until = co.default_valid_until(
        max(date.today(), _d(active[0].valid_until) or date.today()), n
    )
    active[0].valid_until = new_until
    active[0].save(ignore_permissions=True)
    write_audit(CUSTOMER, customer, "ownership_extend", {"until": new_until.isoformat()})
    return {"customer": customer, "valid_until": new_until.isoformat()}


def release_owner(customer: str) -> dict[str, Any]:
    check(MODULE, "write")
    active = _own_or_manage(customer)
    active[0].status = "RELEASED"
    active[0].save(ignore_permissions=True)
    write_audit(CUSTOMER, customer, "ownership_release", {"owner": _s(active[0].owner_user)})
    return {"customer": customer, "released": True}


def expire_due(today: date | None = None) -> int:
    """Job hằng ngày: sở hữu quá hạn -> EXPIRED, báo chủ cũ. Trả số dòng đã hết hạn."""
    now = today or date.today()
    rows = frappe.get_all(
        OWNERSHIP,
        filters={"status": "ACTIVE"},
        fields=["name", "customer", "owner_user", "valid_until"],
        limit_page_length=cs.SCAN_MAX,
    )
    n = 0
    for r in rows:
        v = _d(r.get("valid_until"))
        if v is not None and v >= now:
            continue
        frappe.db.set_value(OWNERSHIP, r["name"], "status", "EXPIRED")
        notify.notify([_s(r["owner_user"])], "customer.ownership_expired", f"Hết hạn sở hữu khách {r['customer']}",
                      "Nhận lại khách nếu vẫn đang chăm sóc.", f"/vita/crm/customers/{quote(str(r['customer']), safe='')}", dedupe_key=f"own-exp:{r['name']}")  # fmt: skip
        n += 1
    return n


def expire_daily() -> None:
    if registry.effective_state(requested_modules()).get(MODULE, False):
        expire_due()


# ---------------------------------------------------------------- đề nghị cập nhật dữ liệu nhạy cảm
def request_change(customer: str, field: str, new_value: str, reason: str = "") -> dict[str, Any]:
    check(MODULE, "write")
    cs.require_customer_visible(customer)
    old = _s(frappe.db.get_value(CUSTOMER, customer, field)) if field in co.SENSITIVE_FIELDS else ""
    value = co.validate_change(field, old, new_value)
    why = " ".join(_s(reason).split())[:300]
    if not why:
        raise InvalidArgumentError("Cần nêu lý do đề nghị")
    if frappe.db.exists(CHANGE, {"customer": customer, "field_name": field, "status": "PENDING"}):
        raise InvalidArgumentError("Đã có đề nghị đang chờ duyệt cho trường này")
    doc = frappe.get_doc({"doctype": CHANGE, "customer": customer, "field_name": field, "old_value": old, "new_value": value,
                          "reason": why, "status": "PENDING", **_stamp()})  # fmt: skip
    doc.insert()
    write_audit(CHANGE, doc.name, "request", {"customer": customer, "field": field})
    return {"name": doc.name, "status": "PENDING"}


def list_changes(status: str = "") -> list[dict[str, Any]]:
    check(MODULE, "read")
    allow = action_predicate(MODULE, "read")
    flt: dict[str, Any] = {"status": status} if status else {}
    rows = frappe.get_all(CHANGE, filters=flt, fields=["name", "customer", "field_name", "old_value", "new_value", "reason", "status",
                                                      "decided_by", "decision_note", "owner", "department", "branch", "creation"],
                          order_by="creation desc", limit_page_length=300)  # fmt: skip
    me = frappe.session.user
    return [
        {k: _s(v) for k, v in r.items() if k not in ("department", "branch")} | {"mine": r["owner"] == me}
        for r in rows if allow(rbac.Record(owner=r["owner"], department=r.get("department"), branch=r.get("branch")))
    ]  # fmt: skip


def decide_change(name: str, approve: Any, note: str = "") -> dict[str, Any]:
    doc = frappe.get_doc(CHANGE, name, for_update=True)
    check(MODULE, "approve", _record(doc))
    co.check_decider(_s(doc.owner), frappe.session.user)
    if doc.status != "PENDING":
        raise InvalidArgumentError(f"Đề nghị đã {doc.status}")
    ok = str(approve).lower() in ("1", "true")
    if ok:
        cur = _s(frappe.db.get_value(CUSTOMER, doc.customer, doc.field_name))
        if cur != _s(doc.old_value):
            raise InvalidArgumentError(
                "Dữ liệu khách đã thay đổi sau khi đề nghị, hãy tạo đề nghị mới"
            )
        co.validate_change(doc.field_name, cur, _s(doc.new_value))
        frappe.db.set_value(CUSTOMER, doc.customer, doc.field_name, doc.new_value)
    doc.status = "APPROVED" if ok else "REJECTED"
    doc.decided_by = frappe.session.user
    doc.decision_note = " ".join(_s(note).split())[:300]
    doc.save(ignore_permissions=True)
    write_audit(
        CHANGE,
        name,
        "approve" if ok else "reject",
        {"customer": doc.customer, "field": doc.field_name},
    )
    notify.notify([_s(doc.owner)], "customer.change_decided", f"Đề nghị cập nhật khách {doc.customer}: {'đã duyệt' if ok else 'bị từ chối'}",
                  doc.decision_note, f"/vita/crm/customers/{quote(str(doc.customer), safe='')}", dedupe_key=f"chg:{name}:{doc.status}")  # fmt: skip
    return {"name": name, "status": doc.status}


# ---------------------------------------------------------------- tạo khách ngay trong form deal
def create_customer(fields: dict[str, Any], force: bool = False) -> dict[str, Any]:
    """Tạo khách nhanh. Trùng tên/SĐT/MST -> trả DUPLICATES (không ghi) trừ khi `force`; người tạo được gán sở hữu."""
    check(MODULE, "create")
    name = require_text(_s(fields.get("customer_name")), "Tên khách hàng", 140)
    kind = _s(fields.get("customer_type")) or "Company"
    if kind not in co.CUSTOMER_TYPES:
        raise InvalidArgumentError("Loại khách không hợp lệ")
    tax = _s(fields.get("tax_id")).strip()
    if tax and len(tax_key(tax)) == 0:
        raise InvalidArgumentError("Mã số thuế cần tối thiểu 10 chữ số")
    province = prov.canonical(_s(fields.get("province")))  # chỉ nhận 34 tỉnh, thành; rỗng = chưa rõ
    raw_phone = _s(fields.get("mobile_no")).strip()
    phone = canonical_phone(raw_phone) if raw_phone else ""
    if raw_phone and not phone:
        raise InvalidArgumentError("Số điện thoại không hợp lệ")
    rows = frappe.get_all(
        CUSTOMER, fields=["name", "customer_name", "tax_id", "mobile_no"], limit_page_length=5000
    )
    existing = [
        Party(r["name"], r["customer_name"], _s(r.get("mobile_no")), _s(r.get("tax_id")))
        for r in rows
    ]
    dups = find_duplicates(name, phone or "", tax, existing)
    if dups and not force:
        return {
            "status": "DUPLICATES",
            "matches": [{"customer": d.party_id, "reasons": list(d.reasons)} for d in dups],
        }
    doc = frappe.get_doc({"doctype": CUSTOMER, "customer_name": name, "customer_type": kind, "tax_id": tax,
                          "mobile_no": phone or "", "territory": province or None}).insert(ignore_permissions=True)  # fmt: skip
    me, today = frappe.session.user, date.today()
    frappe.get_doc({"doctype": OWNERSHIP, "customer": doc.name, "owner_user": me, "status": "ACTIVE", "assigned_on": today,
                    "valid_until": co.default_valid_until(today, ownership_days()), "assigned_by": me, "note": "Tạo khách mới", **_stamp()}).insert()  # fmt: skip
    write_audit(CUSTOMER, doc.name, "create_inline", {"forced": bool(force), "province": province})
    return {"status": "CREATED", "name": doc.name, "customer_name": name, "province": province}


def list_provinces() -> list[str]:
    check(MODULE, "read")
    return list(prov.ALL)
