"""Sổ hoa hồng CTV và lô chi tuần/tháng (ORM Frappe; tính toán ở domain.partner + domain.commission)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.modules.retail.domain import commission as cm
from vita_erp.modules.retail.domain import partner as pt
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError, VitaError
from vita_erp.vita_core.frappe_api import check, write_audit
from vita_erp.vita_core.invariants import assert_invariant

from . import commission_service
from ._base import MODULE, dec, get_doc, j, now, record_of_doc, setting_dec, setting_int, today

ENTRY = "Vita Commission Entry"
BATCH = "Vita Payout Batch"
PARTNER = "Vita Partner"
ORDER = "Vita Retail Order"
WEEKLY, MONTHLY = "WEEKLY", "MONTHLY"


class PayoutStateError(VitaError):
    code = "ERR_PAYOUT_STATE"
    http_status = 409


def _vnd(v: Decimal) -> Decimal:
    return v.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _post(
    partner: str,
    role: str,
    amount: Decimal,
    payout_type: str,
    status: str,
    key: str,
    ref: str,
    remarks: str = "",
) -> bool:
    """Ghi một dòng sổ, idempotent theo `key`. Trả True nếu tạo mới."""
    if amount == 0 or frappe.db.exists(ENTRY, {"source_key": key}):
        return False
    frappe.get_doc({
        "doctype": ENTRY, "partner": partner, "posting_date": today(), "role": role, "amount": str(amount),
        "status": status, "payout_type": payout_type, "ref_doctype": ORDER, "ref_name": ref, "source_key": key,
        "remarks": remarks[:300],
    }).insert(ignore_permissions=True)  # fmt: skip
    return True


# ---------------------------------------------------------------- tích luỹ hoa hồng theo đơn
def accrue_for_order(order: Any) -> dict[str, Any]:
    """Đơn đã giao: ghi hoa hồng cho người bán (tuần + phần giữ lại tháng) và người giới thiệu. Idempotent."""
    if not order.partner:
        return {"accrued": 0}
    p = frappe.db.get_value(
        PARTNER, order.partner, ["status", "referred_by", "partner_type"], as_dict=True
    )
    if not p or p.status != pt.ACTIVE:
        return {"accrued": 0, "reason": "partner_not_active"}
    base = cm.commission_base(
        dec(order.total), dec(order.shipping_fee), dec(order.voucher_amount), Decimal(0)
    )
    res = cm.compute(base, commission_service._rates())
    seller = _vnd(res.seller)
    weekly = min(_vnd(res.seller_weekly), seller)
    held = seller - weekly
    n = 0
    n += _post(
        order.partner,
        "SELLER",
        weekly,
        WEEKLY,
        "PENDING_PAYOUT",
        f"order:{order.name}:seller:w",
        order.name,
    )
    n += _post(
        order.partner,
        "SELLER",
        held,
        MONTHLY,
        "HELD",
        f"order:{order.name}:seller:h",
        order.name,
        "Giữ lại đến đánh giá cuối tháng",
    )
    ref_amt = _vnd(res.referrer)
    if p.referred_by and ref_amt > 0:
        ref = frappe.db.get_value(
            PARTNER, {"referral_code": p.referred_by, "status": pt.ACTIVE}, "name"
        )
        if ref and ref != order.partner:
            n += _post(
                ref,
                "REFERRER",
                ref_amt,
                MONTHLY,
                "PENDING_PAYOUT",
                f"order:{order.name}:ref",
                order.name,
            )
    assert_invariant(weekly + held == seller, "commission.seller_split_conserved")
    return {"accrued": int(n)}


def reverse_for_order(order_name: str) -> int:
    """Đơn trả/hủy sau giao: dòng chưa gom lô -> REVERSED; đã gom/chi -> dòng âm bù trừ. Idempotent."""
    n = 0
    for e in frappe.get_all(
        ENTRY,
        filters={"ref_name": order_name, "role": ["in", ["SELLER", "REFERRER"]]},
        fields=["name", "partner", "amount", "status", "role", "payout_type"],
    ):
        if e.status in ("HELD", "PENDING_PAYOUT"):
            frappe.db.set_value(ENTRY, e.name, "status", "REVERSED")
            n += 1
        elif e.status in ("BATCHED", "PAID"):
            n += _post(
                e.partner,
                "ADJUSTMENT",
                -dec(e.amount),
                e.payout_type or MONTHLY,
                "PENDING_PAYOUT",
                f"rev:{e.name}",
                order_name,
                "Bù trừ đơn trả hàng",
            )
    return n


# ---------------------------------------------------------------- lô chi
def _pit_params() -> pt.PitParams:
    return pt.PitParams(
        setting_dec("vita_retail_pit_threshold", "5000000"),
        setting_dec("vita_retail_pit_rate", "10"),
    )


def _ytd(partner: str, year: int) -> Decimal:
    tot = Decimal(0)
    for b in frappe.get_all(
        BATCH,
        filters={
            "status": ["in", ["APPROVED", "PAID"]],
            "period_to": ["between", [date(year, 1, 1), date(year, 12, 31)]],
        },
        fields=["lines_json"],
        limit_page_length=1000,
    ):
        for ln in j(b.lines_json, []):
            if ln.get("partner") == partner:
                tot += dec(ln.get("gross"))
    return tot


def create_batch(
    batch_type: str, period_to: date | str | None = None, *, system: bool = False
) -> dict[str, Any]:
    if not system:
        check(MODULE, "approve")
    if batch_type not in (WEEKLY, MONTHLY):
        raise InvalidArgumentError("batch_type must be WEEKLY or MONTHLY")
    end = frappe.utils.getdate(period_to) if period_to else today() - timedelta(days=1)
    rows = frappe.get_all(
        ENTRY, filters={"status": "PENDING_PAYOUT", "payout_type": batch_type, "posting_date": ["<=", end]},
        fields=["name", "partner", "amount", "posting_date"], limit_page_length=20000,
    )  # fmt: skip
    by: dict[str, list[Any]] = {}
    for r in rows:
        by.setdefault(r.partner, []).append(r)
    cands = []
    for pname, items in by.items():
        p = frappe.db.get_value(
            PARTNER,
            pname,
            [
                "partner_type",
                "status",
                "payout_frequency",
                "payout_min_custom",
                "bank_account_no",
                "tax_commit_year",
                "tax_commit_limit",
                "pit_request",
            ],
            as_dict=True,
        )
        if not p:
            continue
        cands.append(pt.PayoutCandidate(
            partner=pname, partner_type=p.partner_type or pt.CTV, status=p.status, frequency=p.payout_frequency or pt.FREQ_WEEKLY,
            min_custom=dec(p.payout_min_custom), has_bank=bool(p.bank_account_no), commit_year=int(p.tax_commit_year or 0),
            commit_limit=dec(p.tax_commit_limit), pit_request=bool(p.pit_request), ytd_gross=_ytd(pname, end.year),
            entries=tuple((i.name, dec(i.amount)) for i in items),
        ))  # fmt: skip
    plan = pt.plan_payout(
        cands,
        year=end.year,
        min_payout=setting_dec("vita_retail_min_payout", "200000"),
        pit=_pit_params(),
    )
    if not plan.lines:
        return {"name": None, "skipped": plan.skipped, "lines": 0}
    lines = [
        {
            "partner": x.partner,
            "gross": str(x.gross),
            "pit": str(x.pit),
            "net": str(x.net),
            "pay_via": x.pay_via,
            "note": x.note,
            "entries": len(x.entry_names),
        }
        for x in plan.lines
    ]
    doc = frappe.get_doc({
        "doctype": BATCH, "batch_type": batch_type, "period_to": end, "status": "DRAFT", "total_gross": str(plan.total_gross),
        "total_pit": str(plan.total_pit), "total_net": str(plan.total_net), "lines_json": json.dumps(lines, ensure_ascii=False),
        "notes": "\n".join(plan.skipped)[:2000],
    }).insert(ignore_permissions=True)  # fmt: skip
    for x in plan.lines:
        for en in x.entry_names:
            frappe.db.set_value(ENTRY, en, {"status": "BATCHED", "batch": doc.name})
    write_audit(BATCH, doc.name, "create", {"lines": len(lines), "net": str(plan.total_net)})
    return {
        "name": doc.name,
        "skipped": plan.skipped,
        "lines": len(lines),
        "total_net": str(plan.total_net),
    }


def batch_action(name: str, action: str) -> dict[str, Any]:
    doc = get_doc(BATCH, name, lock=True)
    # duyệt: kiểm cả bản ghi (SELF_APPROVAL chặn người tạo lô); chi/hủy chỉ cần quyền duyệt
    check(MODULE, "approve", record_of_doc(doc) if action == "approve" else None)
    st = doc.status
    if action == "approve":
        if st != "DRAFT":
            raise PayoutStateError(f"cannot approve batch in {st}")
        if doc.owner == frappe.session.user and frappe.session.user != "Administrator":
            raise PermissionDeniedError("creator cannot approve own payout batch")
        doc.status, doc.approved_by = "APPROVED", frappe.session.user
    elif action == "pay":
        if st != "APPROVED":
            raise PayoutStateError(f"cannot pay batch in {st}")
        doc.status, doc.paid_on = "PAID", now()
        for e in frappe.get_all(
            ENTRY, filters={"batch": name}, fields=["name"], limit_page_length=20000
        ):
            frappe.db.set_value(ENTRY, e.name, "status", "PAID")
    elif action == "cancel":
        if st not in ("DRAFT", "APPROVED"):
            raise PayoutStateError(f"cannot cancel batch in {st}")
        doc.status = "CANCELLED"
        for e in frappe.get_all(
            ENTRY, filters={"batch": name}, fields=["name"], limit_page_length=20000
        ):
            frappe.db.set_value(ENTRY, e.name, {"status": "PENDING_PAYOUT", "batch": ""})
    else:
        raise InvalidArgumentError("unknown action")
    doc.save(ignore_permissions=True)
    write_audit(BATCH, name, action, {"to": doc.status})
    return {"name": name, "status": doc.status}


def list_batches(status: str = "", limit: int = 100) -> list[dict[str, Any]]:
    check(MODULE, "approve")  # tiền chi + MST/ngân hàng: chỉ người có quyền duyệt
    flt = {"status": status} if status else {}
    rows = frappe.get_all(
        BATCH,
        filters=flt,
        fields=[
            "name",
            "batch_type",
            "period_from",
            "period_to",
            "status",
            "total_gross",
            "total_pit",
            "total_net",
            "approved_by",
            "paid_on",
            "notes",
            "owner",
            "modified",
        ],
        order_by="modified desc",
        limit_page_length=min(int(limit), 300),
    )
    return [
        {
            **r,
            "total_gross": str(dec(r.total_gross)),
            "total_pit": str(dec(r.total_pit)),
            "total_net": str(dec(r.total_net)),
        }
        for r in rows
    ]


def get_batch(name: str) -> dict[str, Any]:
    doc = get_doc(BATCH, name)
    check(MODULE, "approve")
    names = {
        r.name: r.full_name
        for r in frappe.get_all(
            PARTNER,
            fields=["name", "full_name", "bank_name", "bank_account_no"],
            limit_page_length=5000,
        )
    }
    lines = [{**ln, "full_name": names.get(ln.get("partner"), "")} for ln in j(doc.lines_json, [])]
    return {
        "name": doc.name,
        "batch_type": doc.batch_type,
        "status": doc.status,
        "period_to": doc.period_to,
        "total_gross": str(dec(doc.total_gross)),
        "total_pit": str(dec(doc.total_pit)),
        "total_net": str(dec(doc.total_net)),
        "notes": doc.notes,
        "lines": lines,
    }


# ---------------------------------------------------------------- đánh giá phần giữ lại cuối tháng
def evaluate_month(month_end: date | str, *, system: bool = False) -> list[dict[str, Any]]:
    if not system:
        check(MODULE, "approve")
    end = frappe.utils.getdate(month_end)
    start = end.replace(day=1)
    holds: dict[str, list[Any]] = {}
    for e in frappe.get_all(
        ENTRY,
        filters={"status": "HELD", "role": "SELLER", "posting_date": ["<=", end]},
        fields=["name", "partner", "amount"],
        limit_page_length=20000,
    ):
        holds.setdefault(e.partner, []).append(e)
    out = []
    for pname, items in holds.items():
        amt = sum((dec(i.amount) for i in items), Decimal(0))
        orders = frappe.db.count(
            ORDER,
            {
                "partner": pname,
                "stage": ["in", ["DELIVERED", "RETURNED"]],
                "delivered_on": ["between", [start, end + timedelta(days=1)]],
            },
        )
        returns = frappe.db.count(
            ORDER,
            {
                "partner": pname,
                "stage": "RETURNED",
                "delivered_on": ["between", [start, end + timedelta(days=1)]],
            },
        )
        rel, forf, why = pt.evaluate_hold(
            amt, violation=False, shares=0, enforce_shares=False, min_shares=0, orders=orders, returns=returns,
            min_orders=setting_int("vita_retail_hold_min_orders", 5), max_return_pct=setting_dec("vita_retail_hold_max_return_pct", "10"),
        )  # fmt: skip
        for i in items:
            frappe.db.set_value(ENTRY, i.name, "status", "PENDING_PAYOUT")
        if forf > 0:
            _post(
                pname,
                "FORFEIT",
                -forf,
                MONTHLY,
                "PENDING_PAYOUT",
                f"hold:{pname}:{end.isoformat()}",
                "",
                "; ".join(why),
            )
        out.append(
            {
                "partner": pname,
                "hold": str(amt),
                "release": str(rel),
                "forfeit": str(forf),
                "reasons": why,
            }
        )
    return out


# ---------------------------------------------------------------- job nền
def module_enabled() -> bool:
    from vita_erp.vita_core.frappe_api import requested_modules
    from vita_erp.vita_core.registry import effective_state

    return bool(effective_state(requested_modules()).get(MODULE))


def weekly_job() -> None:
    """Thứ Sáu 06:00: gom hoa hồng tuần đến hết thứ Năm."""
    if module_enabled():
        create_batch(WEEKLY, today() - timedelta(days=1), system=True)


def monthly_job() -> None:
    """Ngày 5 hằng tháng: đánh giá phần giữ lại của tháng trước rồi tạo lô tháng."""
    if not module_enabled():
        return
    last = today().replace(day=1) - timedelta(days=1)
    evaluate_month(last, system=True)
    create_batch(MONTHLY, last, system=True)
