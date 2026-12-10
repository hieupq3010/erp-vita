"""Voucher, thẻ quà tặng, voucher sinh nhật (ORM Frappe; luật ở domain.voucher)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import voucher as vc
from vita_erp.vita_core.errors import InvalidArgumentError, NotFoundError
from vita_erp.vita_core.frappe_api import check, write_audit

from ._base import (
    MODULE,
    dec,
    get_doc,
    need,
    record_of_doc,
    scope_of,
    setting_dec,
    setting_int,
    today,
    token8,
    visible,
)

VOUCHER = "Vita Voucher"
REDEEM = "Vita Voucher Redemption"
BIRTHDAY = "Vita Customer Birthday"
FIELDS = ["name", "code", "kind", "mode", "value", "max_discount", "min_order", "initial_value", "balance", "valid_from", "valid_to", "usage_limit", "used_count", "status", "customer", "gifted_to", "batch_tag", "note", "owner", "department", "branch", "modified"]  # fmt: skip


def _d(v: Any) -> date | None:
    return frappe.utils.getdate(v) if v else None


def to_domain(doc: Any) -> vc.Voucher:
    return vc.Voucher(
        kind=doc.kind, mode=doc.mode or vc.FIXED, value=dec(doc.value), max_discount=dec(doc.max_discount),
        min_order=dec(doc.min_order), balance=dec(doc.balance), valid_from=_d(doc.valid_from), valid_to=_d(doc.valid_to),
        usage_limit=int(doc.usage_limit or 0), used_count=int(doc.used_count or 0), status=doc.status,
        customer=doc.customer or "",
    )  # fmt: skip


def _row(r: Any) -> dict[str, Any]:
    status = r.status
    vt = _d(r.valid_to)
    if status == vc.ACTIVE and vt and today() > vt:
        status = vc.EXPIRED  # hiển thị hết hạn theo ngày; không ghi DB trong lúc đọc
    return {
        **{k: r.get(k) for k in FIELDS},
        "status": status,
        "value": str(dec(r.value)),
        "balance": str(dec(r.balance)),
        "max_discount": str(dec(r.max_discount)),
        "min_order": str(dec(r.min_order)),
        "initial_value": str(dec(r.initial_value)),
    }


def _spec(f: dict[str, Any]) -> vc.Voucher:
    kind = str(f.get("kind") or vc.VOUCHER)
    return vc.Voucher(
        kind=kind, mode=str(f.get("mode") or vc.FIXED), value=dec(f.get("value")), max_discount=dec(f.get("max_discount")),
        min_order=dec(f.get("min_order")), balance=dec(f.get("balance") or f.get("initial_value")) if kind == vc.GIFT_CARD else Decimal(0),
        valid_from=_d(f.get("valid_from")), valid_to=_d(f.get("valid_to")),
        usage_limit=int(f.get("usage_limit", 1)) if kind != vc.GIFT_CARD else 0, customer=str(f.get("customer") or ""),
    )  # fmt: skip


def _insert(spec: vc.Voucher, code: str, f: dict[str, Any]) -> Any:
    return frappe.get_doc({
        "doctype": VOUCHER, "code": code, "kind": spec.kind, "mode": spec.mode, "value": str(spec.value),
        "max_discount": str(spec.max_discount), "min_order": str(spec.min_order), "initial_value": str(spec.balance),
        "balance": str(spec.balance), "valid_from": spec.valid_from, "valid_to": spec.valid_to, "usage_limit": spec.usage_limit,
        "used_count": 0, "status": vc.ACTIVE, "customer": spec.customer, "batch_tag": str(f.get("batch_tag") or "")[:60],
        "note": str(f.get("note") or "")[:300], **scope_of(),
    }).insert(ignore_permissions=True)  # fmt: skip


def _existing_codes() -> set[str]:
    return {r.code for r in frappe.get_all(VOUCHER, fields=["code"], limit_page_length=100000)}


def create_voucher(f: dict[str, Any]) -> dict[str, Any]:
    """Một voucher/thẻ quà tặng đơn lẻ; mã tự sinh nếu bỏ trống."""
    check(MODULE, "create")
    spec = _spec(f)
    vc.validate_definition(spec)
    code = str(f.get("code") or "").strip().upper()
    if code:
        if (
            len(code) < 4
            or len(code) > 40
            or not all(c.isascii() and (c.isalnum() or c == "-") for c in code)
        ):
            raise InvalidArgumentError("code must be 4..40 characters A-Z, 0-9, -")
        if frappe.db.exists(VOUCHER, {"code": code}):
            raise InvalidArgumentError("code already exists")
    else:
        code = vc.generate_codes(
            "GC" if spec.kind == vc.GIFT_CARD else "VC", 1, _existing_codes(), token8
        )[0]
    doc = _insert(spec, code, f)
    write_audit(VOUCHER, doc.name, "create", {"kind": spec.kind})
    return {"name": doc.name, "code": code}


def generate_batch(f: dict[str, Any]) -> dict[str, Any]:
    """Sinh hàng loạt voucher cùng điều kiện (một giao dịch)."""
    check(MODULE, "create")
    spec = _spec({**f, "kind": vc.VOUCHER})
    vc.validate_definition(spec)
    count = int(f.get("count", 0))
    codes = vc.generate_codes(str(f.get("prefix") or "VC"), count, _existing_codes(), token8)
    tag = str(f.get("batch_tag") or f.get("prefix") or "")[:60]
    for c in codes:
        _insert(spec, c, {**f, "batch_tag": tag})
    write_audit(VOUCHER, codes[0], "generate_batch", {"count": count, "tag": tag})
    return {"count": len(codes), "batch_tag": tag, "codes": codes[:50]}


def list_vouchers(
    kind: str = "", status: str = "", search: str = "", tag: str = "", limit: int = 300
) -> list[dict[str, Any]]:
    check(MODULE, "read")
    flt: dict[str, Any] = {}
    for k, v in (("kind", kind), ("batch_tag", tag)):
        if v:
            flt[k] = v
    rows = visible(
        frappe.get_all(
            VOUCHER,
            filters=flt,
            fields=FIELDS,
            order_by="modified desc",
            limit_page_length=min(int(limit), 1000),
        )
    )
    needle = search.strip().lower()[:60]
    out = [
        _row(r)
        for r in rows
        if not needle
        or needle in f"{r.get('code')} {r.get('customer')} {r.get('gifted_to')}".lower()
    ]
    return [r for r in out if not status or r["status"] == status]


def export_vouchers(tag: str = "", status: str = "") -> list[dict[str, Any]]:
    check(MODULE, "export")
    return [
        {
            k: r[k]
            for k in (
                "code",
                "kind",
                "mode",
                "value",
                "balance",
                "min_order",
                "max_discount",
                "valid_from",
                "valid_to",
                "status",
                "customer",
                "batch_tag",
            )
        }
        for r in list_vouchers(tag=tag, status=status, limit=1000)
    ]


def voucher_action(name: str, action: str, customer: str = "") -> dict[str, Any]:
    doc = get_doc(VOUCHER, name, lock=True)
    check(MODULE, "write", record_of_doc(doc))
    if action == "void":
        if doc.status == vc.USED:
            raise InvalidArgumentError("voucher already used")
        doc.status = vc.VOID
    elif action == "gift":
        who = need(customer, "customer")
        if not frappe.db.exists("Customer", who):
            raise NotFoundError(f"Customer {who} not found")
        if doc.status != vc.ACTIVE:
            raise InvalidArgumentError(f"voucher is {doc.status}")
        doc.gifted_to = doc.customer = who
    else:
        raise InvalidArgumentError("unknown action")
    doc.save(ignore_permissions=True)
    write_audit(VOUCHER, name, action, {"customer": customer})
    return {"name": name, "status": doc.status, "customer": doc.customer}


# ---------------------------------------------------------------- dùng cho đơn
def by_code(code: str, *, lock: bool = False) -> Any:
    name = frappe.db.get_value(VOUCHER, {"code": (code or "").strip().upper()}, "name")
    if not name:
        raise vc.VoucherError("voucher not found")
    return get_doc(VOUCHER, name, lock=lock)


def preview(code: str, customer: str, order_total: str) -> dict[str, Any]:
    """Xem phần giảm, không ghi."""
    check(MODULE, "read")
    doc = by_code(code)
    r = vc.evaluate(to_domain(doc), dec(order_total), customer, today())
    return {
        "code": doc.code,
        "kind": doc.kind,
        "discount": str(r.discount),
        "new_balance": str(r.new_balance),
    }


def redeem(code: str, customer: str, order_total: Decimal, order_ref: str) -> Decimal:
    """Dùng voucher cho đơn; idempotent theo (mã, đơn). Khoá hàng voucher (FOR UPDATE)."""
    doc = by_code(code, lock=True)
    live = frappe.db.get_value(
        REDEEM, {"voucher": doc.name, "order_ref": order_ref, "reversed": 0}, "amount"
    )
    if live is not None:
        return dec(live)
    key = f"{doc.code}:{order_ref}:{frappe.db.count(REDEEM, {'voucher': doc.name, 'order_ref': order_ref})}"
    r = vc.evaluate(to_domain(doc), order_total, customer, today())
    doc.balance = str(r.new_balance)
    doc.used_count = int(doc.used_count or 0) + (0 if doc.kind == vc.GIFT_CARD else 1)
    doc.status = r.new_status
    doc.save(ignore_permissions=True)
    frappe.get_doc(
        {
            "doctype": REDEEM,
            "voucher": doc.name,
            "order_ref": order_ref,
            "customer": customer,
            "amount": str(r.discount),
            "redemption_key": key,
        }
    ).insert(ignore_permissions=True)
    return r.discount


def release(order_ref: str) -> int:
    """Hủy/trả đơn: hoàn voucher (thẻ quà tặng cộng lại số dư). Idempotent."""
    n = 0
    for rd in frappe.get_all(
        REDEEM,
        filters={"order_ref": order_ref, "reversed": 0},
        fields=["name", "voucher", "amount"],
    ):
        doc = get_doc(VOUCHER, rd.voucher, lock=True)
        r = vc.restore(to_domain(doc), dec(rd.amount))
        doc.balance = str(r.new_balance)
        if doc.kind != vc.GIFT_CARD:
            doc.used_count = max(int(doc.used_count or 0) - 1, 0)
        doc.status = r.new_status
        doc.save(ignore_permissions=True)
        frappe.db.set_value(REDEEM, rd.name, "reversed", 1)
        n += 1
    return n


# ---------------------------------------------------------------- sinh nhật
def set_birthday(customer: str, birthday: str) -> dict[str, Any]:
    check(MODULE, "write")
    if not frappe.db.exists("Customer", customer):
        raise NotFoundError(f"Customer {customer} not found")
    b = _d(birthday)
    if b is None or b > today():
        raise InvalidArgumentError("birthday must be a past date")
    have = frappe.db.get_value(BIRTHDAY, {"customer": customer}, "name")
    if have:
        frappe.db.set_value(BIRTHDAY, have, "birthday", b)
        return {"name": have, "customer": customer}
    doc = frappe.get_doc(
        {
            "doctype": BIRTHDAY,
            "customer": customer,
            "birthday": b,
            "last_issued_year": 0,
            **scope_of(),
        }
    ).insert(ignore_permissions=True)
    return {"name": doc.name, "customer": customer}


def list_birthdays(limit: int = 200) -> list[dict[str, Any]]:
    check(MODULE, "read")
    rows = visible(
        frappe.get_all(
            BIRTHDAY,
            fields=[
                "name",
                "customer",
                "birthday",
                "last_issued_year",
                "last_voucher",
                "owner",
                "department",
                "branch",
            ],
            order_by="birthday asc",
            limit_page_length=min(int(limit), 500),
        )
    )
    t = today()
    return [
        {
            **r,
            "due": vc.birthday_due(
                _d(r.birthday) or t,
                t,
                int(r.last_issued_year or 0),
                setting_int("vita_retail_birthday_lead_days", 7),
            ),
        }
        for r in rows
    ]


def issue_birthday_vouchers(*, system: bool = False) -> dict[str, Any]:
    """Phát voucher sinh nhật cho khách đến hạn (mỗi khách một voucher mỗi năm; idempotent theo năm)."""
    if not system:
        check(MODULE, "create")
    t = today()
    lead = setting_int("vita_retail_birthday_lead_days", 7)
    pct = setting_dec("vita_retail_birthday_percent", "10")
    cap = setting_dec("vita_retail_birthday_max_discount", "200000")
    issued: list[str] = []
    for b in frappe.get_all(
        BIRTHDAY,
        fields=["name", "customer", "birthday", "last_issued_year"],
        limit_page_length=100000,
    ):
        bd = _d(b.birthday)
        if bd is None or not vc.birthday_due(bd, t, int(b.last_issued_year or 0), lead):
            continue
        spec = vc.Voucher(
            vc.BIRTHDAY,
            vc.PERCENT,
            pct,
            max_discount=cap,
            valid_from=t,
            valid_to=t + timedelta(days=30),
            usage_limit=1,
            customer=b.customer,
        )
        code = vc.generate_codes("BD", 1, _existing_codes(), token8)[0]
        v = _insert(
            spec, code, {"batch_tag": f"BIRTHDAY-{t.year}", "note": "Voucher sinh nhật tự động"}
        )
        frappe.db.set_value(BIRTHDAY, b.name, {"last_issued_year": t.year, "last_voucher": code})
        issued.append(v.code)
    return {"issued": len(issued), "codes": issued}
