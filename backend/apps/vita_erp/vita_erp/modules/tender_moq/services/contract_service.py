"""Hợp đồng thầu chi tiết: header chuẩn Date/SLA, 4 tab (danh mục hàng, đơn gọi, phụ lục + hồ sơ pháp lý, giao hàng + công nợ)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ..domain import tower
from ..domain.contract_quota import quota_breakdown
from ..domain.errors import AiUnavailableError
from ..domain.shelf_life_fefo import Requirement
from ..ports import tender_ai
from . import common as c
from .logic import parse_date, to_dec

CLOSED = ("Closed", "Terminated", "Cancelled")
DOC_TYPES = (
    "BID_DECISION",
    "CONTRACT",
    "ANNEX",
    "AUTHORIZATION",
    "REGISTRATION",
    "GUARANTEE",
    "OTHER",
)
DOC_STATUS = ("VERIFIED", "PENDING", "MISSING")
_FIELDS = [
    "name",
    "tender_name",
    "customer",
    "contract_no",
    "start_date",
    "end_date",
    "contract_value",
    "tender_type",
    "bid_decision_no",
    "won_qty",
    "amended_delta",
    "tolerance_percent",
    "called_qty",
    "status",
    "min_shelf_life_months",
    "min_shelf_life_ratio",
    "require_full_compliance",
    "delivery_sla_days",
    "department",
    "branch",
    "owner",
]


def _get(tender: str) -> Any:
    try:
        return frappe.get_doc(c.TENDER, tender)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"hợp đồng thầu {tender} không tồn tại") from e


def standard_label(months: Decimal, ratio: Decimal, full: bool) -> str:
    """Chuẩn Date của thầu bằng tiếng Việt: còn >= N tháng, >= x% vòng đời, đủ CO/CQ."""
    parts: list[str] = []
    if months > 0:
        parts.append(f"còn từ {c.s(months)} tháng")
    if ratio > 0:
        parts.append(f"từ {(ratio * 100).quantize(Decimal('0.1')).normalize():f}% vòng đời")
    if full:
        parts.append("đủ CO/CQ/số đăng ký")
    return "Chuẩn Date: " + ", ".join(parts) if parts else "Không yêu cầu chuẩn Date"


def _d(v: Any) -> str | None:
    return str(v)[:10] if v else None


def _header(t: Any, today: date) -> dict[str, Any]:
    q = quota_breakdown(
        to_dec(t.won_qty),
        to_dec(t.amended_delta),
        to_dec(t.tolerance_percent),
        to_dec(t.called_qty),
    )
    months, ratio, full = (
        to_dec(t.min_shelf_life_months),
        to_dec(t.min_shelf_life_ratio),
        bool(t.require_full_compliance),
    )
    end = parse_date(t.end_date) if t.end_date else None
    days_left = (end - today).days if end else None
    return {
        "name": t.name, "tender_name": t.tender_name, "hospital": t.customer or "", "contract_no": t.contract_no or "", "bid_decision_no": t.bid_decision_no or "",
        "tender_type": t.tender_type or "", "status": t.status or "", "start_date": _d(t.start_date), "end_date": _d(t.end_date), "days_left": days_left,
        "contract_value": c.s(to_dec(t.contract_value)), "won_qty": c.s(to_dec(t.won_qty)), "amended_delta": c.s(to_dec(t.amended_delta)),
        "tolerance_percent": c.s(to_dec(t.tolerance_percent)), "called_qty": c.s(to_dec(t.called_qty)),
        "quota": {k: str(v) for k, v in q.items()}, "tone": tower.usage_tone(q["usage_pct"]),
        "min_shelf_life_months": c.s(months), "min_shelf_life_ratio": c.s(ratio), "require_full_compliance": full, "delivery_sla_days": int(t.delivery_sla_days or 0),
        "standard_label": standard_label(months, ratio, full), "sla_label": f"SLA giao hàng {int(t.delivery_sla_days)} ngày" if t.delivery_sla_days else "Chưa đặt SLA giao hàng",
        "expiring_soon": days_left is not None and 0 <= days_left <= 60,
    }  # fmt: skip


def list_contracts() -> dict[str, Any]:
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    today = c.today()
    rows = c.visible_rows(
        frappe.get_all(c.TENDER, fields=_FIELDS, order_by="creation desc", limit_page_length=500)
    )
    cos = frappe.get_all(
        c.CALL_OFF,
        filters={"status": "Open"},
        fields=["tender", "sla_risk_level", "allocation_status"],
        limit_page_length=5000,
    )
    out = []
    for t in rows:
        h = _header(t, today)
        mine = [x for x in cos if x.tender == t.name]
        out.append(
            {
                **h,
                "open_call_offs": len(mine),
                "red_call_offs": sum(1 for x in mine if x.sla_risk_level == "RED"),
            }
        )
    return {"rows": out, "caps": {"create": c.allowed(c.MODULE, "create")}}


def detail(tender: str) -> dict[str, Any]:
    t = _get(tender)
    check(c.MODULE, "read", c.rec_of(t))
    today = c.today()
    head = _header(t, today)
    sla_days = int(t.delivery_sla_days or 0)
    months, ratio, full = (
        to_dec(t.min_shelf_life_months),
        to_dec(t.min_shelf_life_ratio),
        bool(t.require_full_compliance),
    )
    cos = frappe.get_all(
        c.CALL_OFF,
        filters={"tender": tender},
        fields=[
            "name",
            "qty",
            "delivery_date",
            "status",
            "allocation_status",
            "sla_risk_level",
            "hospital_doc_ref",
            "received_on",
        ],
        order_by="delivery_date asc",
        limit_page_length=500,
    )
    live = {x.name for x in cos if x.status != "Cancelled"}
    colines = [
        ln
        for ln in frappe.get_all(
            c.CALL_OFF_LINE,
            fields=["call_off", "item", "qty", "allocated_qty", "shortage_qty"],
            limit_page_length=10000,
        )
        if ln.call_off in {x.name for x in cos}
    ]
    called: dict[str, Decimal] = {}
    short: dict[str, Decimal] = {}
    for ln in colines:
        if ln.call_off in live:
            called[ln.item] = called.get(ln.item, Decimal(0)) + to_dec(ln.qty)
        short[ln.call_off] = short.get(ln.call_off, Decimal(0)) + to_dec(ln.shortage_qty)
    titems = frappe.get_all(
        c.TENDER_ITEM,
        filters={"tender": tender},
        fields=["name", "item", "qty", "unit_price", "category"],
        order_by="creation asc",
        limit_page_length=500,
    )
    names = c.item_names(i.item for i in titems)
    check_day = today + timedelta(days=sla_days)
    items = []
    for i in titems:
        st = c.item_stock(
            i.item,
            Requirement(
                delivery_date=check_day,
                min_months=months,
                min_ratio=ratio,
                require_full_compliance=full,
            ),
        )
        won, done, price = to_dec(i.qty), called.get(i.item, Decimal(0)), to_dec(i.unit_price)
        items.append({
            "name": i.name, "item": i.item, "item_name": names.get(i.item, i.item), "category": i.category or "", "won_qty": c.s(won), "called_qty": c.s(done), "remaining": c.s(max(Decimal(0), won - done)),
            "unit_price": c.s(price), "value": c.s(won * price), "physical": c.s(st.physical), "eligible": c.s(st.eligible), "eligible_short": st.eligible < max(Decimal(0), won - done) and (won - done) > 0,
        })  # fmt: skip
    deliveries = frappe.get_all(
        c.TENDER_DELIVERY,
        filters={"tender": tender},
        fields=[
            "name",
            "call_off",
            "delivered_on",
            "qty",
            "amount",
            "invoice_no",
            "due_date",
            "paid_amount",
        ],
        order_by="delivered_on desc",
        limit_page_length=500,
    )
    d_rows, billed, paid, overdue_amt, delivered_qty = (
        [],
        Decimal(0),
        Decimal(0),
        Decimal(0),
        Decimal(0),
    )
    for d in deliveries:
        amt, pd = to_dec(d.amount), to_dec(d.paid_amount)
        due = parse_date(d.due_date) if d.due_date else None
        owed = amt - pd
        late = (today - due).days if due and owed > 0 and today > due else 0
        billed, paid, delivered_qty = billed + amt, paid + pd, delivered_qty + to_dec(d.qty)
        if late:
            overdue_amt += owed
        d_rows.append({"name": d.name, "call_off": d.call_off or "", "delivered_on": _d(d.delivered_on), "qty": c.s(to_dec(d.qty)), "amount": c.s(amt), "invoice_no": d.invoice_no or "", "due_date": _d(d.due_date), "paid_amount": c.s(pd), "outstanding": c.s(owed), "overdue_days": late})  # fmt: skip
    annexes = frappe.get_all(
        c.ANNEX,
        filters={"tender": tender},
        fields=["name", "annex_no", "delta_qty", "signed_on", "note", "owner"],
        order_by="creation asc",
        limit_page_length=200,
    )
    docs = frappe.get_all(
        c.TENDER_DOC,
        filters={"tender": tender},
        fields=["name", "doc_type", "title", "ref_no", "issued_on", "expires_on", "status"],
        order_by="creation asc",
        limit_page_length=200,
    )
    ai_on = c.module_on(c.AI_MODULE)
    ai_ok, ai_reason = (False, "")
    if ai_on:
        ai_ok, ai_reason = tender_ai().available()
    return {
        **head,
        "items": items,
        "call_offs": [{"name": x.name, "hospital_doc_ref": x.hospital_doc_ref or "", "qty": c.s(to_dec(x.qty)), "delivery_date": _d(x.delivery_date), "status": x.status, "allocation_status": x.allocation_status or "RECEIVED", "sla_risk_level": x.sla_risk_level or "", "shortage": c.s(short.get(x.name, Decimal(0)))} for x in cos],
        "annexes": [{"name": a.name, "annex_no": a.annex_no, "delta_qty": c.s(to_dec(a.delta_qty)), "signed_on": _d(a.signed_on), "note": a.note or "", "by": a.owner} for a in annexes],
        "documents": [{"name": d.name, "doc_type": d.doc_type or "OTHER", "title": d.title or "", "ref_no": d.ref_no or "", "issued_on": _d(d.issued_on), "expires_on": _d(d.expires_on), "status": d.status or "PENDING", "expired": bool(d.expires_on and parse_date(d.expires_on) < today)} for d in docs],
        "deliveries": d_rows,
        "debt": {"delivered_qty": c.s(delivered_qty), "billed": c.s(billed), "paid": c.s(paid), "outstanding": c.s(billed - paid), "overdue": c.s(overdue_amt)},
        "ai": {"module_on": ai_on, "available": ai_ok, "reason": ai_reason},
        "caps": {"write": c.allowed(c.MODULE, "write", t), "create": c.allowed(c.MODULE, "create", t)},
    }  # fmt: skip


# ------------------------------------------------------------------ chỉnh điều khoản
def _decimal_terms(f: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("min_shelf_life_months", "min_shelf_life_ratio", "contract_value"):
        if k in f:
            v = to_dec(f[k])
            if v < 0 or (k == "min_shelf_life_ratio" and v > 1):
                raise InvalidArgumentError(
                    "Số tháng/giá trị không được âm; tỷ lệ hạn dùng trong khoảng 0 đến 1."
                )
            out[k] = float(v)
    if "delivery_sla_days" in f:
        n = int(to_dec(f["delivery_sla_days"]))
        if n < 0:
            raise InvalidArgumentError("SLA giao hàng không âm.")
        out["delivery_sla_days"] = n
    if "require_full_compliance" in f:
        out["require_full_compliance"] = (
            1 if f["require_full_compliance"] in (1, True, "1", "true", "True") else 0
        )
    return out


def _terms_values(f: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("contract_no", "bid_decision_no", "tender_type"):
        if k in f:
            out[k] = str(f[k] or "").strip()
    if out.get("tender_type", "") not in ("", "FRAMEWORK", "LUMP_SUM", "EQUIPMENT_PLACEMENT"):
        raise InvalidArgumentError("Loại thầu không hợp lệ.")
    for k in ("start_date", "end_date"):
        if k in f:
            out[k] = parse_date(f[k]) if f[k] else None
    if out.get("start_date") and out.get("end_date") and out["end_date"] < out["start_date"]:
        raise InvalidArgumentError("Ngày kết thúc phải sau ngày bắt đầu.")
    return {**out, **_decimal_terms(f)}


def update_terms(tender: str, fields: dict[str, Any]) -> dict[str, Any]:
    t = _get(tender)
    check(c.MODULE, "write", c.rec_of(t))
    vals = _terms_values(fields)
    t.update(vals)
    t.save(ignore_permissions=True)
    write_audit(c.TENDER, tender, "update_terms", {k: str(v) for k, v in vals.items()})
    return {"name": tender, "updated": sorted(vals)}


def ai_extract(tender: str, text: str) -> dict[str, Any]:
    """AI Đọc PDF Thầu: chỉ ĐỀ XUẤT (không ghi). AI/module tắt -> ERR_AI_UNAVAILABLE, không giả kết quả."""
    t = _get(tender)
    check(c.MODULE, "write", c.rec_of(t))
    if not text.strip():
        raise InvalidArgumentError("Dán nội dung văn bản trích từ PDF thầu.")
    port = tender_ai()
    ok, reason = port.available()
    if not ok:
        raise AiUnavailableError(reason)
    terms = port.extract_contract(text)
    names = c.item_names(str(i.get("item", "")) for i in terms.get("items", []))
    for i in terms.get(
        "items", []
    ):  # đánh dấu mặt hàng khớp danh mục Item để người dùng xem lại trước khi áp dụng
        i["matched"] = i.get("item", "") in names
    return {"simulated": True, "terms": terms}


def apply_terms(tender: str, terms: dict[str, Any]) -> dict[str, Any]:
    """Áp dụng điều khoản người dùng đã xem lại (từ AI hoặc nhập tay): cập nhật header, thêm hàng chưa có vào danh mục."""
    t = _get(tender)
    check(c.MODULE, "write", c.rec_of(t))
    head = {
        k: terms[k]
        for k in (
            "contract_no",
            "bid_decision_no",
            "start_date",
            "end_date",
            "min_shelf_life_months",
            "min_shelf_life_ratio",
            "delivery_sla_days",
        )
        if terms.get(k) not in (None, "")
    }
    vals = _terms_values(head)
    t.update(vals)
    t.save(ignore_permissions=True)
    have = set(frappe.get_all(c.TENDER_ITEM, filters={"tender": tender}, pluck="item"))
    added = 0
    skipped: list[str] = []
    known = set(c.item_names(str(i.get("item", "")) for i in terms.get("items") or []))
    for it in terms.get("items") or []:
        name, q = str(it.get("item", "")).strip(), to_dec(it.get("qty"))
        if not name or q <= 0 or name in have:
            continue
        if name not in known:
            skipped.append(name)
            continue
        frappe.get_doc(
            {
                "doctype": c.TENDER_ITEM,
                "tender": tender,
                "item": name,
                "qty": float(q),
                "unit_price": float(to_dec(it.get("unit_price"))),
                "department": t.department,
                "branch": t.branch,
            }
        ).insert(ignore_permissions=True)
        have.add(name)
        added += 1
    write_audit(c.TENDER, tender, "apply_terms", {"fields": sorted(vals), "items_added": added})
    return {"name": tender, "updated": sorted(vals), "items_added": added, "items_skipped": skipped}


# ------------------------------------------------------------------ hồ sơ pháp lý, giao hàng, công nợ
def add_document(
    tender: str,
    doc_type: str,
    title: str,
    ref_no: str = "",
    issued_on: str = "",
    expires_on: str = "",
    status: str = "PENDING",
) -> dict[str, Any]:
    t = _get(tender)
    check(c.MODULE, "write", c.rec_of(t))
    if doc_type not in DOC_TYPES or status not in DOC_STATUS or not title.strip():
        raise InvalidArgumentError("Cần loại hồ sơ, tên hồ sơ và trạng thái hợp lệ.")
    doc = frappe.get_doc({"doctype": c.TENDER_DOC, "tender": tender, "doc_type": doc_type, "title": title.strip(), "ref_no": ref_no.strip(), "issued_on": parse_date(issued_on) if issued_on else None, "expires_on": parse_date(expires_on) if expires_on else None, "status": status, "department": t.department, "branch": t.branch})  # fmt: skip
    doc.insert(ignore_permissions=True)
    return {"name": doc.name}


def set_document_status(name: str, status: str) -> dict[str, Any]:
    d = frappe.get_doc(c.TENDER_DOC, name)
    t = _get(d.tender)
    check(c.MODULE, "write", c.rec_of(t))
    if status not in DOC_STATUS:
        raise InvalidArgumentError("Trạng thái hồ sơ không hợp lệ.")
    d.db_set("status", status)
    write_audit(c.TENDER_DOC, name, "status", {"status": status})
    return {"name": name, "status": status}


def record_delivery(
    tender: str,
    call_off: str,
    qty: Any,
    amount: Any,
    invoice_no: str = "",
    due_date: str = "",
    delivered_on: str = "",
) -> dict[str, Any]:
    t = _get(tender)
    check(c.MODULE, "write", c.rec_of(t))
    q, a = to_dec(qty), to_dec(amount)
    if q <= 0 or a < 0:
        raise InvalidArgumentError("Số lượng giao phải lớn hơn 0, giá trị không âm.")
    if call_off:
        # Khoá đơn gọi hàng trước khi cộng số đã giao: hai lần giao song song không cùng lọt.
        co = frappe.get_doc(c.CALL_OFF, call_off, for_update=True)
        if co.tender != tender:
            raise InvalidArgumentError("Đơn gọi hàng không thuộc hợp đồng này.")
        delivered = sum(
            (
                to_dec(x.qty)
                for x in frappe.get_all(
                    c.TENDER_DELIVERY, filters={"call_off": call_off}, fields=["qty"]
                )
            ),
            Decimal(0),
        )
        if delivered + q > to_dec(co.qty):
            raise InvalidArgumentError("Tổng số lượng giao vượt số lượng của đơn gọi hàng.")
    doc = frappe.get_doc({"doctype": c.TENDER_DELIVERY, "tender": tender, "call_off": call_off, "delivered_on": parse_date(delivered_on) if delivered_on else c.today(), "qty": float(q), "amount": float(a), "invoice_no": invoice_no.strip(), "due_date": parse_date(due_date) if due_date else None, "paid_amount": 0, "department": t.department, "branch": t.branch})  # fmt: skip
    doc.insert(ignore_permissions=True)
    write_audit(c.TENDER, tender, "delivery", {"name": doc.name, "qty": str(q), "amount": str(a)})
    return {"name": doc.name}


def record_payment(delivery: str, amount: Any) -> dict[str, Any]:
    d = frappe.get_doc(c.TENDER_DELIVERY, delivery, for_update=True)
    t = _get(d.tender)
    check(c.MODULE, "write", c.rec_of(t))
    a = to_dec(amount)
    owed = to_dec(d.amount) - to_dec(d.paid_amount)
    if a <= 0 or a > owed:
        raise InvalidArgumentError("Số tiền thu phải lớn hơn 0 và không vượt công nợ còn lại.")
    paid = (to_dec(d.paid_amount) + a).quantize(Decimal("0.000001"))
    d.db_set("paid_amount", float(paid))
    write_audit(c.TENDER_DELIVERY, delivery, "payment", {"amount": str(a)})
    return {"name": delivery, "outstanding": c.s(owed - a)}
