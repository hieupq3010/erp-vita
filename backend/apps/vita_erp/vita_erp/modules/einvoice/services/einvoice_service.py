# ruff: noqa: E501
"""Dịch vụ HĐĐT (ORM Frappe). Provider chọn theo cấu hình; mặc định DryRun (không gọi mạng thật)."""

from __future__ import annotations

import json
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import NotFoundError
from vita_erp.vita_core.frappe_api import check, get_setting, write_audit

from ..domain import lifecycle as lc
from ..domain import payload as pl
from ..domain.provider import DryRunProvider, EInvoiceProvider, VietinvoiceAdapter

M = "mod_einvoice"
INV = "Vita E-Invoice"
LOG = "Vita E-Invoice Log"
_DRY = DryRunProvider()


def get_provider() -> EInvoiceProvider:
    """`einvoice_provider` = dryrun (mặc định) | vietinvoice. Vietinvoice cần transport thật khi cutover."""
    name = str(get_setting("einvoice_provider") or "dryrun").lower()
    return VietinvoiceAdapter() if name == "vietinvoice" else _DRY


def _load(name: str, *, for_update: bool = False) -> lc.Invoice:
    if not frappe.db.exists(INV, name):
        raise NotFoundError("einvoice")
    d = frappe.get_doc(INV, name, for_update=True) if for_update else frappe.get_doc(INV, name)
    return lc.Invoice(
        d.source_doc, d.status or lc.DRAFT, d.provider_invoice_id or "", d.series or "",
        d.number or "", d.lookup_code or "",
    )  # fmt: skip


def _persist(name: str, before: lc.Invoice, after: lc.Invoice, actor: str) -> None:
    frappe.db.set_value(INV, name, {
        "status": after.status, "provider_invoice_id": after.provider_invoice_id,
        "series": after.series, "number": after.number, "lookup_code": after.lookup_code,
    })  # fmt: skip
    for entry in after.log[len(before.log) :]:
        frappe.get_doc({
            "doctype": LOG, "invoice": name, "action": entry.action, "from_status": entry.from_status,
            "to_status": entry.to_status, "actor": actor,
            "detail_json": json.dumps({"ok": entry.ok, "detail": entry.detail}, ensure_ascii=False),
        }).insert(ignore_permissions=True)  # fmt: skip
    write_audit(INV, name, after.log[-1].action if after.log else "noop", {"status": after.status})


def _payload(doc_payload: str) -> dict[str, str]:
    return {"payload_json": doc_payload}


def simulate_payload(lines: list[dict[str, Any]], grand_total: str) -> dict[str, Any]:
    """Không ghi DB."""
    check(M, "read")
    from decimal import Decimal as D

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


def create_draft(source_doc: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    check(M, "create")
    existing = frappe.db.get_value(INV, {"idempotency_key": idempotency_key}, "name")
    if existing:
        return {"name": existing, "duplicate": True}
    doc = frappe.get_doc({
        "doctype": INV, "source_doc": source_doc, "status": lc.DRAFT,
        "idempotency_key": idempotency_key, "payload_json": payload_json,
    }).insert()  # fmt: skip
    return {"name": doc.name, "duplicate": False}


def _run(name: str, perm: str, fn: Any) -> dict[str, Any]:
    check(M, perm)
    before = _load(name, for_update=True)
    after = fn(before)
    _persist(name, before, after, frappe.session.user)
    return {
        "status": after.status,
        "number": after.number,
        "series": after.series,
        "error": after.error,
    }


def issue(name: str) -> dict[str, Any]:
    payload = _payload(frappe.db.get_value(INV, name, "payload_json") or "{}")
    idem = frappe.db.get_value(INV, name, "idempotency_key") or name
    return _run(
        name, "submit", lambda i: lc.issue(i, get_provider(), payload, frappe.session.user, idem)
    )


def adjust(name: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    return _run(
        name,
        "write",
        lambda i: lc.adjust(
            i, get_provider(), _payload(payload_json), frappe.session.user, idempotency_key
        ),
    )


def replace(name: str, payload_json: str, idempotency_key: str) -> dict[str, Any]:
    return _run(
        name,
        "write",
        lambda i: lc.replace_invoice(
            i, get_provider(), _payload(payload_json), frappe.session.user, idempotency_key
        ),
    )


def cancel(name: str, reason: str, cancel_date: str) -> dict[str, Any]:
    return _run(
        name,
        "cancel",
        lambda i: lc.cancel(i, get_provider(), reason, cancel_date, frappe.session.user),
    )


def lookup(name: str) -> dict[str, Any]:
    check(M, "read")
    inv = _load(name)
    res = get_provider().lookup(inv.provider_invoice_id) if inv.provider_invoice_id else None
    return {
        "status": inv.status,
        "pdf_url": res.pdf_url if res else "",
        "xml_url": res.xml_url if res else "",
    }
