"""Dịch vụ CRM (ORM Frappe): Lead, Deal, Khách 360, chuyển đổi idempotent.

Mọi quyết định nghiệp vụ nằm ở `domain/` (hàm thuần); file này chỉ đọc/ghi và kiểm quyền server.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import notify, rbac
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import (
    action_predicate,
    active_employee,
    check,
    requested_modules,
    write_audit,
)
from vita_erp.vita_core.invariants import assert_invariant

from .. import ports
from ..domain import convert as cv
from ..domain import deal as dl
from ..domain import lead as ld
from ..domain.c360 import ProfileFields, aggregate_360
from ..domain.party import Party, canonical_phone
from . import customer_scope as cs
from . import funnel_service, lead_ops_service

MODULE = "mod_crm"
LEAD = "Vita Lead"
DEAL = "Vita Deal"
CONVERSION = "Vita CRM Conversion"


def _record(doc: Any) -> rbac.Record:
    return rbac.Record(
        owner=doc.owner,
        department=getattr(doc, "department", None),
        branch=getattr(doc, "branch", None),
    )


def _scope_of() -> dict[str, Any]:
    """Phòng ban/chi nhánh của người tạo: để ma trận Vị trí (scope DEPARTMENT/BRANCH) áp được lên bản ghi."""
    emp = active_employee(frappe.session.user, ["department", "branch"])
    return (
        {"department": getattr(emp, "department", None), "branch": getattr(emp, "branch", None)}
        if emp
        else {}
    )


def _visible(rows: list[dict[str, Any]], allow: Any) -> list[dict[str, Any]]:
    return [
        r for r in rows
        if allow(rbac.Record(owner=r.get("owner"), department=r.get("department"), branch=r.get("branch")))
    ]  # fmt: skip


def _dec(v: Any) -> Decimal:
    return Decimal(str(v if v not in (None, "") else 0))


def _get(doctype: str, name: str, *, lock: bool = False) -> Any:
    try:
        return frappe.get_doc(doctype, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{doctype} {name} not found") from e


# ---------------------------------------------------------------- Lead
def list_leads(kind: str = "dang_mo", search: str = "", limit: int = 200) -> list[dict[str, Any]]:
    check(MODULE, "read")
    user = frappe.session.user
    rows = frappe.get_all(
        LEAD,
        fields=["name", "lead_name", "company_name", "mobile_no", "email_id", "city", "source",
                "status", "lead_owner", "score", "owner", "modified", "is_deleted", "department", "branch"],
        order_by="modified desc",
        limit_page_length=min(int(limit), 500),
    )  # fmt: skip
    rows = _visible(rows, action_predicate(MODULE, "read"))
    needle = search.strip().lower()[:100]
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("is_deleted") or not ld.matches_filter(
            kind, r["status"], r.get("lead_owner") or "", user
        ):
            continue
        hay = f"{r['lead_name']} {r['company_name']} {r['mobile_no']} {r['email_id']}".lower()
        if needle and needle not in hay:
            continue
        out.append({**r, "band": ld.score_band(int(r.get("score") or 0))})
    return out


def create_lead(fields: dict[str, str], auto_assign: bool = False) -> dict[str, Any]:
    """Tạo lead. `auto_assign`: giao ngay cho người đang trực ít lead nhất (không ai trực thì giữ người tạo)."""
    check(MODULE, "create")
    clean = ld.validate_new_lead(fields)
    score = ld.score_lead(
        ld.LeadScoreInput(
            source=clean.get("source", ""),
            mobile_no=clean.get("mobile_no", ""),
            email_id=clean.get("email_id", ""),
            company_name=clean.get("company_name", ""),
            lead_name=clean.get("lead_name", ""),
            city=clean.get("city", ""),
        )
    )
    doc = frappe.get_doc(
        {"doctype": LEAD, **clean, "status": "Open", "lead_owner": frappe.session.user,
         "score": score, "waiting_since": datetime.now(), **_scope_of()}
    )  # fmt: skip
    doc.insert()
    write_audit(LEAD, doc.name, "create", {"score": score})
    assignee = frappe.session.user
    if auto_assign:
        pick = lead_ops_service.pick_assignee(doc)
        if pick and pick != frappe.session.user:
            lead_ops_service.hand_over(doc, pick, "Giao tự động theo người đang trực")
            assignee = pick
    return {"name": doc.name, "score": score, "band": ld.score_band(score), "lead_owner": assignee}


def ensure_channel_lead(source: str, phone: str, name: str) -> dict[str, Any]:
    """Lead từ kênh chat (Zalo/Facebook/Webchat): dùng lại lead đang mở cùng SĐT, không có thì tạo và giao cho
    người đang trực ít lead nhất; người nhận được báo ngay (tương đương script "Lead mới từ kênh" của Novamed)."""
    check(MODULE, "create")
    canon = canonical_phone(phone) if phone.strip() else None
    if phone.strip() and canon is None:
        raise InvalidArgumentError("Số điện thoại không hợp lệ")
    label = name.strip() or (canon or "")
    if not label:
        raise InvalidArgumentError("Cần tên hoặc số điện thoại của khách để tạo lead")
    if canon:
        for r in frappe.get_all(
            LEAD,
            fields=["name", "mobile_no", "status", "lead_owner", "is_deleted"],
            limit_page_length=5000,
        ):
            if (
                not r.get("is_deleted")
                and ld.is_open(str(r.get("status") or ""))
                and canonical_phone(str(r.get("mobile_no") or "")) == canon
            ):
                return {
                    "name": r["name"],
                    "created": False,
                    "lead_owner": r.get("lead_owner") or "",
                }
    res = create_lead(
        {"lead_name": label, "mobile_no": canon or "", "source": source}, auto_assign=True
    )
    owner = str(res["lead_owner"])
    if owner and owner != frappe.session.user:
        notify.notify([owner], "lead.channel", f"Khách mới nhắn qua {source}: {label}", "Mở lead để trả lời.",
                      f"/vita/crm/leads/{res['name']}", dedupe_key=f"lead-channel:{res['name']}")  # fmt: skip
    return {"name": res["name"], "created": True, "lead_owner": owner}


def set_lead_status(name: str, new_status: str) -> dict[str, Any]:
    doc = _get(LEAD, name, lock=True)
    check(MODULE, "write", _record(doc))
    ld.check_lead_transition(doc.status, new_status, via_convert=False)
    doc.status = new_status
    doc.save()
    write_audit(LEAD, name, "status", {"to": new_status})
    return {"name": name, "status": new_status}


# ---------------------------------------------------------------- Deal
def deal_board(pipeline: str) -> dict[str, Any]:
    """Các cột kanban của một luồng + deal theo bước + SLA (suy thuần từ mốc vào bước)."""
    check(MODULE, "read")
    stages = dl.stages_of(pipeline)
    rows = frappe.get_all(
        DEAL,
        filters={"pipeline": pipeline},
        fields=["name", "title", "customer", "stage", "stage_since", "amount", "sales_person",
                "status", "owner", "is_deleted", "department", "branch"],
        order_by="modified desc",
        limit_page_length=500,
    )  # fmt: skip
    rows = _visible([r for r in rows if not r.get("is_deleted")], action_predicate(MODULE, "read"))
    today = date.today()
    by_stage: dict[str, list[dict[str, Any]]] = {s.name: [] for s in stages}
    stage_map = {s.name: s for s in stages}
    for r in rows:
        st = stage_map.get(r["stage"])
        if st is None:
            continue
        since = r["stage_since"] or today
        sla = dl.stage_sla(st, since, today)
        by_stage[st.name].append({**r, "sla": asdict(sla),
                                  "reachable": dl.reachable_stages(pipeline, st.name)})  # fmt: skip
    return {
        "pipeline": pipeline,
        "columns": [
            {"stage": s.name, "probability": s.probability, "max_days": s.max_days,
             "phase": dl.phase_of(s), "deals": by_stage[s.name]}
            for s in stages
        ],
    }  # fmt: skip


def create_deal(
    title: str, customer: str, pipeline: str, lines: list[dict[str, Any]] | None = None,
    manual_amount: Any = 0,
) -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create")
    first = dl.first_stage(pipeline)
    parsed = [
        dl.DealLine(str(x.get("item", "")), _dec(x.get("qty")), _dec(x.get("rate")))
        for x in (lines or [])
    ]
    value = dl.deal_value(parsed, _dec(manual_amount))
    doc = frappe.get_doc(
        {"doctype": DEAL, "title": title.strip()[:140] or customer, "customer": customer,
         "pipeline": pipeline, "stage": first.name, "stage_since": date.today(),
         "probability": first.probability, "status": dl.status_of(first),
         "amount": str(value), "product_line": dl.product_line_of(pipeline) or "",
         "sales_person": frappe.session.user, **_scope_of(),
         "lines": [{"item": x.item, "qty": str(x.qty), "rate": str(x.rate),
                    "amount": str(dl.line_amount(x))} for x in dl.clean_lines(parsed)]}
    )  # fmt: skip
    doc.insert()
    write_audit(DEAL, doc.name, "create", {"pipeline": pipeline})
    return {"name": doc.name, "amount": str(value), "stage": first.name}


def move_deal(name: str, stage: str, lost_reason: str = "", reopen: bool = False) -> dict[str, Any]:
    doc = _get(DEAL, name, lock=True)
    check(MODULE, "write", _record(doc))
    change = dl.check_stage_change(
        doc.pipeline, doc.stage, stage, lost_reason=lost_reason, reopen=bool(reopen)
    )
    doc.stage = change.stage
    doc.stage_since = date.today()
    doc.probability = change.probability
    doc.status = change.status
    if change.lost_reason:
        doc.lost_reason = change.lost_reason
    doc.save()
    write_audit(DEAL, name, "stage", {"from": doc.get_doc_before_save().stage
                                      if doc.get_doc_before_save() else "", "to": change.stage})  # fmt: skip
    return {"name": name, "stage": change.stage, "status": change.status,
            "probability": change.probability}  # fmt: skip


def funnel(scope_all: bool = False) -> dict[str, Any]:
    """Phễu trọng số + phần mở rộng (mục tiêu quý, chuyển bước, tỷ lệ thắng, đứng yên). Data Scope áp từng deal."""
    check(MODULE, "read")
    rows = [r for r in funnel_service.visible_deals(scope_all) if r["status"] == "Open"]
    deals = [dl.FunnelDeal(r["pipeline"], r["sales_person"], _dec(r["amount"]),
                           int(r["probability"] or 0), r["status"]) for r in rows]  # fmt: skip
    return {
        "by_pipeline": {k: str(v) for k, v in dl.weighted_pipeline(deals).items()},
        "by_sales": {k: str(v) for k, v in dl.weighted_by_sales(deals).items()},
        **funnel_service.advanced(scope_all),
    }


# ---------------------------------------------------------------- Khách 360
def customer_360(customer: str) -> dict[str, Any]:
    check(MODULE, "read")
    cs.require_customer_visible(customer)  # 404 nếu không có, 403 nếu ngoài Data Scope
    req = requested_modules()
    c = frappe.get_doc("Customer", customer)
    orders = ports.orders_port(req)
    rec = ports.receivable_port(req)
    tk = ports.tickets_port(req)
    ct = ports.contracts_port(req)
    result = aggregate_360(
        customer,
        ProfileFields(
            name=c.customer_name or "",
            phone=getattr(c, "mobile_no", "") or "",
            email=getattr(c, "email_id", "") or "",
            address=getattr(c, "primary_address", "") or "",
            tax_id=getattr(c, "tax_id", "") or "",
            birthday=None,
            group=getattr(c, "customer_group", "") or "",
            owner=c.owner or "",
        ),
        orders.orders(customer),
        orders.order_bags(customer),
        rec.outstanding(customer),
        tk.tickets(customer),
        ct.contracts(customer),
        date.today(),
        ports.available_sources(req),
    )
    return _jsonable(result)


def _jsonable(obj: Any) -> Any:
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _jsonable(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(obj, list | tuple):
        return [_jsonable(v) for v in obj]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(obj, Decimal | date):
        return str(obj)
    return obj


# ---------------------------------------------------------------- Chuyển đổi
def _request(lead: Any, opts: dict[str, Any]) -> cv.ConversionRequest:
    snap = cv.LeadSnapshot(
        name=lead.name, lead_name=lead.lead_name or "", company_name=lead.company_name or "",
        mobile_no=lead.mobile_no or "", email_id=lead.email_id or "", city=lead.city or "",
        source=lead.source or "", status=lead.status, lead_owner=lead.lead_owner or "",
        tax_id=getattr(lead, "tax_id", "") or "",
    )  # fmt: skip
    return cv.ConversionRequest(
        lead=snap, caller=frappe.session.user, with_deal=bool(opts.get("with_deal")),
        pipeline=str(opts.get("pipeline") or ""), sales_person=str(opts.get("sales_person") or ""),
        force_create=bool(opts.get("force_create")),
        link_customer_id=str(opts.get("link_customer_id") or ""),
        want_quotation=bool(opts.get("want_quotation")),
        want_contract=bool(opts.get("want_contract")),
    )  # fmt: skip


def _existing_parties() -> list[Party]:
    rows = frappe.get_all("Customer", fields=["name", "customer_name", "tax_id"],
                          limit_page_length=5000)  # fmt: skip
    phones = {
        r["link_name"]: r["phone"]
        for r in frappe.get_all(
            "Vita CRM Contact", fields=["customer as link_name", "phone"], limit_page_length=20000
        )
    }
    return [Party(r["name"], r["customer_name"], phones.get(r["name"], ""), r.get("tax_id") or "")
            for r in rows]  # fmt: skip


def _existing_conversion(lead: str) -> cv.ConversionRec | None:
    key = cv.conversion_key(lead)
    if not frappe.db.exists(CONVERSION, key):
        return None
    d = frappe.get_doc(CONVERSION, key)
    return cv.ConversionRec(key, lead, d.customer, d.contact, d.deal or "", d.quotation_key or "",
                            d.contract_key or "", d.lead_source or "", d.lead_city or "")  # fmt: skip


def simulate_convert(lead: str, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """KHÔNG ghi DB: cho biết sẽ tạo gì / trùng ai / đã chuyển chưa."""
    doc = _get(LEAD, lead)
    check(MODULE, "read", _record(doc))
    plan = cv.plan_conversion(_request(doc, opts or {}), _existing_parties(),
                              _existing_conversion(lead))  # fmt: skip
    return _jsonable(plan)  # type: ignore[no-any-return]


def convert_lead(lead: str, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Idempotent: khoá lead FOR UPDATE, kiểm bản ghi chuyển đổi, rồi ghi tất cả hoặc không gì."""
    doc = _get(LEAD, lead, lock=True)
    check(MODULE, "write", _record(doc))
    req = _request(doc, opts or {})
    plan = cv.plan_conversion(req, _existing_parties(), _existing_conversion(lead))
    if not plan.writes:
        return _jsonable(plan)  # type: ignore[no-any-return]  # ALREADY/DUPLICATES: không ghi gì
    # Đã `check(write)` ở bản ghi lead: các bản ghi phát sinh ghi qua service (DocPerm Employee chỉ đọc).
    cust_id = plan.reuse_customer_id
    if plan.customer is not None:
        cust = frappe.get_doc(
            {"doctype": "Customer", "customer_name": plan.customer.name,
             "customer_type": plan.customer.kind, "tax_id": plan.customer.tax_id}
        ).insert(ignore_permissions=True)  # fmt: skip
        cust_id = cust.name
    assert plan.contact is not None
    contact = frappe.get_doc(
        {"doctype": "Vita CRM Contact", "customer": cust_id, "first_name": plan.contact.first_name,
         "phone": canonical_phone(plan.contact.phone) or plan.contact.phone,
         "email": plan.contact.email}
    ).insert(ignore_permissions=True)  # fmt: skip
    deal_id = ""
    if plan.deal is not None:
        deal_doc = frappe.get_doc(
            {"doctype": DEAL, "title": plan.customer.name if plan.customer else cust_id,
             "customer": cust_id, "pipeline": plan.deal.pipeline, "stage": plan.deal.stage,
             "stage_since": date.today(), "probability": plan.deal.probability, "status": "Open",
             "product_line": plan.deal.product_line, "sales_person": plan.deal.sales_person,
             "lead": lead, "amount": "0", **_scope_of()}
        ).insert(ignore_permissions=True)  # fmt: skip
        deal_id = deal_doc.name
    down = ports.downstream_port(requested_modules())
    quotation = (
        down.create_quotation(plan.quotation_key, cust_id, deal_id) if plan.quotation_key else ""
    )
    contract = (
        down.create_contract(plan.contract_key, cust_id, deal_id) if plan.contract_key else ""
    )
    frappe.get_doc(
        {"doctype": CONVERSION, "conversion_key": plan.key, "lead": lead, "customer": cust_id,
         "contact": contact.name, "deal": deal_id, "quotation_key": quotation,
         "contract_key": contract, "lead_source": doc.source, "lead_city": doc.city}
    ).insert(ignore_permissions=True)  # fmt: skip
    ld.check_lead_transition(doc.status, ld.CONVERTED, via_convert=True)
    doc.status = ld.CONVERTED
    doc.save(ignore_permissions=True)
    assert_invariant(_existing_conversion(lead) is not None, "crm.convert_recorded")
    write_audit(LEAD, lead, "convert", {"customer": cust_id, "deal": deal_id})
    return {"status": cv.PLAN_CREATE, "customer": cust_id, "contact": contact.name,
            "deal": deal_id, "quotation": quotation, "contract": contract}  # fmt: skip
