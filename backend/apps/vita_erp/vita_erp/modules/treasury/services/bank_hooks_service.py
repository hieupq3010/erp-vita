# ruff: noqa: E501
"""Webhook ngân hàng SePay / Casso: xác thực -> chuẩn hóa -> ghi sổ idempotent (ORM Frappe).

Công khai (khách ngoài gọi) nên: thiếu/sai khóa = 400 và KHÔNG ghi gì; mỗi giao dịch có sự kiện
`Vita Bank Webhook Event` đặt tên theo mã giao dịch, gọi lại cùng mã không ghi sổ lần hai.
Khóa chỉ đọc từ ENV/frappe.conf: VITA_SEPAY_API_KEY, VITA_CASSO_SECRET.
"""

from __future__ import annotations

import time
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import write_audit

from ..domain import bank
from ..domain import bank_providers as bp
from ..domain import cashbook as cb
from . import treasury_service as ts

EVENT = "Vita Bank Webhook Event"


def _book_for(account_no: str) -> str:
    """Sổ có `receiving_account` trùng số tài khoản nhận; không có thì sổ ngân hàng mặc định."""
    if account_no:
        found = frappe.get_all(
            ts.BOOK, filters={"receiving_account": account_no}, pluck="name", limit_page_length=1
        )
        if found:
            return str(found[0])
    return ts._default_book()


def _ingest(provider: str, txns: tuple[bank.BankTxn, ...]) -> dict[str, int]:
    recorded = duplicate = 0
    for t in txns:
        if frappe.db.exists(EVENT, t.txn_id):
            duplicate += 1
            continue
        book = _book_for(t.account_no)
        res = ts._post_entry(book, "IN", str(t.amount), cb.BANK_CREDIT, t.content[:140], t.txn_id)
        if res["duplicate"]:
            duplicate += 1
        else:
            recorded += 1
        if not frappe.db.exists(EVENT, t.txn_id):
            frappe.get_doc(
                {
                    "doctype": EVENT, "txn_id": t.txn_id, "provider": provider, "account_no": t.account_no,
                    "amount": str(t.amount), "content": t.content, "pay_code": bank.extract_pay_code(t.content) or "",
                    "so_name": bank.extract_so_name(t.content) or "", "book": book, "entry": t.txn_id,
                    "status": "RECORDED", "txn_time": t.time,
                }
            ).insert(ignore_permissions=True)  # fmt: skip
            write_audit(EVENT, t.txn_id, "webhook", {"provider": provider, "amount": str(t.amount)})
    return {"recorded": recorded, "duplicate": duplicate, "received": len(txns)}


def sepay_webhook(raw_body: bytes, authorization: str | None) -> dict[str, Any]:
    bp.verify_sepay(authorization, ts._secret("VITA_SEPAY_API_KEY"))
    stats = _ingest(bp.SEPAY, bp.parse_sepay(raw_body))
    return {"success": True, **stats}


def casso_webhook(
    raw_body: bytes, signature: str | None, secure_token: str | None
) -> dict[str, Any]:
    bp.verify_casso(
        raw_body, signature, secure_token, ts._secret("VITA_CASSO_SECRET"), int(time.time())
    )
    stats = _ingest(bp.CASSO, bp.parse_casso(raw_body))
    return {"error": 0, **stats}
