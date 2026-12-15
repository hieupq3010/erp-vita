"""Dịch vụ HĐĐT (ORM Frappe). Provider chọn theo cấu hình; mặc định DryRun (không gọi mạng thật).

Vòng đời: phát hành -> điều chỉnh (tăng/giảm/thông tin, nhiều lần) -> thay thế (đúng 1 lần, hóa đơn mới
liên kết `original_invoice_id`) hoặc hủy (lý do + số biên bản thỏa thuận). Mỗi thao tác ghi log nhà
cung cấp và chuỗi truyền nhận CQT (dry-run chấp nhận/từ chối theo MST người mua)."""

from __future__ import annotations

import base64
import json
from datetime import date, datetime
from decimal import Decimal as D
from types import SimpleNamespace
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import (
    apply_data_scope,
    can,
    check,
    get_setting,
    record_of,
    write_audit,
)
from vita_erp.vita_core.integration_runtime import load_config

from ..domain import adjustment as adj
from ..domain import document as dc
from ..domain import lifecycle as lc
from ..domain import payload as pl
from ..domain import tax_transmission as tx
from ..domain.provider import DryRunProvider, EInvoiceProvider, ProviderError
from ..domain.render import PDF_MIME, XML_MIME, RenderContext
from ..integrations.vietinvoice_http import VietinvoiceHttpProvider

M = "mod_einvoice"
INV = "Vita E-Invoice"
LOG = "Vita E-Invoice Log"
_DRY = DryRunProvider()


def _highest_number() -> int:
    best = 0
    for n in frappe.get_all(INV, pluck="number"):
        text = str(n or "")
        if text.isdigit():
            best = max(best, int(text))
    return best


def get_provider() -> EInvoiceProvider:
    """`einvoice_provider` = dryrun (mặc định) | vietinvoice (HTTP thật; thiếu cấu hình -> ProviderError
    rõ khoá còn thiếu, không đổi trạng thái hóa đơn nào). Chế độ SANDBOX/PRODUCTION chọn bộ khoá."""
    name = str(get_setting("einvoice_provider") or "dryrun").lower()
    if name == "vietinvoice":
        return VietinvoiceHttpProvider(load_config("vietinvoice"))
    _DRY.sync_sequence(
        _highest_number()
    )  # số hóa đơn dry-run nối tiếp số đã cấp, không trùng sau khi khởi động lại
    return _DRY


def _is_dry(provider: EInvoiceProvider) -> bool:
    return isinstance(provider, DryRunProvider)


def _rec(name: str) -> Any:
    """Record phạm vi (chủ/phòng ban/chi nhánh) của hoá đơn đọc từ DB; không có -> 404."""
    return record_of(INV, name)


def _load(name: str, *, for_update: bool = False) -> lc.Invoice:
    if not frappe.db.exists(INV, name):
        raise NotFoundError("einvoice")
    d = frappe.get_doc(INV, name, for_update=True) if for_update else frappe.get_doc(INV, name)
    return lc.Invoice(
        d.source_doc, d.status or lc.DRAFT, d.provider_invoice_id or "", d.series or "",
        d.number or "", d.lookup_code or "", d.last_error or "", int(d.adjustments or 0),
        d.replaced_by or "", (), d.invoice_kind or "ORIGINAL", d.original_invoice_id or "",
    )  # fmt: skip


def _persist(name: str, before: lc.Invoice, after: lc.Invoice, actor: str) -> None:
    values: dict[str, Any] = {
        "status": after.status, "provider_invoice_id": after.provider_invoice_id,
        "series": after.series, "number": after.number, "lookup_code": after.lookup_code,
        "adjustments": after.adjustments, "last_error": after.error,
    }  # fmt: skip
    if before.status == lc.DRAFT and after.status == lc.ISSUED:
        values["issued_at"] = datetime.now()
    frappe.db.set_value(INV, name, values)
    for entry in after.log[len(before.log) :]:
        frappe.get_doc({
            "doctype": LOG, "invoice": name, "action": entry.action, "from_status": entry.from_status,
            "to_status": entry.to_status, "actor": actor, "channel": "PROVIDER",
            "message": entry.detail[:300],
            "detail_json": json.dumps({"ok": entry.ok, "detail": entry.detail}, ensure_ascii=False),
        }).insert(ignore_permissions=True)  # fmt: skip
    write_audit(INV, name, after.log[-1].action if after.log else "noop", {"status": after.status})


def _doc_of(name: str) -> dc.Document:
    raw = frappe.db.get_value(INV, name, "payload_json") or "{}"
    return dc.from_json(str(raw))


def _denormalize(name: str, doc: dc.Document) -> None:
    frappe.db.set_value(INV, name, {
        "customer_name": doc.customer.name, "customer_tax_code": doc.customer.tax_code,
        "customer_address": doc.customer.address, "customer_email": doc.customer.email,
        "net_total": str(doc.payload.net_total), "tax_total": str(doc.payload.tax_total),
        "grand_total": str(doc.payload.grand_total), "payload_json": dc.to_json(doc),
    })  # fmt: skip


def _transmit(name: str, action: str, doc: dc.Document, provider: EInvoiceProvider) -> None:
    """Ghi chuỗi truyền nhận CQT của một thao tác. Dry-run mô phỏng; provider thật: chờ đồng bộ."""
    if _is_dry(provider):
        events = tx.dry_run_events(action, name, doc.customer.tax_code)
    else:
        events = (tx.TaxEvent(action, tx.PENDING, "", "Chờ nhà cung cấp truyền cho CQT"),)
    for e in events:
        frappe.get_doc({
            "doctype": LOG, "invoice": name, "action": f"tax_{action}", "from_status": "",
            "to_status": "", "actor": frappe.session.user, "channel": "TAX_AUTHORITY",
            "tax_status": e.status, "tax_ref": e.ref, "message": e.message,
            "detail_json": json.dumps({"action": action, "status": e.status}, ensure_ascii=False),
        }).insert(ignore_permissions=True)  # fmt: skip
    last = events[-1]
    frappe.db.set_value(INV, name, {"tax_status": last.status, "tax_ref": last.ref})


def _result(name: str, after: lc.Invoice) -> dict[str, Any]:
    return {
        "name": name,
        "status": after.status,
        "number": after.number,
        "series": after.series,
        "error": after.error,
    }


def simulate_payload(lines: list[dict[str, Any]], grand_total: str) -> dict[str, Any]:
    """Không ghi DB."""
    check(M, "read")
    src = [
        pl.SourceLine(
            x["name"],
            D(str(x["qty"])),
            D(str(x["net_rate"])),
            D(str(x.get("vat_rate", 0))),
            bool(x.get("is_shipping")),
        )
        for x in lines
    ]
    p = pl.build_payload(src, D(grand_total))
    return {
        "net_total": str(p.net_total), "tax_total": str(p.tax_total), "grand_total": str(p.grand_total),
        "amount_in_words": p.amount_in_words,
        "lines": [{"name": x.name, "net_amount": str(x.net_amount), "tax_amount": str(x.tax_amount), "vat_rate": str(x.vat_rate)} for x in p.lines],
    }  # fmt: skip


def preview_document(customer: Any, lines: Any) -> dict[str, Any]:
    """Xem trước hóa đơn từ dòng hàng: thuế dòng, tổng, tiền bằng chữ. Không ghi DB."""
    check(M, "read")
    doc = dc.build_document(dc.parse_customer(customer), dc.parse_lines(lines))
    return _doc_payload(doc)


def _doc_payload(doc: dc.Document) -> dict[str, Any]:
    p = doc.payload
    return {
        "customer": {"name": doc.customer.name, "tax_code": doc.customer.tax_code, "address": doc.customer.address, "email": doc.customer.email},
        "lines": dc.line_rows(doc), "net_total": str(p.net_total), "tax_total": str(p.tax_total),
        "grand_total": str(p.grand_total), "amount_in_words": p.amount_in_words,
        "tax_code_valid": dc.is_valid_tax_code(doc.customer.tax_code),
    }  # fmt: skip


def create_draft(source_doc: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    check(M, "create")
    existing = frappe.db.get_value(INV, {"idempotency_key": idempotency_key}, "name")
    if existing:
        return {"name": existing, "duplicate": True}
    doc = dc.from_json(payload_json)  # kiểm hợp lệ và chuẩn hóa trước khi lưu
    row = frappe.get_doc({
        "doctype": INV, "source_doc": source_doc, "status": lc.DRAFT, "invoice_kind": "ORIGINAL",
        "idempotency_key": idempotency_key, "payload_json": dc.to_json(doc),
    }).insert()  # fmt: skip
    _denormalize(str(row.name), doc)
    return {"name": row.name, "duplicate": False}


def create_invoice(
    source_doc: str, customer: Any, lines: Any, idempotency_key: str, issue_now: bool = False
) -> dict[str, Any]:
    """Phát hành mới: lập hóa đơn từ người mua + dòng hàng, tùy chọn phát hành ngay (cần `submit`)."""
    check(M, "create")
    doc = dc.build_document(dc.parse_customer(customer), dc.parse_lines(lines))
    made = create_draft(source_doc.strip() or "MANUAL", dc.to_json(doc), idempotency_key)
    out: dict[str, Any] = {**made, "status": lc.DRAFT}
    if issue_now and not made["duplicate"]:
        out.update(issue(str(made["name"])))
    return out


def _run(name: str, perm: str, fn: Any) -> lc.Invoice:
    check(M, perm)
    check(M, perm, _rec(name))
    before = _load(name, for_update=True)
    after = fn(before)
    _persist(name, before, after, frappe.session.user)
    return after


def issue(name: str) -> dict[str, Any]:
    check(M, "submit")
    check(M, "submit", _rec(name))
    payload = {"payload_json": str(frappe.db.get_value(INV, name, "payload_json") or "{}")}
    idem = frappe.db.get_value(INV, name, "idempotency_key") or name
    provider = get_provider()
    was = _load(name).status
    after = _run(
        name, "submit", lambda i: lc.issue(i, provider, payload, frappe.session.user, idem)
    )
    if (
        after.status == lc.ISSUED and was != lc.ISSUED
    ):  # gọi lại khi đã phát hành chỉ làm mới, không truyền CQT lần nữa
        _transmit(name, "issue", _doc_of(name), provider)
    return _result(name, after)


def adjust(
    name: str, kind: str, reason: str, customer: Any, lines: Any, idempotency_key: str
) -> dict[str, Any]:
    """Điều chỉnh tăng/giảm/thông tin so với nội dung hiện hành; nội dung hiện hành đổi sang bản mới."""
    check(M, "write")
    check(M, "write", _rec(name))
    old = _doc_of(name)
    new = dc.build_document(dc.parse_customer(customer), dc.parse_lines(lines))
    record = adj.validate(kind, old, new, reason)  # sai loại/lý do -> 400 trước khi gọi provider
    provider = get_provider()
    payload = {"payload_json": dc.to_json(new), "kind": kind}
    count = _load(name).adjustments
    after = _run(
        name,
        "write",
        lambda i: lc.adjust(i, provider, payload, frappe.session.user, idempotency_key),
    )
    if after.adjustments == count + 1:  # provider nhận: nội dung hiện hành đổi sang bản mới
        _denormalize(name, new)
        history = json.loads(str(frappe.db.get_value(INV, name, "adjust_history") or "[]"))
        history.append(
            {
                **record.__dict__,
                "at": datetime.now().isoformat(timespec="seconds"),
                "by": frappe.session.user,
            }
        )
        frappe.db.set_value(INV, name, "adjust_history", json.dumps(history, ensure_ascii=False))
        _transmit(name, "adjust", new, provider)
    return {**_result(name, after), "adjustment": record.__dict__}


def replace(
    name: str, reason: str, customer: Any, lines: Any, idempotency_key: str
) -> dict[str, Any]:
    """Thay thế: tạo hóa đơn MỚI (liên kết `original_invoice_id`), hóa đơn cũ chuyển REPLACED (đúng 1 lần)."""
    check(M, "write")
    check(M, "write", _rec(name))
    if not reason.strip():
        raise InvalidArgumentError("replacement reason required")
    new = dc.build_document(dc.parse_customer(customer), dc.parse_lines(lines))
    provider = get_provider()
    payload = {"payload_json": dc.to_json(new)}
    source = str(frappe.db.get_value(INV, name, "source_doc") or name)
    after = _run(
        name,
        "write",
        lambda i: lc.replace_invoice(i, provider, payload, frappe.session.user, idempotency_key),
    )
    out = _result(name, after)
    if after.status != lc.REPLACED:
        return out
    successor = frappe.get_doc({
        "doctype": INV, "source_doc": source, "status": lc.ISSUED, "invoice_kind": "REPLACEMENT",
        "original_invoice_id": name, "provider_invoice_id": after.replaced_by, "series": after.successor_series or after.series,
        "number": after.successor_number, "lookup_code": after.successor_lookup_code,
        "idempotency_key": f"{idempotency_key}:replacement", "payload_json": dc.to_json(new), "issued_at": datetime.now(),
    }).insert()  # fmt: skip
    _denormalize(str(successor.name), new)
    note = f"Phát hành thay thế hóa đơn {after.series}-{after.number}: {reason.strip()}"[:300]
    frappe.get_doc({
        "doctype": LOG, "invoice": successor.name, "action": "issue", "from_status": lc.DRAFT,
        "to_status": lc.ISSUED, "actor": frappe.session.user, "channel": "PROVIDER", "message": note,
        "detail_json": json.dumps({"ok": True, "detail": note}, ensure_ascii=False),
    }).insert(ignore_permissions=True)  # fmt: skip
    frappe.db.set_value(
        INV, name, {"replaced_by": successor.name, "cancel_reason": reason.strip()[:500]}
    )
    _transmit(name, "replace", new, provider)
    _transmit(str(successor.name), "issue", new, provider)
    write_audit(
        INV,
        str(successor.name),
        "replacement_created",
        {"original": name, "reason": reason.strip()},
    )
    return {**out, "replacement": successor.name}


def cancel(name: str, reason: str, cancel_date: str, agreement_no: str) -> dict[str, Any]:
    """Hủy: bắt buộc lý do + số biên bản thỏa thuận + ngày hủy."""
    check(M, "cancel")
    check(M, "cancel", _rec(name))
    try:
        when = date.fromisoformat(cancel_date)
    except ValueError as e:
        raise InvalidArgumentError("cancel_date must be YYYY-MM-DD") from e
    provider = get_provider()
    after = _run(
        name, "cancel",
        lambda i: lc.cancel_with_minutes(i, provider, reason, when.isoformat(), agreement_no, frappe.session.user),
    )  # fmt: skip
    if after.status == lc.CANCELLED:
        frappe.db.set_value(INV, name, {
            "cancel_reason": reason.strip()[:500], "cancel_minutes_no": agreement_no.strip()[:140],
            "cancel_date": when,
        })  # fmt: skip
        _transmit(name, "cancel", _doc_of(name), provider)
    return _result(name, after)


def resend_tax(name: str) -> dict[str, Any]:
    """Gửi lại CQT khi lần trước bị từ chối (REJECTED -> PENDING -> SENT -> ...)."""
    check(M, "submit")
    check(M, "submit", _rec(name))
    status = str(frappe.db.get_value(INV, name, "tax_status") or "")
    if status != tx.REJECTED:
        raise tx.TaxTransitionError("only a rejected transmission can be re-sent")
    action = next(
        (str(r.action).removeprefix("tax_") for r in frappe.get_all(LOG, filters={"invoice": name, "channel": "TAX_AUTHORITY", "tax_status": tx.REJECTED}, fields=["action"], order_by="creation desc", limit=1)),
        "issue",
    )  # fmt: skip
    provider = get_provider()
    _transmit(name, action, _doc_of(name), provider)
    write_audit(INV, name, "tax_resend", {"action": action})
    return {"name": name, "tax_status": str(frappe.db.get_value(INV, name, "tax_status") or "")}


def lookup(name: str) -> dict[str, Any]:
    check(M, "read")
    check(M, "read", _rec(name))
    inv = _load(name)
    res = get_provider().lookup(inv.provider_invoice_id) if inv.provider_invoice_id else None
    return {
        "status": inv.status,
        "pdf_url": res.pdf_url if res else "",
        "xml_url": res.xml_url if res else "",
    }


# ---- Đọc: danh sách, chi tiết, bản thể hiện ----


def _row(r: Any) -> dict[str, Any]:
    return {
        "name": r.name, "source_doc": r.source_doc or "", "customer_name": r.customer_name or "",
        "status": r.status or lc.DRAFT, "series": r.series or "", "number": r.number or "",
        "grand_total": str(r.grand_total or 0), "issued_at": str(r.issued_at or "")[:19],
        "invoice_kind": r.invoice_kind or "ORIGINAL", "original_invoice_id": r.original_invoice_id or "",
        "replaced_by": r.replaced_by or "", "tax_status": r.tax_status or "", "adjustments": int(r.adjustments or 0),
    }  # fmt: skip


_LIST_FIELDS = [
    "name", "source_doc", "customer_name", "status", "series", "number", "grand_total", "issued_at",
    "invoice_kind", "original_invoice_id", "replaced_by", "tax_status", "adjustments",
]  # fmt: skip


def list_invoices(status: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    check(M, "read")
    filters = {"status": status} if status else {}
    fetched = frappe.get_all(
        INV,
        filters=filters,
        fields=[*_LIST_FIELDS, "owner", "department", "branch"],
        order_by="creation desc",
        limit=1000,
    )
    scoped = apply_data_scope(M, "read", [dict(r) for r in fetched])[:300]
    rows = [_row(SimpleNamespace(**r)) for r in scoped]
    needle = (q or "").strip().lower()
    if needle:
        rows = [
            r
            for r in rows
            if needle in f"{r['name']} {r['source_doc']} {r['customer_name']} {r['number']}".lower()
        ]
    return rows


def _logs(name: str) -> list[dict[str, Any]]:
    rows = frappe.get_all(
        LOG, filters={"invoice": name},
        fields=["channel", "action", "from_status", "to_status", "actor", "tax_status", "tax_ref", "message", "creation"],
        order_by="creation asc",
    )  # fmt: skip
    return [
        {"channel": r.channel or "PROVIDER", "action": r.action, "from_status": r.from_status or "",
         "to_status": r.to_status or "", "actor": r.actor or "", "tax_status": r.tax_status or "",
         "tax_ref": r.tax_ref or "", "message": r.message or "", "at": str(r.creation)[:19]}
        for r in rows
    ]  # fmt: skip


def get_invoice(name: str) -> dict[str, Any]:
    """Chi tiết: nội dung hiện hành, lịch sử điều chỉnh, nhật ký nhà cung cấp và truyền nhận CQT, thao tác hợp lệ."""
    rec = _rec(name)
    check(M, "read", rec)
    inv = _load(name)
    d = frappe.get_doc(INV, name)
    doc = _doc_of(name)
    perms = {"issue": "submit", "adjust": "write", "replace": "write", "cancel": "cancel"}
    allowed = [a for a in lc.allowed_actions(inv) if can(M, perms[a], rec)]
    original = d.original_invoice_id or ""
    return {
        **_row(d), "document": _doc_payload(doc), "allowed_actions": allowed,
        "adjust_history": json.loads(str(d.adjust_history or "[]")),
        "cancel": {"reason": d.cancel_reason or "", "minutes_no": d.cancel_minutes_no or "", "date": str(d.cancel_date or "")[:10]},
        "last_error": d.last_error or "", "tax_ref": d.tax_ref or "", "logs": _logs(name),
        "original": _brief(original) if original else None,
        "replacement": _brief(str(d.replaced_by)) if d.replaced_by else None,
        "provider": str(get_setting("einvoice_provider") or "dryrun").lower(),
    }  # fmt: skip


def _brief(name: str) -> dict[str, Any] | None:
    if not frappe.db.exists(INV, name):
        return None
    r = frappe.db.get_value(INV, name, ["name", "series", "number", "status"], as_dict=True)
    return {"name": r.name, "series": r.series or "", "number": r.number or "", "status": r.status}


def render(name: str, fmt: str) -> dict[str, Any]:
    """Bản thể hiện PDF/XML (base64) sinh offline qua provider dry-run; provider thật chỉ trả liên kết (lookup)."""
    check(M, "read")
    check(M, "read", _rec(name))
    if fmt not in ("pdf", "xml"):
        raise InvalidArgumentError("format must be pdf or xml")
    provider = get_provider()
    d = frappe.get_doc(INV, name)
    if isinstance(provider, VietinvoiceHttpProvider):  # bản chính thức do nhà cung cấp phát hành
        if not d.provider_invoice_id:
            raise InvalidArgumentError("invoice not issued yet")
        content = provider.download(str(d.provider_invoice_id), fmt)
        return {
            "filename": f"hoa-don-{(d.series or 'NA')}-{(d.number or name)}.{fmt}",
            "mime": PDF_MIME if fmt == "pdf" else XML_MIME,
            "content_base64": base64.b64encode(content).decode("ascii"),
            "size": len(content),
        }
    if not isinstance(provider, DryRunProvider):
        raise ProviderError("provider does not support rendering")
    original = _brief(str(d.original_invoice_id)) if d.original_invoice_id else None
    ctx = RenderContext(
        seller_name=str(get_setting("einvoice_seller_name") or "Công ty (chưa cấu hình người bán)"),
        seller_tax_code=str(get_setting("einvoice_seller_tax_code") or "0000000000"),
        series=d.series or "", number=d.number or "", lookup_code=d.lookup_code or "",
        status=d.status or lc.DRAFT, issue_date=str(d.issued_at or date.today())[:10],
        kind=d.invoice_kind or "ORIGINAL",
        original_ref=f"{original['series']}-{original['number']}" if original else "",
    )  # fmt: skip
    content = provider.represent(_doc_of(name), ctx, fmt)
    ext = "pdf" if fmt == "pdf" else "xml"
    return {
        "filename": f"hoa-don-{(d.series or 'NA')}-{(d.number or name)}.{ext}",
        "mime": PDF_MIME if fmt == "pdf" else XML_MIME,
        "content_base64": base64.b64encode(content).decode("ascii"),
        "size": len(content),
    }
