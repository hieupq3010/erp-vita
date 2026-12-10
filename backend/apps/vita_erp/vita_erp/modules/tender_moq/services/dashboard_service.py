"""Tender Control Tower: 4 KPI + Hàng đợi Cần xử lý (thao tác một chạm) + bản tóm tắt AI tuỳ chọn."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.frappe_api import check

from ..domain import allocation as al
from ..domain import control as ct
from ..domain import demand as dm
from ..domain import pooling as pl
from ..domain.errors import AiUnavailableError
from ..ports import tender_ai
from . import common as c
from . import pool_hub_service as hub
from . import stock_service
from .logic import parse_date, to_dec

CLOSED = ("Closed", "Terminated", "Cancelled")
EXPIRING_DAYS = 60
SEV_VI = {ct.SEV_CRITICAL: "Khẩn", ct.SEV_HIGH: "Cao", ct.SEV_MEDIUM: "Theo dõi"}


def _running(today: date) -> list[Any]:
    rows = c.visible_rows(
        frappe.get_all(
            c.TENDER,
            fields=[
                "name",
                "tender_name",
                "customer",
                "contract_no",
                "end_date",
                "contract_value",
                "won_qty",
                "amended_delta",
                "called_qty",
                "status",
                "min_shelf_life_months",
                "min_shelf_life_ratio",
                "department",
                "branch",
                "owner",
            ],
            limit_page_length=500,
        )
    )
    return [
        t
        for t in rows
        if (t.status or "") not in CLOSED and (not t.end_date or parse_date(t.end_date) >= today)
    ]


def _lots(tenders: list[Any], today: date) -> list[dict[str, Any]]:
    """Lô đang tồn sắp (hoặc đã) dưới chuẩn Date của thầu chặt nhất chứa mặt hàng đó."""
    by_name = {t.name: t for t in tenders}
    reqs: dict[str, list[tuple[Decimal, Decimal, str]]] = {}
    for ti in frappe.get_all(c.TENDER_ITEM, fields=["tender", "item"], limit_page_length=5000):
        t = by_name.get(ti.tender)
        if t is not None and (
            to_dec(t.min_shelf_life_months) > 0 or to_dec(t.min_shelf_life_ratio) > 0
        ):
            reqs.setdefault(ti.item, []).append(
                (to_dec(t.min_shelf_life_months), to_dec(t.min_shelf_life_ratio), t.name)
            )
    names = c.item_names(reqs)
    out: list[dict[str, Any]] = []
    for item, lst in sorted(reqs.items()):
        months, ratio = ct.strictest((m, r) for m, r, _ in lst)
        owner = max(lst, key=lambda x: (x[0], x[1]))[2]
        for row in stock_service._batch_rows(item, lock=False):  # pyright: ignore[reportPrivateUsage]
            exp = parse_date(row["expiry"])
            mfg = parse_date(row["manufacturing"]) if row.get("manufacturing") else exp
            state, days = ct.lot_watch(exp, mfg, months, ratio, today)
            if state == ct.LOT_OK:
                continue
            out.append({"lot": row["batch"], "warehouse": row["warehouse"], "item": item, "item_name": names.get(item, item), "on_hand": c.s(to_dec(row["on_hand"])), "expiry": exp.isoformat(), "state": state, "days": days, "last_compliant": ct.last_compliant_delivery(exp, mfg, months, ratio).isoformat(), "tender": owner})  # fmt: skip
    out.sort(key=lambda x: (x["days"], x["lot"]))
    return out


def _call_off_rows(tender_names: set[str]) -> list[Any]:
    cos = frappe.get_all(
        c.CALL_OFF,
        filters={"status": "Open"},
        fields=[
            "name",
            "tender",
            "qty",
            "delivery_date",
            "allocation_status",
            "sla_risk_level",
            "hospital_doc_ref",
            "department",
            "branch",
            "owner",
        ],
        order_by="delivery_date asc",
        limit_page_length=1000,
    )
    return [x for x in c.visible_rows(cos) if x.tender in tender_names]


def _action(
    key: str, method: str, params: dict[str, Any], allowed: bool, why: str = ""
) -> dict[str, Any]:
    return {
        "key": key,
        "method": method,
        "params": params,
        "allowed": allowed,
        "reason": "" if allowed else why,
    }


def _item(key: str, kind: str, sev: str, due: int, title: str, detail: str, route: str, action: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    return {"key": key, "kind": kind, "severity": sev, "due_in_days": due, "title": title, "detail": detail, "route": route, "action": action}  # fmt: skip


def _q_call_offs(today: date, tenders: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    hospital = {t.name: (t.customer or t.tender_name) for t in tenders}
    for co in _call_off_rows(set(hospital)):
        due = (parse_date(co.delivery_date) - today).days
        status = co.allocation_status or al.RECEIVED
        route = f"/vita/tender/call-offs/{co.name}"
        when = str(co.delivery_date)[:10]
        if status == al.RECEIVED:
            sev = ct.SEV_CRITICAL if due <= 3 else ct.SEV_HIGH if due <= 14 else ct.SEV_MEDIUM
            act = _action("CONFIRM_ALLOCATION", "confirm_allocation", {"call_off": co.name}, c.allowed(c.MODULE, "create", co), "Bạn chưa có quyền xác nhận giữ chỗ")  # fmt: skip
            out.append(_item(f"co:{co.name}", "CALL_OFF_PENDING", sev, due, f"Đơn gọi {co.hospital_doc_ref or co.name} chưa giữ chỗ", f"{hospital[co.tender]} - giao {when} - SL {c.s(to_dec(co.qty))}", route, act))  # fmt: skip
        elif (
            status in (al.SHORTAGE, al.PARTIALLY_ALLOCATED) and (co.sla_risk_level or "") == al.RED
        ):
            out.append(_item(f"co:{co.name}", "CALL_OFF_RED", ct.SEV_CRITICAL, due, f"Đơn gọi {co.hospital_doc_ref or co.name} thiếu hàng, lead time không kịp", f"{hospital[co.tender]} - giao {when}", route))  # fmt: skip
    return out


def _demand_action(d: Any, first: str | None) -> dict[str, Any] | None:
    if first == dm.ACT_VERIFY:
        return _action(first, "verify_stock", {"demand": d.name}, c.allowed(c.MODULE, "lock_unlock", d), "Chỉ Thủ kho xác nhận tồn thực tế")  # fmt: skip
    if first in (dm.ACT_PO, dm.ACT_POOL, dm.ACT_AIR):
        ok = c.allowed(c.MODULE, "submit", d) and c.allowed(c.PURCHASE_MODULE, "create")
        m = {dm.ACT_PO: "create_po", dm.ACT_POOL: "add_to_pool", dm.ACT_AIR: "submit_air"}[first]
        return _action(first, m, {"demand": d.name}, ok, "Chỉ Người mua xử lý bước này")
    if first == dm.ACT_APPROVE_AIR:
        return _action(first, "approve_air", {"demand": d.name}, c.allowed(c.MODULE, "approve", d), "Cần quyền duyệt Air (không tự duyệt)")  # fmt: skip
    return None


def _q_demands() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    rows = frappe.get_all(c.DEMAND, filters={"status": ["in", [dm.OPEN, dm.VERIFIED, dm.AIR_APPROVAL]]}, fields=["name", "item", "qty", "source", "status", "sla_risk_level", "slack_sea", "recommended_mode", "required_date", "call_off", "department", "branch", "owner"], limit_page_length=300)  # fmt: skip
    for d in c.visible_rows(rows):
        rule = c.rule_for(d.item)
        moq = to_dec(rule.moq_qty) if rule else Decimal(0)
        acts = dm.next_actions(
            d.status, d.sla_risk_level or "", d.recommended_mode or "", to_dec(d.qty), moq
        )
        sev = {"RED": ct.SEV_CRITICAL, "YELLOW": ct.SEV_HIGH}.get(
            d.sla_risk_level or "", ct.SEV_MEDIUM
        )
        slack = d.slack_sea if d.slack_sea is not None else 99
        detail = f"Từ đơn gọi {d.call_off}" if d.call_off else "Nối kho Min/Max"
        out.append(_item(f"dm:{d.name}", "DEMAND", sev, int(slack), f"Nhu cầu mua {d.item} - SL {c.s(to_dec(d.qty))}", detail, "/vita/tender/replenishment", _demand_action(d, acts[0] if acts else None)))  # fmt: skip
    return out


def _q_pools(pools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in pools:
        sev = ct.deadline_severity(p["hours_left"]) if p["urgent"] else None
        if sev is None:
            continue
        hrs = p["hours_left"]
        left = "đã quá hạn" if hrs is not None and hrs <= 0 else f"còn {hrs} giờ"
        out.append(_item(f"pl:{p['name']}", "POOL_DEADLINE", sev, 0 if hrs is None else max(0, hrs // 24), f"{p['title']} {left} đến hạn đặt hàng", f"Đã gom {p['qty']}/{p['moq_qty']} ({p['moq_pct']}% MOQ)", f"/vita/tender/moq-pooling/{p['name']}"))  # fmt: skip
    return out


def _q_lots(lots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chỉ lô SẮP dưới chuẩn đưa vào hàng đợi; lô đã dưới chuẩn nằm ở danh sách theo dõi riêng (không làm ngập hàng đợi)."""
    out: list[dict[str, Any]] = []
    for lot in lots:
        if lot["state"] != ct.LOT_SOON:
            continue
        sev = ct.SEV_HIGH if lot["days"] <= 30 else ct.SEV_MEDIUM
        out.append(_item(f"lot:{lot['lot']}:{lot['warehouse']}", "LOT_WATCH", sev, lot["days"], f"Lô {lot['lot']} ({lot['item_name']}) còn {lot['days']} ngày đạt chuẩn Date", f"Tồn {lot['on_hand']} - HSD {lot['expiry']} - thầu {lot['tender']}", f"/vita/tender/contracts/{lot['tender']}"))  # fmt: skip
    return out


def _q_contracts(today: date, tenders: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in tenders:
        left = (parse_date(t.end_date) - today).days if t.end_date else -1
        if 0 <= left <= EXPIRING_DAYS:
            sev = ct.SEV_HIGH if left <= 30 else ct.SEV_MEDIUM
            out.append(_item(f"tn:{t.name}", "CONTRACT_EXPIRING", sev, left, f"Hợp đồng {t.contract_no or t.name} hết hạn sau {left} ngày", t.customer or t.tender_name, f"/vita/tender/contracts/{t.name}"))  # fmt: skip
    return out


def _queue(today: date, tenders: list[Any], lots: list[dict[str, Any]], pools: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    items = _q_call_offs(today, tenders) + _q_demands() + _q_pools(pools) + _q_lots(lots) + _q_contracts(today, tenders)  # fmt: skip
    ordered = ct.queue_order(
        [ct.QueueItem(x["key"], x["severity"], x["due_in_days"]) for x in items]
    )
    pos = {i.key: n for n, i in enumerate(ordered)}
    items.sort(key=lambda x: pos[x["key"]])
    for x in items:
        x["severity_label"] = SEV_VI[x["severity"]]
    return items


def overview() -> dict[str, Any]:
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    today = c.today()
    tenders = _running(today)
    total, called, pct = ct.running_value(
        ct.ContractValue(
            to_dec(t.contract_value),
            to_dec(t.won_qty) + to_dec(t.amended_delta),
            to_dec(t.called_qty),
        )
        for t in tenders
    )
    cos = _call_off_rows({t.name for t in tenders})
    red = [x for x in cos if (x.sla_risk_level or "") == al.RED]
    short = [x for x in cos if (x.allocation_status or "") in (al.SHORTAGE, al.PARTIALLY_ALLOCATED)]
    flagged = {x.name for x in red} | {x.name for x in short}
    lots = _lots(tenders, today)
    pools = [p for p in hub.board()["pools"] if p["status"] not in (pl.LOCKED, pl.PO_ISSUED)]
    urgent = [p for p in pools if p["urgent"]]
    queue = _queue(today, tenders, lots, pools)
    ai_on = c.module_on(c.AI_MODULE)
    ai_ok, ai_reason = (False, "")
    if ai_on:
        ai_ok, ai_reason = tender_ai().available()
    return {
        "server_today": today.isoformat(),
        "kpi": {
            "contract": {"count": len(tenders), "total_value": c.s(total), "called_value": c.s(called), "called_pct": str(pct)},
            "call_offs": {"flagged": len(flagged), "red": len(red), "shortage": len(short), "open": len(cos)},
            "pools": {"urgent": len(urgent), "open": len(pools), "hours_min": min((p["hours_left"] for p in urgent if p["hours_left"] is not None), default=None)},
            "lots": {"soon": sum(1 for x in lots if x["state"] == ct.LOT_SOON), "below": sum(1 for x in lots if x["state"] == ct.LOT_BELOW_NOW), "horizon_days": ct.LOT_WATCH_DAYS},
        },
        "queue": queue, "lots": lots[:20],
        "ai": {"module_on": ai_on, "available": ai_ok, "reason": ai_reason},
    }  # fmt: skip


def ai_briefing() -> dict[str, Any]:
    """Tóm tắt AI: chỉ dùng dữ kiện của hàng đợi hiện tại. Không tự gọi khi mở màn hình (tốn ngân sách)."""
    check(c.MODULE, "read", c.rbac.Record(owner=frappe.session.user))
    if not c.module_on(c.AI_MODULE):
        raise AiUnavailableError("Module AI Copilot đang tắt")
    port = tender_ai()
    ok, reason = port.available()
    if not ok:
        raise AiUnavailableError(reason)
    q = overview()["queue"]
    if not q:
        raise InvalidArgumentError("Không có việc nào cần xử lý để tóm tắt.")
    facts = [f"[{x['severity_label']}] {x['title']} ({x['detail']})" for x in q[:12]]
    return {"facts": facts, "narrative": port.narrate(facts)}
