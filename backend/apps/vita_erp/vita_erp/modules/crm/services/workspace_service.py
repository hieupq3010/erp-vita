"""Dịch vụ không gian làm việc CRM: chi tiết Lead/Deal, danh sách khách/liên hệ, thùng rác (xoá mềm).

Quyền kiểm ở server (`check`); bản ghi đã xoá mềm bị loại khỏi mọi danh sách thường.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import (
    action_predicate,
    apply_data_scope,
    check,
    requested_modules,
    write_audit,
)

from ..domain import deal as dl
from ..domain import lead as ld
from ..domain import trash as tr
from . import customer_scope as cs

MODULE = "mod_crm"
LEAD = "Vita Lead"
DEAL = "Vita Deal"
CONTACT = "Vita CRM Contact"
TENDER = "Vita Tender"
TENDER_MODULE = "mod_tender_moq"
KINDS = {"deal": DEAL, "lead": LEAD}
_PIPELINE_FILTER_MAX = 200


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(
        owner=doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def _get(doctype: str, name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(doctype, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{doctype} {name} not found") from e


def _like(term: str) -> str:
    return f"%{ld.escape_like(term)}%"


def _s(v: Any) -> str:
    return "" if v is None else str(v)


# ---------------------------------------------------------------- Lead
def get_lead(name: str) -> dict[str, Any]:
    doc = _get(LEAD, name)
    check(MODULE, "read", _record(doc))
    conv = frappe.get_all(
        "Vita CRM Conversion",
        filters={"lead": name},
        fields=["customer", "contact", "deal", "creation"],
        limit_page_length=1,
    )
    data = {
        k: _s(getattr(doc, k, ""))
        for k in ("name", "lead_name", "company_name", "mobile_no", "email_id", "city",
                  "source", "tax_id", "status", "lead_owner", "owner", "modified")
    }  # fmt: skip
    data["tags"] = _s(getattr(doc, "tags", ""))
    data["last_contact_on"] = _s(getattr(doc, "last_contact_on", ""))[:10]
    data["escalation_level"] = _s(getattr(doc, "escalation_level", 0) or 0)
    data["score"] = _s(getattr(doc, "score", 0) or 0)
    data["band"] = ld.score_band(int(getattr(doc, "score", 0) or 0))
    data["open"] = "1" if ld.is_open(doc.status) else "0"
    data["is_deleted"] = "1" if getattr(doc, "is_deleted", 0) else "0"
    return {"lead": data, "conversion": conv[0] if conv else None}


_LEAD_EDITABLE = ("lead_name", "company_name", "mobile_no", "email_id", "city", "source", "tax_id")


def update_lead(name: str, fields: dict[str, Any]) -> dict[str, Any]:
    doc = _get(LEAD, name, lock=True)
    check(MODULE, "write", _record(doc))
    if doc.status == ld.CONVERTED:
        raise InvalidArgumentError("Lead đã chuyển đổi, không sửa được")
    merged = {k: _s(getattr(doc, k, "")) for k in _LEAD_EDITABLE}
    merged.update({k: _s(v).strip() for k, v in fields.items() if k in _LEAD_EDITABLE})
    clean = ld.validate_new_lead(merged)
    for k in _LEAD_EDITABLE:
        if k in clean:
            setattr(doc, k, clean[k])
    doc.save()
    write_audit(LEAD, name, "update", {"keys": sorted(k for k in fields if k in _LEAD_EDITABLE)})
    return {"name": name}


# ---------------------------------------------------------------- Deal
def pipelines() -> list[dict[str, Any]]:
    check(MODULE, "read")
    return [
        {
            "pipeline": p,
            "stages": [
                {"stage": s.name, "probability": s.probability, "max_days": s.max_days} for s in st
            ],
        }
        for p, st in dl.PIPELINES.items()
    ]


def list_deals(
    search: str = "", pipeline: str = "", status: str = "", mine: bool = False, limit: int = 200
) -> list[dict[str, Any]]:
    check(MODULE, "read")
    filters: dict[str, Any] = {}
    if pipeline:
        filters["pipeline"] = pipeline
    if status:
        filters["status"] = status
    if mine:
        filters["sales_person"] = frappe.session.user
    rows = frappe.get_all(
        DEAL,
        filters=filters,
        fields=["name", "title", "customer", "pipeline", "stage", "stage_since", "amount",
                "probability", "status", "sales_person", "is_deleted", "modified", "owner", "department", "branch"],
        order_by="modified desc",
        limit_page_length=min(int(limit), 500),
    )  # fmt: skip
    allow = action_predicate(MODULE, "read")
    rows = [
        r
        for r in rows
        if allow(
            rbac.Record(
                owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")
            )
        )
    ]
    needle = search.strip().lower()[:100]
    out = []
    for r in rows:
        if not tr.is_live(r):
            continue
        if needle and needle not in f"{r['title']} {r['customer']}".lower():
            continue
        out.append(r)
    return out


def get_deal(name: str) -> dict[str, Any]:
    doc = _get(DEAL, name)
    check(MODULE, "read", _record(doc))
    today = date.today()
    stage = dl.get_stage(doc.pipeline, doc.stage)
    since = doc.stage_since or today
    if isinstance(since, datetime):
        since = since.date()
    sla = dl.stage_sla(stage, since, today)
    lines = [
        {"item": _s(ln.item), "qty": _s(ln.qty), "rate": _s(ln.rate), "amount": _s(ln.amount)}
        for ln in (doc.get("lines") or [])
    ]
    data = {
        k: _s(getattr(doc, k, ""))
        for k in ("name", "title", "customer", "lead", "pipeline", "stage", "status", "amount",
                  "probability", "sales_person", "lost_reason", "product_line", "owner")
    }  # fmt: skip
    tenders = _visible_tenders(doc.customer, 20) if doc.customer else []
    return {
        "deal": data,
        "lines": lines,
        "reachable": list(dl.reachable_stages(doc.pipeline, doc.stage)),
        "sla": {
            "days_in_stage": sla.days_in_stage,
            "max_days": sla.max_days,
            "overdue": sla.overdue,
            "days_over": sla.days_over,
        },
        "tenders": tenders,
    }


# ---------------------------------------------------------------- Khách / liên hệ
def list_customers(search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    """Khách trong Data Scope của người gọi (5 scope, xem `customer_scope`). Quét tối đa 5000 dòng rồi lọc
    scope, sau đó mới cắt theo `limit` để trang không bị hụt vì dòng bị loại."""
    check(MODULE, "read")
    needle = search.strip()[:100]
    kw: dict[str, Any] = {
        "fields": [
            "name",
            "customer_name",
            "customer_type",
            "tax_id",
            "mobile_no",
            "customer_group",
            "owner",
        ],
        "order_by": "modified desc",
        "limit_page_length": cs.SCAN_MAX,
    }
    if needle:
        kw["or_filters"] = [
            ["customer_name", "like", _like(needle)],
            ["tax_id", "like", _like(needle)],
        ]
    rows = frappe.get_all("Customer", **kw)
    keep = cs.visible_customer_names(rows)
    rows = [r for r in rows if r["name"] in keep][: min(int(limit), 500)]
    deals = apply_data_scope(
        MODULE,
        "read",
        frappe.get_all(
            DEAL,
            fields=["customer", "status", "is_deleted", "owner", "department", "branch"],
            limit_page_length=cs.SCAN_MAX,
        ),
    )
    open_deals: dict[str, int] = {}
    for d in deals:
        if tr.is_live(d) and d["status"] == "Open":
            open_deals[d["customer"]] = open_deals.get(d["customer"], 0) + 1
    return [
        {
            **{k: v for k, v in dict(r).items() if k != "owner"},
            "open_deals": open_deals.get(r["name"], 0),
        }
        for r in rows
    ]


def list_contacts(search: str = "", customer: str = "", limit: int = 200) -> list[dict[str, Any]]:
    """Liên hệ trong Data Scope của người gọi (owner/phòng/chi nhánh của từng liên hệ)."""
    check(MODULE, "read")
    filters: dict[str, Any] = {"customer": customer} if customer else {}
    kw: dict[str, Any] = {
        "fields": [
            "name",
            "customer",
            "first_name",
            "phone",
            "email",
            "owner",
            "department",
            "branch",
        ],
        "filters": filters,
        "order_by": "modified desc",
        "limit_page_length": cs.SCAN_MAX,
    }
    needle = search.strip()[:100]
    if needle:
        kw["or_filters"] = [["first_name", "like", _like(needle)], ["phone", "like", _like(needle)],
                            ["email", "like", _like(needle)]]  # fmt: skip
    rows = apply_data_scope(
        MODULE, "read", frappe.get_all(CONTACT, **kw), infer_org_from_owner=True
    )
    return [
        {k: v for k, v in dict(r).items() if k not in ("owner", "department", "branch")}
        for r in rows[: min(int(limit), 500)]
    ]


def _visible_tenders(customer: str, limit: int) -> list[dict[str, Any]]:
    """Gói thầu của khách mà người gọi được đọc ở module tender_moq (quyền + data scope từng bản ghi).
    Không import chéo module: dùng `action_predicate` của vita_core. Module nguồn tắt -> rỗng."""
    if not registry.effective_state(requested_modules()).get(TENDER_MODULE):
        return []
    allowed = action_predicate(TENDER_MODULE, "read")
    rows = frappe.get_all(
        TENDER,
        filters={"customer": customer},
        fields=[
            "name",
            "tender_name",
            "status",
            "won_qty",
            "called_qty",
            "owner",
            "department",
            "branch",
        ],
        limit_page_length=500,
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        rec = rbac.Record(
            owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")
        )
        if allowed(rec):
            out.append(
                {k: r.get(k) for k in ("name", "tender_name", "status", "won_qty", "called_qty")}
            )
        if len(out) >= limit:
            break
    return out


def customer_tabs(customer: str) -> dict[str, Any]:
    """Tab Deal / Gói thầu / Liên hệ của hồ sơ khách (khách phải nằm trong Data Scope)."""
    check(MODULE, "read")
    cs.require_customer_visible(customer)
    deals = [r for r in list_deals(limit=500) if r["customer"] == customer]
    contacts = list_contacts(customer=customer)
    return {"deals": deals, "contacts": contacts, "tenders": _visible_tenders(customer, 50)}


# ---------------------------------------------------------------- Thùng rác
def soft_delete(kind: str, name: str, reason: str) -> dict[str, Any]:
    doctype = KINDS.get(kind)
    if doctype is None:
        raise InvalidArgumentError(f"Loại không hợp lệ: {kind}")
    doc = _get(doctype, name, lock=True)
    check(MODULE, "delete", _record(doc))
    why = tr.clean_reason(reason)
    if doctype == DEAL:
        tr.check_deal_deletable(_s(doc.status))
    if getattr(doc, "is_deleted", 0):
        return {"name": name, "deleted": True}
    doc.is_deleted = 1
    doc.deleted_reason = why
    doc.deleted_by = frappe.session.user
    doc.deleted_at = datetime.now()
    doc.save()
    write_audit(doctype, name, "soft_delete", {"reason": why})
    return {"name": name, "deleted": True}


_ACL_FIELDS = ("department", "branch")


def _row_record(r: Any) -> rbac.Record:
    return rbac.Record(owner=r.get("owner"), department=r.get("department"), branch=r.get("branch"))


def trash_list(kind: str = "all") -> list[dict[str, Any]]:
    check(MODULE, "delete")
    allowed = action_predicate(MODULE, "delete")  # lọc từng bản ghi theo owner/phòng/chi nhánh
    k = tr.normalize_kind(kind)
    out: list[dict[str, Any]] = []
    for key, doctype in KINDS.items():
        if k not in ("all", key):
            continue
        title = "title" if key == "deal" else "lead_name"
        rows = frappe.get_all(
            doctype,
            fields=[
                "name",
                f"{title} as label",
                "deleted_reason",
                "deleted_by",
                "deleted_at",
                "is_deleted",
                "owner",
                "department",
                "branch",
            ],
            order_by="modified desc",
            limit_page_length=500,
        )
        out.extend(
            {k: v for k, v in {**r, "kind": key}.items() if k not in _ACL_FIELDS}
            for r in rows
            if r.get("is_deleted") and allowed(_row_record(r))
        )
    return out


def restore(kind: str, name: str) -> dict[str, Any]:
    doctype = KINDS.get(kind)
    if doctype is None:
        raise InvalidArgumentError(f"Loại không hợp lệ: {kind}")
    doc = _get(doctype, name, lock=True)
    check(MODULE, "delete", _record(doc))
    doc.is_deleted = 0
    doc.deleted_reason = ""
    doc.save()
    write_audit(doctype, name, "restore", {})
    return {"name": name, "deleted": False}


def purge(kind: str, name: str) -> dict[str, Any]:
    """Xoá hẳn: chỉ bản ghi đang ở thùng rác; FE phải xác nhận trước."""
    doctype = KINDS.get(kind)
    if doctype is None:
        raise InvalidArgumentError(f"Loại không hợp lệ: {kind}")
    doc = _get(doctype, name, lock=True)
    check(MODULE, "delete", _record(doc))
    if not getattr(doc, "is_deleted", 0):
        raise InvalidArgumentError("Chỉ xoá hẳn được bản ghi trong thùng rác")
    write_audit(doctype, name, "purge", {})
    # quyền "delete" đã kiểm ở trên theo ma trận Vita (record-level); DocPerm Employee không có delete nên phải bỏ qua kiểm Frappe
    frappe.delete_doc(doctype, name, ignore_permissions=True, ignore_missing=False)
    return {"name": name, "purged": True}
