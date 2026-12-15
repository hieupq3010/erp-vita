"""Dịch vụ quy trình kho: ORM Frappe (phiếu ở "Vita Inventory Op") + StockPort; kiểm quyền ở đây."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import NotFoundError
from vita_erp.vita_core.frappe_api import action_predicate, check, record_of, write_audit

from .. import ports
from ..domain import issuing, receiving, stocktake, transfer, wave
from ..domain import job as jobmod
from ..domain.common import Key, to_qty
from ..domain.errors import InvalidTransitionError, InventoryOpsError

MODULE = "mod_inventory_ops"
DOCTYPE = "Vita Inventory Op"


def _today() -> date:
    return frappe.utils.getdate()


def _rec() -> rbac.Record:
    return rbac.Record(owner=frappe.session.user)


def _wh_rec(warehouse: str) -> rbac.Record:
    """Phạm vi theo KHO thao tác: owner/chi nhánh đọc từ bản ghi Warehouse (không tin người gọi),
    nên BRANCH_WAREHOUSE chặn kho chi nhánh khác. Không nêu kho (xem tất cả): phạm vi người gọi."""
    return record_of("Warehouse", warehouse, scope_fields=("branch",)) if warehouse else _rec()


def job_record(
    doc: Any, p: dict[str, Any], wh_cache: dict[str, rbac.Record | None] | None = None
) -> rbac.Record:
    """Phạm vi của MỘT việc kho: theo kho ghi trong bản ghi (không tin người gọi). Việc chưa có kho
    (đồng bộ chủ hàng) hoặc kho đã xoá: theo người lập."""
    wh = str(p.get("warehouse") or "")
    if wh:
        cache = wh_cache if wh_cache is not None else {}
        if wh not in cache:
            try:
                cache[wh] = _wh_rec(wh)
            except NotFoundError:
                cache[wh] = None
        rec = cache[wh]
        if rec is not None:
            return rec
    return rbac.Record(owner=doc.owner or "")


def job_filter(action: str) -> Any:
    """Bộ lọc việc kho theo quyền `action` trên từng kho (dựng 1 lần, nhớ kho đã tra)."""
    allowed = action_predicate(MODULE, action)
    cache: dict[str, rbac.Record | None] = {}
    return lambda doc, p: allowed(job_record(doc, p, cache))


def _expiries(items: list[str]) -> dict[tuple[str, str], date]:
    return ports.stock_port().expiries(items)


def _load(name: str, op_type: str) -> tuple[Any, dict[str, Any]]:
    doc = frappe.get_doc(DOCTYPE, name, for_update=True)
    if doc.op_type != op_type:
        raise InventoryOpsError("sai loại phiếu")
    return doc, json.loads(doc.payload or "{}")


def _create(
    op_type: str, status: str, payload: dict[str, Any], key: str | None, *, system: bool = False
) -> Any:
    """Idempotent: cùng `key` trả lại phiếu cũ. `system=True`: do hook của chứng từ khác gọi (người lập đơn bán không có
    quyền tạo phiếu kho theo DocPerm), quyền module đã được chứng từ nguồn kiểm."""
    if key:
        old = frappe.db.get_value(DOCTYPE, {"idempotency_key": key}, "name")
        if old:
            return frappe.get_doc(DOCTYPE, old)
    doc = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "op_type": op_type,
            "status": status,
            "payload": json.dumps(payload, default=str),
            "idempotency_key": key or None,
        }
    )
    doc.insert(ignore_permissions=system)
    write_audit(DOCTYPE, doc.name, "create", {"op_type": op_type})
    return doc


def _save(doc: Any, status: str, payload: dict[str, Any]) -> None:
    doc.status = status
    doc.payload = json.dumps(payload, default=str)
    doc.save()
    write_audit(DOCTYPE, doc.name, status, {})


def _stock(warehouses: list[str], items: list[str]) -> dict[Key, Decimal]:
    return ports.stock_port().snapshot(warehouses, items)


def _commit(before: dict[Key, Decimal], after: dict[Key, Decimal], ref: str, key: str) -> None:
    ports.stock_port().post_movements(
        ports.diff_movements(before, after), ref=ref, idempotency_key=key
    )


# ---- 1. Nhập kho -------------------------------------------------------------------------------
def _receipt_lines(raw: list[dict[str, Any]]) -> list[receiving.ReceiptLine]:
    return [
        receiving.ReceiptLine(
            item=str(r["item"]),
            qty=to_qty(r["qty"], allow_zero=True),
            remaining=to_qty(r["remaining"], allow_zero=True),
            tracking=str(r.get("tracking", "none")),
            lot=str(r.get("lot", "")),
            expiry=date.fromisoformat(r["expiry"]) if r.get("expiry") else None,
            needs_expiry=bool(r.get("needs_expiry", False)),
            serials=tuple(str(s) for s in r.get("serials", [])),
        )
        for r in raw
    ]


def simulate_receipt(warehouse: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    check(MODULE, "read", _wh_rec(warehouse))
    ls = _receipt_lines(lines)
    plan = receiving.simulate_receipt(
        _stock([warehouse], sorted({x.item for x in ls})), warehouse, ls, _today()
    )
    return {
        "simulated": True,
        "errors": {str(i): e for i, e in plan.errors.items()},
        "received_total": str(plan.received_total),
        "remaining_after": {str(i): str(q) for i, q in plan.remaining_after.items()},
    }


def post_receipt(warehouse: str, lines: list[dict[str, Any]], request_id: str) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(warehouse))
    ls = _receipt_lines(lines)
    items = sorted({x.item for x in ls})
    before = _stock([warehouse], items)
    after = receiving.post_receipt(before, warehouse, ls, _today())
    doc = _create("RECEIPT", "POSTED", {"warehouse": warehouse, "lines": lines}, request_id)
    _commit(before, after, doc.name, f"{doc.name}:post")
    return {"name": doc.name, "status": doc.status}


# ---- 2. Xuất kho -------------------------------------------------------------------------------
def simulate_issue(
    warehouse: str, item: str, qty: Any, designated_lot: str | None = None
) -> dict[str, Any]:
    check(MODULE, "read", _wh_rec(warehouse))
    q = to_qty(qty)
    before = _stock([warehouse], [item])
    exp = {lot: d for (i, lot), d in _expiries([item]).items() if i == item}
    plan, _ = issuing.simulate_issue(
        before, warehouse, item, q, _today(), expiries=exp, designated_lot=designated_lot
    )
    return {
        "simulated": True,
        "picks": [{"lot": lot, "qty": str(x)} for lot, x in plan.picks],
        "shortage": str(plan.shortage),
    }


def post_issue(
    warehouse: str, item: str, qty: Any, request_id: str, designated_lot: str | None = None
) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(warehouse))
    q = to_qty(qty)
    before = _stock([warehouse], [item])
    exp = {lot: d for (i, lot), d in _expiries([item]).items() if i == item}
    after = issuing.post_issue(
        before, warehouse, item, q, _today(), expiries=exp, designated_lot=designated_lot
    )
    doc = _create(
        "ISSUE",
        "POSTED",
        {"warehouse": warehouse, "item": item, "qty": str(q), "lot": designated_lot},
        request_id,
    )
    _commit(before, after, doc.name, f"{doc.name}:post")
    return {"name": doc.name, "status": doc.status}


# ---- 3. Điều chuyển 2 pha ----------------------------------------------------------------------
def _t_from(p: dict[str, Any], tid: str, state: str) -> transfer.Transfer:
    return transfer.Transfer(
        tid,
        p["source"],
        p["dest"],
        tuple(
            transfer.TransferLine(
                x["item"],
                x.get("lot", ""),
                Decimal(x["qty"]),
                Decimal(x.get("received", "0")),
                Decimal(x.get("returned", "0")),
            )
            for x in p["lines"]
        ),
        transfer.TransferState(state),
    )


def _t_payload(t: transfer.Transfer) -> dict[str, Any]:
    return {
        "source": t.source,
        "dest": t.dest,
        "lines": [
            {
                "item": x.item,
                "lot": x.lot,
                "qty": str(x.qty),
                "received": str(x.received),
                "returned": str(x.returned),
            }
            for x in t.lines
        ],
    }


def create_transfer(source: str, dest: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(source))
    payload = {
        "source": source,
        "dest": dest,
        "lines": [
            {"item": x["item"], "lot": x.get("lot", ""), "qty": str(to_qty(x["qty"]))}
            for x in lines
        ],
    }
    doc = _create("TRANSFER", "DRAFT", payload, None)
    return {"name": doc.name, "status": doc.status}


def _t_world(t: transfer.Transfer) -> dict[Key, Decimal]:
    items = sorted({x.item for x in t.lines})
    return _stock([t.source, t.dest, transfer.transit_wh(t.transfer_id)], items)


def simulate_transfer(source: str, dest: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    check(MODULE, "read", _wh_rec(source))
    t = transfer.Transfer(
        "SIM",
        source,
        dest,
        tuple(transfer.TransferLine(x["item"], x.get("lot", ""), to_qty(x["qty"])) for x in lines),
    )
    _, nt = transfer.simulate_dispatch(_t_world(t), t)
    return {"simulated": True, "state": nt.state.value}


def dispatch_transfer(name: str) -> dict[str, Any]:
    check(MODULE, "submit", _rec())
    doc, p = _load(name, "TRANSFER")
    t = _t_from(p, name, doc.status)
    before = _t_world(t)
    after, nt = transfer.dispatch(before, t)
    _commit(before, after, name, f"{name}:dispatch")
    _save(doc, nt.state.value, _t_payload(nt))
    return {"name": name, "status": nt.state.value}


def receive_transfer(name: str, received: list[dict[str, Any]]) -> dict[str, Any]:
    check(MODULE, "submit", _rec())
    doc, p = _load(name, "TRANSFER")
    t = _t_from(p, name, doc.status)
    got = {(x["item"], x.get("lot", "")): to_qty(x["qty"], allow_zero=True) for x in received}
    before = _t_world(t)
    after, nt = transfer.receive(before, t, got)
    _commit(before, after, name, f"{name}:receive:{doc.modified}")
    _save(doc, nt.state.value, _t_payload(nt))
    return {"name": name, "status": nt.state.value}


def close_transfer(name: str, cancel: bool) -> dict[str, Any]:
    """Huỷ chuyển (cancel=True) hoặc chốt nhận thiếu: phần đi đường quay về kho nguồn."""
    check(MODULE, "cancel" if cancel else "write", _rec())
    doc, p = _load(name, "TRANSFER")
    t = _t_from(p, name, doc.status)
    before = _t_world(t)
    final = transfer.TransferState.CANCELLED if cancel else transfer.TransferState.RECEIVED
    after, nt = transfer.return_remaining(before, t, final=final)
    _commit(before, after, name, f"{name}:close")
    _save(doc, nt.state.value, _t_payload(nt))
    return {"name": name, "status": nt.state.value}


# ---- 4. Soạn gộp Wave --------------------------------------------------------------------------
def _wave_inputs(
    warehouse: str, orders: list[dict[str, Any]]
) -> tuple[list[wave.PickOrder], list[wave.WaveLot]]:
    po = [
        wave.PickOrder(
            str(o["order_id"]),
            tuple((str(i), to_qty(q)) for i, q in o["lines"]),
            int(o.get("priority", 0)),
        )
        for o in orders
    ]
    items = sorted({i for o in po for i, _ in o.lines})
    exp = _expiries(items)
    locs = ports.stock_port().snapshot([warehouse], items)
    lots = [
        wave.WaveLot(i, lot, q, exp.get((i, lot)), location="") for (_, i, lot), q in locs.items()
    ]
    return po, lots


def _wave_json(plan: wave.WavePlan) -> dict[str, Any]:
    return {
        "pick_list": [
            {
                "location": p.location,
                "item": p.item,
                "lot": p.lot,
                "expiry": p.expiry.isoformat() if p.expiry else None,
                "qty": str(p.qty),
            }
            for p in plan.pick_list
        ],
        "allocations": [
            {"order_id": a.order_id, "item": a.item, "lot": a.lot, "qty": str(a.qty)}
            for a in plan.allocations
        ],
        "shortages": [{"order_id": o, "item": i, "qty": str(q)} for o, i, q in plan.shortages],
    }


def simulate_wave(
    warehouse: str, orders: list[dict[str, Any]], allow_partial: bool = True
) -> dict[str, Any]:
    check(MODULE, "read", _wh_rec(warehouse))
    po, lots = _wave_inputs(warehouse, orders)
    return {
        "simulated": True,
        **_wave_json(wave.plan_wave(po, lots, _today(), allow_partial=allow_partial)),
    }


def create_wave(
    warehouse: str, orders: list[dict[str, Any]], allow_partial: bool = True
) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(warehouse))
    po, lots = _wave_inputs(warehouse, orders)
    plan = wave.plan_wave(po, lots, _today(), allow_partial=allow_partial)
    doc = _create(
        "WAVE", wave.WaveState.DRAFT.value, {"warehouse": warehouse, **_wave_json(plan)}, None
    )
    return {"name": doc.name, "status": doc.status}


def advance_wave(name: str, to: str) -> dict[str, Any]:
    """DRAFT->RELEASED->PICKING->DONE. Sang DONE thì trừ tồn đúng theo pick list."""
    check(MODULE, "write", _rec())
    doc, p = _load(name, "WAVE")
    new = wave.advance(wave.WaveState(doc.status), wave.WaveState(to))
    if new is wave.WaveState.DONE:
        check(MODULE, "submit", _rec())
        items = sorted({x["item"] for x in p["pick_list"]})
        before = _stock([p["warehouse"]], items)
        plan = wave.WavePlan(
            (),
            (),
            tuple(
                wave.PickItem(x["location"], x["item"], x["lot"], None, Decimal(x["qty"]))
                for x in p["pick_list"]
            ),
        )
        after = wave.commit_wave(before, p["warehouse"], plan)
        _commit(before, after, name, f"{name}:done")
    _save(doc, new.value, p)
    return {"name": name, "status": new.value}


# ---- 5. Kiểm kê --------------------------------------------------------------------------------
def create_stocktake(warehouse: str) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(warehouse))
    doc = _create(
        "STOCKTAKE",
        stocktake.StocktakeState.DRAFT.value,
        {"warehouse": warehouse, "creator": frappe.session.user, "book": {}, "counted": {}},
        None,
    )
    return {"name": doc.name, "status": doc.status}


def start_count(name: str) -> dict[str, Any]:
    check(MODULE, "write", _rec())
    doc, p = _load(name, "STOCKTAKE")
    new = stocktake.advance(stocktake.StocktakeState(doc.status), stocktake.StocktakeState.COUNTING)
    book = stocktake.snapshot_book(_stock([p["warehouse"]], []), p["warehouse"])
    p["book"] = {f"{i}|{lot}": str(q) for (i, lot), q in book.items()}
    _save(doc, new.value, p)
    return {"name": name, "status": new.value}


def _parse_pairs(d: dict[str, Any]) -> dict[tuple[str, str], Decimal]:
    out: dict[tuple[str, str], Decimal] = {}
    for k, v in d.items():
        item, _, lot = k.partition("|")
        out[(item, lot)] = to_qty(v, allow_zero=True, name="counted")
    return out


def submit_count(name: str, counted: dict[str, Any]) -> dict[str, Any]:
    """`counted` khoá `item|lot` -> số đếm. Nộp xong -> chờ duyệt."""
    check(MODULE, "write", _rec())
    doc, p = _load(name, "STOCKTAKE")
    new = stocktake.advance(
        stocktake.StocktakeState(doc.status), stocktake.StocktakeState.PENDING_APPROVAL
    )
    p["counted"] = {k: str(to_qty(v, allow_zero=True, name="counted")) for k, v in counted.items()}
    vs = stocktake.compute_variances(_parse_pairs(p["book"]), _parse_pairs(p["counted"]))
    p["variances"] = [
        {"item": v.item, "lot": v.lot, "book": str(v.book), "counted": str(v.counted)} for v in vs
    ]
    _save(doc, new.value, p)
    return {"name": name, "status": new.value, "variance_lines": len(vs)}


def _variances(p: dict[str, Any]) -> tuple[stocktake.Variance, ...]:
    return tuple(
        stocktake.Variance(v["item"], v["lot"], Decimal(v["book"]), Decimal(v["counted"]))
        for v in p.get("variances", [])
    )


def decide_stocktake(name: str, approve: bool) -> dict[str, Any]:
    check(MODULE, "approve", _rec())
    doc, p = _load(name, "STOCKTAKE")
    st = stocktake.StocktakeState(doc.status)
    if approve:
        stocktake.approve_guard(p["creator"], frappe.session.user)
        new = stocktake.advance(st, stocktake.StocktakeState.APPROVED)
        p["approved_by"] = frappe.session.user
    else:
        new = stocktake.advance(st, stocktake.StocktakeState.COUNTING)
    _save(doc, new.value, p)
    return {"name": name, "status": new.value}


def simulate_stocktake_adjustment(name: str) -> dict[str, Any]:
    check(MODULE, "read", _rec())
    _, p = _load(name, "STOCKTAKE")
    vs = _variances(p)
    before = _stock([p["warehouse"]], sorted({v.item for v in vs}))
    after = stocktake.simulate_adjustment(before, p["warehouse"], vs)
    return {
        "simulated": True,
        "deltas": {
            f"{k[1]}|{k[2]}": str(v) for k, v in ports.diff_movements(before, after).items()
        },
    }


def post_stocktake_adjustment(name: str) -> dict[str, Any]:
    check(MODULE, "submit", _rec())
    doc, p = _load(name, "STOCKTAKE")
    new = stocktake.advance(stocktake.StocktakeState(doc.status), stocktake.StocktakeState.ADJUSTED)
    vs = _variances(p)
    before = _stock([p["warehouse"]], sorted({v.item for v in vs}))
    after = stocktake.post_adjustment(before, p["warehouse"], vs)
    _commit(before, after, name, f"{name}:adjust")
    _save(doc, new.value, p)
    return {"name": name, "status": new.value}


# ---- 6. Việc kho -------------------------------------------------------------------------------
def _job_from(p: dict[str, Any], status: str) -> jobmod.Job:
    return jobmod.Job(
        job_id=p["job_id"],
        stage=jobmod.Stage(status),
        ship_method=p.get("ship_method", jobmod.SELF_DELIVERY),
        remote_owner=bool(p.get("remote_owner", False)),
        connection_enabled=bool(p.get("connection_enabled", True)),
        cod_amount=Decimal(p.get("cod_amount", "0")),
        cash_collected=Decimal(p.get("cash_collected", "0")),
        picked_batches=tuple((b[0], Decimal(b[1])) for b in p.get("picked_batches", [])),
        pending_action=p.get("pending_action", ""),
        fail_reason=p.get("fail_reason", ""),
        delivered_on=date.fromisoformat(p["delivered_on"]) if p.get("delivered_on") else None,
        pii_purged=bool(p.get("pii_purged", False)),
        recipient=p.get("recipient", ""),
    )


def _job_payload(j: jobmod.Job) -> dict[str, Any]:
    return {
        "job_id": j.job_id,
        "ship_method": j.ship_method,
        "remote_owner": j.remote_owner,
        "connection_enabled": j.connection_enabled,
        "cod_amount": str(j.cod_amount),
        "cash_collected": str(j.cash_collected),
        "picked_batches": [[b, str(q)] for b, q in j.picked_batches],
        "pending_action": j.pending_action,
        "fail_reason": j.fail_reason,
        "delivered_on": j.delivered_on.isoformat() if j.delivered_on else None,
        "pii_purged": j.pii_purged,
        "recipient": j.recipient,
    }


def create_job(
    job_id: str, ship_method: str, remote_owner: bool, recipient: str = ""
) -> dict[str, Any]:
    check(MODULE, "create", _rec())
    j = jobmod.Job(
        job_id=job_id, ship_method=ship_method, remote_owner=remote_owner, recipient=recipient
    )
    doc = _create(
        "JOB", j.stage.value, {**_job_payload(j), "lines": [], "owner": ""}, f"job:{job_id}"
    )
    return {"name": doc.name, "status": doc.status}


def job_action(name: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    doc, p = _load(name, "JOB")
    check(MODULE, "write", job_record(doc, p))  # kho đọc từ bản ghi việc, không từ người gọi
    j = _job_from(p, doc.status)
    if action == "pick_done":
        picked = tuple((str(b), to_qty(q)) for b, q in args.get("picked", []))
        nj = jobmod.pick_done(j, picked)
    elif action == "ship":
        r = (
            ports.remote_port().ship(j.job_id, idempotency_key=f"{j.job_id}:ship")
            if j.remote_owner
            else None
        )
        nj = jobmod.ship(j, r)
    elif action == "resend":
        nj = jobmod.resend(
            j, ports.remote_port().ship(j.job_id, idempotency_key=f"{j.job_id}:ship")
        )
    elif action == "delivered":
        nj = jobmod.delivered(j, to_qty(args.get("cash", 0), allow_zero=True), _today())
    elif action == "delivery_failed":
        nj = jobmod.delivery_failed(j, str(args.get("reason", "")))
    elif action == "cancel":
        nj = jobmod.cancel(j)
    else:
        raise InvalidTransitionError(f"hành động không biết: {action}")
    _save(
        doc, nj.stage.value, {**p, **_job_payload(nj)}
    )  # giữ phần mở rộng (dòng hàng, chủ hàng...)
    return {"name": name, "status": nj.stage.value}
