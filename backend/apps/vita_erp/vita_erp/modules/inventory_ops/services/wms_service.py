"""Màn Kho kiểu Base/novamed: việc kho, xuất/nhận theo phiếu, cảnh báo, tồn theo chủ hàng, soạn gộp,
chuyến giao, bàn giao tiền, đồng bộ từ đơn bán. Phiếu lưu ở "Vita Inventory Op" (payload JSON);
quyết định nghiệp vụ nằm ở `domain/`, ghi sổ kho đi qua `ports.stock_port()`."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core import matrix_admin, rbac
from vita_erp.vita_core import metrics as metrics_lib
from vita_erp.vita_core.errors import NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import (
    action_predicate,
    check,
    get_setting,
    record_of,
    requested_modules,
    write_audit,
)
from vita_erp.vita_core.invariants import assert_invariant
from vita_erp.vita_core.registry import effective_state

from .. import ports
from ..domain import issuing, receiving, wms
from ..domain import job as jobmod
from ..domain.common import Key, to_qty
from ..domain.errors import InvalidTransitionError, InventoryOpsError
from . import ops_service as ops

MODULE = ops.MODULE
DOCTYPE = ops.DOCTYPE
SELF = jobmod.SELF_DELIVERY


# ---------------------------------------------------------------------------- tiện ích dùng chung
def _rec() -> rbac.Record:
    return rbac.Record(owner=frappe.session.user)


def _wh_rec(warehouse: str) -> rbac.Record:
    """Phạm vi theo KHO thao tác: owner/chi nhánh đọc từ bản ghi Warehouse (không tin người gọi),
    nên BRANCH_WAREHOUSE chặn kho chi nhánh khác. Không nêu kho (xem tất cả): phạm vi người gọi."""
    return record_of("Warehouse", warehouse, scope_fields=("branch",)) if warehouse else _rec()


def _job_rec(doc: Any, p: dict[str, Any]) -> rbac.Record:
    return ops.job_record(doc, p)


def _readable_warehouses(warehouse: str) -> list[str]:
    """Kho đọc được: kho nêu rõ (đã `check`) hoặc, khi để trống, chỉ những kho người gọi có quyền đọc
    (không phải "mọi kho")."""
    if warehouse:
        return [warehouse]
    allowed = action_predicate(MODULE, "read")
    out: list[str] = []
    for w in frappe.get_all("Warehouse", filters={"is_group": 0, "disabled": 0}, pluck="name"):
        if allowed(record_of("Warehouse", w, scope_fields=("branch",))):
            out.append(w)
    return out


def _today() -> date:
    return frappe.utils.getdate()


def _ops(op_type: str, limit: int = 500) -> list[tuple[Any, dict[str, Any]]]:
    rows = frappe.get_all(
        DOCTYPE,
        filters={"op_type": op_type},
        fields=["name", "status", "payload", "modified", "owner", "creation"],
        order_by="modified desc",
        limit_page_length=limit,
    )
    return [(r, json.loads(r.payload or "{}")) for r in rows]


def _load(name: str, op_type: str, *, lock: bool = False) -> tuple[Any, dict[str, Any]]:
    try:
        doc = frappe.get_doc(DOCTYPE, name, for_update=lock)
    except frappe.DoesNotExistError as e:
        raise NotFoundError(f"{name} không tồn tại") from e
    if doc.op_type != op_type:
        raise InventoryOpsError("sai loại phiếu")
    return doc, json.loads(doc.payload or "{}")


def _warehouses(warehouse: str) -> list[str]:
    if warehouse:
        return [warehouse]
    return list(frappe.get_all("Warehouse", filters={"is_group": 0, "disabled": 0}, pluck="name"))


def _item_info(items: list[str] | None = None) -> dict[str, dict[str, Any]]:
    flt: dict[str, Any] = {"disabled": 0}
    if items:
        flt["item_code"] = ["in", items]
    rows = frappe.get_all(
        "Item",
        filters=flt,
        fields=["item_code", "item_name", "stock_uom", "brand", "safety_stock"],
        limit_page_length=5000,
    )
    return {r.item_code: dict(r) for r in rows}


def _big_uom(items: list[str]) -> dict[str, tuple[str, Decimal]]:
    """UOM lớn nhất của mặt hàng (đơn vị, hệ số đổi ra đơn vị nhỏ); chỉ mặt hàng có quy đổi > 1."""
    if not items:
        return {}
    rows = frappe.get_all(
        "UOM Conversion Detail",
        filters={"parent": ["in", items]},
        fields=["parent", "uom", "conversion_factor"],
        parent_doctype="Item",
        limit_page_length=10000,
    )
    best: dict[str, tuple[str, Decimal]] = {}
    for r in rows:
        f = Decimal(str(r.conversion_factor or 0))
        if f > 1 and f > best.get(r.parent, ("", Decimal(1)))[1]:
            best[r.parent] = (r.uom, f)
    return best


def _lines_json(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for x in lines:
        out.append(
            {
                "item": str(x["item"]),
                "qty": str(to_qty(x["qty"])),
                "lot": str(x.get("lot") or ""),  # lô chỉ định (khoá)
                "deadline": str(x["deadline"]) if x.get("deadline") else "",
            }
        )
    if not out:
        raise InventoryOpsError("việc cần ít nhất một dòng hàng")
    return out


def _band_of_deadline(deadline: str, today: date) -> str:
    if not deadline:
        return "none"
    d = date.fromisoformat(deadline[:10])
    return (
        "overdue"
        if d < today
        else "today"
        if d == today
        else "soon"
        if (d - today).days <= 2
        else "ok"
    )


# ---------------------------------------------------------------------------- 1. Việc kho (G073/G074)
def _card(r: Any, p: dict[str, Any]) -> wms.JobCard:
    return wms.JobCard(
        r.name,
        jobmod.Stage(r.status),
        p.get("owner", ""),
        p.get("ship_method", SELF),
        p.get("pending_action", ""),
    )


def _job_row(r: Any, p: dict[str, Any], today: date) -> dict[str, Any]:
    lines = p.get("lines", [])
    dl = min((x.get("deadline") or "" for x in lines if x.get("deadline")), default="")
    return {
        "name": r.name, "job_id": p.get("job_id", ""), "stage": r.status, "owner": p.get("owner", ""),
        "ship_method": p.get("ship_method", SELF), "recipient": p.get("recipient", ""),
        "pending_action": p.get("pending_action", ""), "line_count": len(lines),
        "deadline": dl, "deadline_band": _band_of_deadline(dl, today), "trip": p.get("trip", ""),
        "cod_amount": p.get("cod_amount", "0"), "order_ref": p.get("order_ref", ""),
    }  # fmt: skip


def list_jobs(owner: str = "", ship_method: str = "") -> dict[str, Any]:
    check(MODULE, "read")
    today = _today()
    visible = ops.job_filter("read")
    rows = [(r, p) for r, p in _ops("JOB") if visible(r, p)]
    by_name = {r.name: (r, p) for r, p in rows}
    grouped = wms.group_by_stage(
        (_card(r, p) for r, p in rows), owner=owner, ship_method=ship_method
    )
    columns = [
        {"stage": st, "jobs": [_job_row(*by_name[c.name], today) for c in cards]}
        for st, cards in grouped.items()
    ]
    return {
        "columns": columns,
        "owners": sorted({p.get("owner", "") for _, p in rows if p.get("owner")}),
        "ship_methods": sorted({p.get("ship_method", SELF) for _, p in rows}),
        "pending_send": len(grouped[jobmod.Stage.PENDING_SEND.value]),
    }


def _fefo_hint(warehouse: str, item: str, qty: Decimal, lot: str) -> dict[str, Any]:
    """Gợi ý lô FEFO (hoặc lô chỉ định) cho một dòng; không ghi."""
    before = ops._stock([warehouse], [item])
    exp = {lt: d for (i, lt), d in ops._expiries([item]).items() if i == item}
    try:
        plan, _ = issuing.simulate_issue(
            before, warehouse, item, qty, _today(), expiries=exp, designated_lot=lot or None
        )
    except InventoryOpsError as e:
        return {"picks": [], "shortage": str(qty), "error": e.code}
    today = _today()
    return {
        "picks": [{"lot": lt, "qty": str(q), "expiry": exp[lt].isoformat() if lt in exp else None,
                   "band": jobmod.expiry_band(exp.get(lt), today)} for lt, q in plan.picks],
        "shortage": str(plan.shortage), "error": "",
    }  # fmt: skip


def job_detail(name: str) -> dict[str, Any]:
    doc, p = _load(name, "JOB")
    check(MODULE, "read", _job_rec(doc, p))
    today = _today()
    wh = p.get("warehouse", "")
    lines = []
    for x in p.get("lines", []):
        hint = (
            _fefo_hint(wh, x["item"], Decimal(x["qty"]), x.get("lot", ""))
            if wh and doc.status in (jobmod.Stage.NEED_PICK.value, jobmod.Stage.PICKED.value)
            else None
        )
        lines.append(
            {**x, "deadline_band": _band_of_deadline(x.get("deadline", ""), today), "hint": hint}
        )
    return {
        **_job_row(doc, p, today), "warehouse": wh, "lines": lines, "phone": p.get("phone", ""),
        "address": p.get("address", ""), "carrier": p.get("carrier", ""), "tracking": p.get("tracking", ""),
        "ship_fee": p.get("ship_fee", "0"), "fee_payer": p.get("fee_payer", ""),
        "cash_collected": p.get("cash_collected", "0"), "fail_reason": p.get("fail_reason", ""),
        "delivered_on": p.get("delivered_on"), "photo": p.get("photo", ""), "pii_purged": bool(p.get("pii_purged")),
        "picked_batches": p.get("picked_batches", []), "actions": [a for a in _actions(jobmod.Stage(doc.status))],
    }  # fmt: skip


def _actions(stage: jobmod.Stage) -> list[str]:
    return {
        jobmod.Stage.NEED_PICK: ["pick_done", "ship", "cancel"],
        jobmod.Stage.PICKED: ["ship", "cancel"],
        jobmod.Stage.PENDING_SEND: ["resend", "cancel"],
        jobmod.Stage.IN_DELIVERY: ["delivered", "delivery_failed"],
    }.get(stage, [])


def create_wms_job(
    job_id: str, warehouse: str, lines: list[dict[str, Any]], owner: str = "", ship_method: str = SELF,
    remote_owner: bool = False, recipient: str = "", phone: str = "", address: str = "",
    cod_amount: Any = 0, order_ref: str = "",
) -> dict[str, Any]:  # fmt: skip
    check(MODULE, "create", _wh_rec(warehouse))
    if not job_id.strip():
        raise InventoryOpsError("thiếu mã việc")
    j = jobmod.Job(job_id=job_id, ship_method=ship_method, remote_owner=remote_owner,
                   cod_amount=to_qty(cod_amount, allow_zero=True), recipient=recipient)  # fmt: skip
    payload = {
        **ops._job_payload(j), "warehouse": warehouse, "owner": owner, "lines": _lines_json(lines),
        "phone": phone, "address": address, "order_ref": order_ref,
    }  # fmt: skip
    doc = ops._create("JOB", j.stage.value, payload, f"job:{job_id}")
    return {"name": doc.name, "status": doc.status}


def set_shipping(
    name: str, carrier: str, tracking: str, fee: Any = 0, fee_payer: str = ""
) -> dict[str, Any]:
    doc, p = _load(name, "JOB", lock=True)
    check(MODULE, "write", _job_rec(doc, p))
    if jobmod.Stage(doc.status) not in (
        jobmod.Stage.NEED_PICK,
        jobmod.Stage.PICKED,
        jobmod.Stage.IN_DELIVERY,
    ):
        raise InvalidTransitionError("không sửa vận chuyển ở bước này")
    if fee_payer not in ("", "Khách", "Chủ hàng", "Thủ kho ứng"):
        raise InventoryOpsError("người trả phí không hợp lệ")
    p.update({"carrier": carrier.strip(), "tracking": tracking.strip(),
              "ship_fee": str(to_qty(fee, allow_zero=True, name="phí")), "fee_payer": fee_payer})  # fmt: skip
    ops._save(doc, doc.status, p)
    return {"name": name, "status": doc.status}


def finish_job(name: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    """Giao xong / giao lỗi kèm ảnh: thêm `photo` vào payload rồi chạy `job_action` (giữ nguyên phần mở rộng)."""
    r = ops.job_action(name, action, args)
    if args.get("photo"):
        doc, p = _load(name, "JOB", lock=True)
        p["photo"] = str(args["photo"])[:500]
        ops._save(doc, doc.status, p)
    return r


# ---------------------------------------------------------------------------- 2. Xuất hàng theo phiếu (G075)
def issue_queue(warehouse: str = "") -> list[dict[str, Any]]:
    if warehouse:
        check(MODULE, "read", _wh_rec(warehouse))
    else:
        check(MODULE, "read")  # để trống không phải "mọi kho": lọc từng việc theo kho bên dưới
    visible = ops.job_filter("read")
    today = _today()
    out = []
    for r, p in _ops("JOB"):
        if r.status != jobmod.Stage.NEED_PICK.value or (
            warehouse and p.get("warehouse") != warehouse
        ):
            continue
        if not visible(r, p):
            continue
        row = _job_row(r, p, today)
        row["warehouse"] = p.get("warehouse", "")
        row["lines"] = [
            {**x, "deadline_band": _band_of_deadline(x.get("deadline", ""), today)}
            for x in p.get("lines", [])
        ]
        out.append(row)
    return sorted(out, key=lambda x: (x["deadline"] or "9999", x["name"]))


def _issue_plan(
    warehouse: str, lines: list[dict[str, Any]]
) -> tuple[dict[Key, Decimal], dict[Key, Decimal], list[dict[str, Any]]]:
    items = sorted({str(x["item"]) for x in lines})
    before = ops._stock([warehouse], items)
    exp = ops._expiries(items)
    cur: dict[Key, Decimal] = dict(before)
    result: list[dict[str, Any]] = []
    for x in lines:
        item, q, lot = str(x["item"]), to_qty(x["qty"]), str(x.get("lot") or "") or None
        per = {lt: d for (i, lt), d in exp.items() if i == item}
        plan, _ = issuing.simulate_issue(
            cur, warehouse, item, q, _today(), expiries=per, designated_lot=lot
        )
        cur = issuing.post_issue(
            cur, warehouse, item, q, _today(), expiries=per, designated_lot=lot
        )
        result.append({"item": item, "qty": str(q), "picks": [{"lot": lt, "qty": str(v)} for lt, v in plan.picks],
                       "shortage": str(plan.shortage)})  # fmt: skip
    return before, cur, result


def simulate_issue_lines(warehouse: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Bước "xem lại" trước khi xác nhận xuất: không ghi DB."""
    check(MODULE, "read", _wh_rec(warehouse))
    try:
        _, _, res = _issue_plan(warehouse, lines)
    except InventoryOpsError as e:
        return {"simulated": True, "ok": False, "error": e.code, "message": str(e), "lines": []}
    return {"simulated": True, "ok": True, "error": "", "message": "", "lines": res}


def post_issue_lines(
    warehouse: str, lines: list[dict[str, Any]], request_id: str, job: str = ""
) -> dict[str, Any]:
    """Xuất nhiều dòng trong MỘT giao dịch sổ; idempotent theo `request_id`; nếu có `job` thì đánh dấu Đã soạn."""
    check(MODULE, "create", _wh_rec(warehouse))
    before, after, res = _issue_plan(warehouse, lines)
    total_before = sum(before.values(), Decimal(0))
    issued = sum((Decimal(x["qty"]) for x in res), Decimal(0))
    assert_invariant(
        total_before - issued == sum(after.values(), Decimal(0)), "issue_lines.conservation"
    )
    doc = ops._create(
        "ISSUE", "POSTED", {"warehouse": warehouse, "lines": res, "job": job}, request_id
    )
    ops._commit(before, after, doc.name, f"{doc.name}:post")
    if job:
        picked = [(pk["lot"], pk["qty"]) for x in res for pk in x["picks"]]
        ops.job_action(job, "pick_done", {"picked": picked})
    return {"name": doc.name, "status": doc.status, "lines": res}


# ---------------------------------------------------------------------------- 3. Nhận hàng theo đơn mua (G076)
def create_inbound(
    supplier: str, po: str, warehouse: str, lines: list[dict[str, Any]]
) -> dict[str, Any]:
    """Lập phiếu chờ nhận (từ đơn mua đã duyệt): mỗi dòng gồm mã, SL đặt, kiểu theo dõi, danh mục serial của NCC."""
    check(MODULE, "create", _wh_rec(warehouse))
    norm = [
        {"item": str(x["item"]), "ordered": str(to_qty(x["ordered"])), "received": "0",
         "tracking": str(x.get("tracking", "none")), "needs_expiry": bool(x.get("needs_expiry", False)),
         "catalog": [str(s) for s in x.get("catalog", [])]}
        for x in lines
    ]  # fmt: skip
    doc = ops._create(
        "INBOUND",
        "Chờ nhận",
        {"supplier": supplier, "po": po, "warehouse": warehouse, "lines": norm},
        f"inbound:{po}",
    )
    return {"name": doc.name, "status": doc.status}


def inbound_list(warehouse: str = "") -> list[dict[str, Any]]:
    check(MODULE, "read", _wh_rec(warehouse) if warehouse else None)
    out = []
    readable = set(_readable_warehouses(warehouse))
    for r, p in _ops("INBOUND"):
        if r.status == "Đã nhận đủ" or (warehouse and p.get("warehouse") != warehouse):
            continue
        if p.get("warehouse") not in readable:
            continue
        out.append({"name": r.name, "status": r.status, "supplier": p.get("supplier", ""), "po": p.get("po", ""),
                    "warehouse": p.get("warehouse", ""), "lines": p.get("lines", [])})  # fmt: skip
    return out


def check_serials(name: str, item: str, scanned: list[str]) -> dict[str, Any]:
    check(MODULE, "read", _rec())
    _, p = _load(name, "INBOUND")
    line = next((x for x in p["lines"] if x["item"] == item), None)
    if line is None:
        raise InventoryOpsError("mặt hàng không thuộc phiếu")
    rec = receiving.reconcile_serials(scanned, line.get("catalog") or None)
    return {"missing": list(rec.missing), "extra": list(rec.extra), "duplicate": list(rec.duplicate),
            "ok": not (rec.extra or rec.duplicate)}  # fmt: skip


def _inbound_lines(p: dict[str, Any], got: list[dict[str, Any]]) -> list[receiving.ReceiptLine]:
    by_item = {x["item"]: x for x in p["lines"]}
    out: list[receiving.ReceiptLine] = []
    for g in got:
        base = by_item.get(str(g["item"]))
        if base is None:
            raise InventoryOpsError("mặt hàng không thuộc phiếu")
        remaining = Decimal(base["ordered"]) - Decimal(base["received"])
        out.append(receiving.ReceiptLine(
            item=base["item"], qty=to_qty(g["qty"]), remaining=remaining, tracking=base["tracking"],
            lot=str(g.get("lot", "")), expiry=date.fromisoformat(g["expiry"]) if g.get("expiry") else None,
            needs_expiry=bool(base["needs_expiry"]), serials=tuple(str(s) for s in g.get("serials", [])),
        ))  # fmt: skip
    return out


def simulate_inbound(name: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    check(MODULE, "read", _rec())
    _, p = _load(name, "INBOUND")
    ls = _inbound_lines(p, lines)
    plan = receiving.simulate_receipt(
        ops._stock([p["warehouse"]], sorted({x.item for x in ls})), p["warehouse"], ls, _today()
    )
    return {"simulated": True, "errors": {str(i): e for i, e in plan.errors.items()},
            "received_total": str(plan.received_total)}  # fmt: skip


def receive_inbound(name: str, lines: list[dict[str, Any]], request_id: str) -> dict[str, Any]:
    check(MODULE, "create", _rec())
    doc, p = _load(name, "INBOUND", lock=True)
    done_key = f"inbound:{name}:{request_id}"
    if frappe.db.exists(DOCTYPE, {"idempotency_key": done_key}):
        return {"name": name, "status": doc.status, "duplicate": True}
    ls = _inbound_lines(p, lines)
    items = sorted({x.item for x in ls})
    before = ops._stock([p["warehouse"]], items)
    after = receiving.post_receipt(before, p["warehouse"], ls, _today())
    marker = ops._create(
        "RECEIPT",
        "POSTED",
        {"warehouse": p["warehouse"], "lines": lines, "inbound": name},
        done_key,
    )
    ops._commit(before, after, marker.name, f"{marker.name}:post")
    for x in ls:
        for base in p["lines"]:
            if base["item"] == x.item:
                base["received"] = str(Decimal(base["received"]) + x.qty)
    full = all(Decimal(b["received"]) >= Decimal(b["ordered"]) for b in p["lines"])
    ops._save(doc, "Đã nhận đủ" if full else "Nhận một phần", p)
    return {"name": name, "status": doc.status}


# ---------------------------------------------------------------------------- 4. Cảnh báo + tồn theo chủ hàng (G078/G079)
def _lot_rows(warehouse: str) -> list[wms.LotRow]:
    whs = _readable_warehouses(warehouse)
    if not whs:
        return []
    snap = ports.stock_port().snapshot(whs, [])
    items = sorted({k[1] for k in snap})
    exp = ports.stock_port().expiries(items)
    return [wms.LotRow(w, i, lt, q, exp.get((i, lt))) for (w, i, lt), q in snap.items()]


def expiring_batches(warehouse: str = "", days: int = 270) -> list[dict[str, object]]:
    check(MODULE, "read", _wh_rec(warehouse) if warehouse else None)
    return wms.expiring_lots(_lot_rows(warehouse), _today(), max(0, int(days)))


def below_reorder_items(warehouse: str = "") -> list[dict[str, str]]:
    check(MODULE, "read", _wh_rec(warehouse) if warehouse else None)
    info = _item_info()
    on_hand: dict[str, Decimal] = {}
    for r in _lot_rows(warehouse):
        on_hand[r.item] = on_hand.get(r.item, Decimal(0)) + r.qty
    level = {c: Decimal(str(v.get("safety_stock") or 0)) for c, v in info.items()}
    rows = wms.below_reorder(on_hand, level)
    for r in rows:
        r["item_name"] = str(info.get(r["item"], {}).get("item_name") or r["item"])
    return rows


def stock_by_owner(warehouse: str = "") -> list[dict[str, object]]:
    check(MODULE, "read", _wh_rec(warehouse) if warehouse else None)
    info = _item_info()
    return wms.group_stock_by_owner(
        _lot_rows(warehouse), {c: str(v.get("brand") or "") for c, v in info.items()}, _today()
    )


# ---------------------------------------------------------------------------- 5. Soạn gộp (G080)
def wave_candidates(warehouse: str) -> list[dict[str, Any]]:
    check(MODULE, "read", _wh_rec(warehouse))
    return [
        {
            "name": r.name,
            "owner": p.get("owner", ""),
            "recipient": p.get("recipient", ""),
            "lines": p.get("lines", []),
        }
        for r, p in _ops("JOB")
        if r.status == jobmod.Stage.NEED_PICK.value and p.get("warehouse") == warehouse
    ]


def _orders_from_jobs(warehouse: str, jobs: list[str]) -> list[dict[str, Any]]:
    orders = []
    for n in jobs:
        _, p = _load(n, "JOB")
        if p.get("warehouse") != warehouse:
            raise InventoryOpsError(f"{n} thuộc kho khác")
        orders.append({"order_id": n, "lines": [[x["item"], x["qty"]] for x in p.get("lines", [])]})
    if not orders:
        raise InventoryOpsError("chưa chọn việc nào")
    return orders


def _pack_text(items: list[str], qty_by_item: dict[str, Decimal]) -> dict[str, str]:
    info = _item_info(items)
    big = _big_uom(items)
    out = {}
    for i, q in qty_by_item.items():
        small = str(info.get(i, {}).get("stock_uom") or "")
        uom, f = big.get(i, ("", Decimal(1)))
        out[i] = wms.format_packs(q, f, uom, small)
    return out


def simulate_wave_from_jobs(
    warehouse: str, jobs: list[str], allow_partial: bool = True
) -> dict[str, Any]:
    check(MODULE, "read", _wh_rec(warehouse))
    res = ops.simulate_wave(warehouse, _orders_from_jobs(warehouse, jobs), allow_partial)
    return {**res, **_wave_overview(res["pick_list"])}


def _wave_overview(pick_list: list[dict[str, Any]]) -> dict[str, Any]:
    """Tổng tách chủ hàng -> mặt hàng -> lô, kèm "2 thùng + 7 túi"."""
    items = sorted({x["item"] for x in pick_list})
    info = _item_info(items)
    qty_by_item: dict[str, Decimal] = {}
    for x in pick_list:
        qty_by_item[x["item"]] = qty_by_item.get(x["item"], Decimal(0)) + Decimal(x["qty"])
    packs = _pack_text(items, qty_by_item)
    tree: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for x in pick_list:
        owner = str(info.get(x["item"], {}).get("brand") or "") or "Chưa gán chủ hàng"
        tree.setdefault(owner, {}).setdefault(x["item"], []).append(x)
    owners = [
        {"owner": o, "items": [{"item": i, "item_name": str(info.get(i, {}).get("item_name") or i),
                                "qty": str(qty_by_item[i]), "pack_text": packs[i], "lots": lots}
                               for i, lots in sorted(its.items())]}
        for o, its in sorted(tree.items())
    ]  # fmt: skip
    return {"owners": owners}


def create_wave_from_jobs(
    warehouse: str, jobs: list[str], allow_partial: bool = True
) -> dict[str, Any]:
    check(MODULE, "create", _wh_rec(warehouse))
    return ops.create_wave(warehouse, _orders_from_jobs(warehouse, jobs), allow_partial)


def wave_detail(name: str) -> dict[str, Any]:
    check(MODULE, "read", _rec())
    doc, p = _load(name, "WAVE")
    return {"name": name, "status": doc.status, "warehouse": p["warehouse"], "shortages": p.get("shortages", []),
            "allocations": p.get("allocations", []), **_wave_overview(p.get("pick_list", []))}  # fmt: skip


def list_waves() -> list[dict[str, Any]]:
    check(MODULE, "read", _rec())
    return [{"name": r.name, "status": r.status, "warehouse": p.get("warehouse", ""), "lines": len(p.get("pick_list", [])),
             "modified": str(r.modified)} for r, p in _ops("WAVE", 50)]  # fmt: skip


# ---------------------------------------------------------------------------- 6. Chuyến tự giao (G081)
def _trip_jobs(p: dict[str, Any]) -> list[tuple[Any, dict[str, Any]]]:
    out = []
    for n in p.get("jobs", []):
        r = frappe.get_doc(DOCTYPE, n)
        out.append((r, json.loads(r.payload or "{}")))
    return out


def _trip_view(r: Any, p: dict[str, Any]) -> dict[str, Any]:
    jobs = _trip_jobs(p)
    tj = [wms.TripJob(n.name, jobmod.Stage(n.status), i) for i, (n, _) in enumerate(jobs)]
    cash = sum((Decimal(jp.get("cash_collected", "0")) for _, jp in jobs), Decimal(0))
    return {"name": r.name, "driver": p.get("driver", ""), "plate": p.get("plate", ""), "state": wms.trip_state(tj),
            "cash": str(cash), "jobs": [{"name": n.name, "seq": i + 1, "stage": n.status, "recipient": jp.get("recipient", ""),
                                         "address": jp.get("address", ""), "cod_amount": jp.get("cod_amount", "0"),
                                         "fail_reason": jp.get("fail_reason", "")} for i, (n, jp) in enumerate(jobs)]}  # fmt: skip


def list_trips() -> list[dict[str, Any]]:
    check(MODULE, "read", _rec())
    return [_trip_view(r, p) for r, p in _ops("TRIP", 100)]


def create_trip(driver: str, plate: str = "") -> dict[str, Any]:
    check(MODULE, "create", _rec())
    if not driver.strip():
        raise InventoryOpsError("cần tên người giao")
    doc = ops._create(
        "TRIP", "Mở", {"driver": driver.strip(), "plate": plate.strip(), "jobs": []}, None
    )
    return {"name": doc.name}


def _set_job_trip(job: str, trip: str) -> None:
    jd, jp = _load(job, "JOB", lock=True)
    jp["trip"] = trip
    ops._save(jd, jd.status, jp)


def trip_add_job(trip: str, job: str) -> dict[str, Any]:
    check(MODULE, "write", _rec())
    doc, p = _load(trip, "TRIP", lock=True)
    jd, jp = _load(job, "JOB")
    wms.can_join_trip(jobmod.Stage(jd.status), jp.get("ship_method", SELF), jp.get("trip", ""))
    if len(p["jobs"]) >= wms.MAX_TRIP_JOBS:
        raise InventoryOpsError("chuyến đã đủ việc")
    p["jobs"].append(job)
    ops._save(doc, doc.status, p)
    _set_job_trip(job, trip)
    return _trip_view(doc, p)


def trip_remove_job(trip: str, job: str) -> dict[str, Any]:
    check(MODULE, "write", _rec())
    doc, p = _load(trip, "TRIP", lock=True)
    if job not in p["jobs"]:
        raise InventoryOpsError("việc không thuộc chuyến")
    p["jobs"] = [j for j in p["jobs"] if j != job]
    ops._save(doc, doc.status, p)
    _set_job_trip(job, "")
    return _trip_view(doc, p)


def trip_move_job(trip: str, job: str, index: int) -> dict[str, Any]:
    check(MODULE, "write", _rec())
    doc, p = _load(trip, "TRIP", lock=True)
    p["jobs"] = wms.reorder_seq(p["jobs"], job, int(index))
    ops._save(doc, doc.status, p)
    return _trip_view(doc, p)


# ---------------------------------------------------------------------------- 7. Bàn giao tiền (G082)
def _cash_events() -> list[wms.CashEvent]:
    """Sự kiện tiền CHỈ từ việc/phiếu bàn giao người gọi đọc được (theo kho của việc, theo người lập phiếu)."""
    ev: list[wms.CashEvent] = []
    job_ok = ops.job_filter("read")
    ho_ok = action_predicate(MODULE, "read")
    for r, p in _ops("JOB", 2000):
        if not job_ok(r, p):
            continue
        owner = p.get("owner", "") or "Chưa gán chủ hàng"
        if r.status == jobmod.Stage.DONE.value and Decimal(p.get("cash_collected", "0")) > 0:
            ev.append(wms.CashEvent(owner, "COLLECT", Decimal(p["cash_collected"])))
        if (
            p.get("fee_payer") == "Thủ kho ứng"
            and Decimal(p.get("ship_fee", "0")) > 0
            and r.status != jobmod.Stage.CANCELLED.value
        ):
            ev.append(wms.CashEvent(owner, "SHIP_ADVANCE", Decimal(p["ship_fee"])))
    for r, p in _ops("HANDOVER", 2000):
        if not ho_ok(rbac.Record(owner=r.owner or "")):
            continue
        if r.status != "Từ chối":
            ev.append(wms.CashEvent(p["owner"], "HANDOVER", Decimal(p["amount"])))
    return ev


def cash_overview() -> dict[str, Any]:
    check(MODULE, "read")
    ho_ok = action_predicate(MODULE, "read")
    held = wms.cash_held(_cash_events())
    return {
        "owners": [{"owner": o, **{k: str(v) for k, v in d.items()}} for o, d in sorted(held.items())],
        "recent": [{"name": r.name, "status": r.status, "owner": p["owner"], "amount": p["amount"], "receiver": p["receiver"],
                    "note": p.get("note", ""), "photo": p.get("photo", ""), "by": r.owner, "modified": str(r.modified)}
                   for r, p in _ops("HANDOVER", 30) if ho_ok(rbac.Record(owner=r.owner or ""))],
    }  # fmt: skip


def create_handover(
    owner: str, amount: Any, receiver: str, note: str = "", photo: str = ""
) -> dict[str, Any]:
    check(MODULE, "create")
    amt = to_qty(amount, name="số tiền")
    held = wms.cash_held(_cash_events())
    wms.validate_handover(held.get(owner, {}).get("holding", Decimal(0)), amt)
    if not receiver.strip():
        raise InventoryOpsError("cần người nhận")
    doc = ops._create("HANDOVER", "Chờ xác nhận", {"owner": owner, "amount": str(amt), "receiver": receiver.strip(),
                                                   "note": note, "photo": photo[:500]}, None)  # fmt: skip
    return {"name": doc.name, "status": doc.status}


def decide_handover(name: str, accept: bool) -> dict[str, Any]:
    """Bên nhận xác nhận/từ chối; người lập không tự xác nhận phiếu của mình."""
    doc, p = _load(name, "HANDOVER", lock=True)
    check(MODULE, "approve", rbac.Record(owner=doc.owner))  # người lập không duyệt phiếu của mình
    if doc.status != "Chờ xác nhận":
        raise InvalidTransitionError("phiếu đã xử lý")
    if frappe.session.user == doc.owner:
        from ..domain.errors import SelfApprovalError

        raise SelfApprovalError("người lập không tự xác nhận bàn giao")
    ops._save(doc, "Đã xác nhận" if accept else "Từ chối", p)
    return {"name": name, "status": doc.status}


# ---------------------------------------------------------------------------- 8. Đơn bán -> việc kho, xoá PII, đồng bộ (G083/G084)
def _enabled() -> bool:
    return bool(effective_state(requested_modules()).get(MODULE, False))


def _create_order_job(
    order: str, recipient: str, warehouse: str, lines: list[dict[str, Any]]
) -> None:
    """Tạo việc kho cho một đơn bán (idempotent theo mã đơn)."""
    if not lines:
        return
    payload = {
        **ops._job_payload(jobmod.Job(job_id=_job_id(order), recipient=recipient)),
        "warehouse": warehouse, "owner": "", "lines": _lines_json(lines), "order_ref": order,
    }  # fmt: skip
    ops._create("JOB", jobmod.Stage.NEED_PICK.value, payload, f"job:{_job_id(order)}", system=True)


def _cancel_order_job(order: str) -> None:
    """Huỷ việc kho của đơn nếu còn huỷ được; việc đang giao/đã xong giữ nguyên (ghi nhật ký)."""
    name = frappe.db.get_value(DOCTYPE, {"idempotency_key": f"job:{_job_id(order)}"}, "name")
    if not name:
        return
    d, p = _load(name, "JOB", lock=True)
    try:
        nj = jobmod.cancel(ops._job_from(p, d.status))
    except InvalidTransitionError:
        write_audit(DOCTYPE, name, "so_cancel_ignored", {"stage": d.status})
        return
    ops._save(d, nj.stage.value, {**p, **ops._job_payload(nj)})


def on_sales_order_submit(doc: Any, _method: str | None = None) -> None:
    """Hook doc_events Sales Order.on_submit: tạo việc kho (idempotent theo mã đơn); tự kiểm cờ module."""
    if not _enabled():
        return
    lines = [
        {"item": i.item_code, "qty": str(i.qty), "lot": getattr(i, "vita_lo_chi_dinh", "") or "",
         "deadline": str(getattr(i, "vita_han_giao", "") or doc.get("delivery_date") or "")}
        for i in doc.get("items") or []
        if i.item_code and Decimal(str(i.qty or 0)) > 0
    ]  # fmt: skip
    if not lines:
        return
    wh = doc.get("set_warehouse") or (doc.get("items") or [None])[0].get("warehouse") or ""
    _create_order_job(doc.name, doc.get("customer_name") or doc.get("customer") or "", wh, lines)


def on_quotation_update(doc: Any, _method: str | None = None) -> None:
    """Hook doc_events "Vita Sales Quotation".on_update: đơn bán VITA là báo giá đã xác nhận. Xác nhận -> việc kho
    "Cần soạn" (idempotent theo mã đơn); huỷ đơn -> huỷ việc nếu còn huỷ được. Tự kiểm cờ module."""
    if not _enabled():
        return
    status = str(doc.get("status") or "")
    if status == "Cancelled":
        _cancel_order_job(doc.name)
        return
    if status != "Confirmed":
        return
    rows = json.loads(doc.get("lines_json") or "[]")
    lines = [
        {"item": str(r["item"]), "qty": str(r["qty"]), "lot": "", "deadline": ""}
        for r in rows
        if r.get("item") and Decimal(str(r.get("qty") or 0)) > 0
    ]  # fmt: skip
    wh = next((str(r["warehouse"]) for r in rows if r.get("warehouse")), "")
    _create_order_job(doc.name, str(doc.get("customer") or ""), wh, lines)


def _job_id(order: str) -> str:
    return wms.job_id_for_order(order)


def on_sales_order_cancel(doc: Any, _method: str | None = None) -> None:
    """Hook Sales Order.on_cancel: huỷ việc kho nếu còn huỷ được; việc đang giao/đã xong giữ nguyên."""
    if not _enabled():
        return
    _cancel_order_job(doc.name)


def purge_expired_pii() -> int:
    """Tác vụ nền hằng ngày: xoá thông tin người nhận sau 30 ngày kể từ khi việc kết thúc."""
    if not _enabled():
        return 0
    n = 0
    today = _today()
    for r, p in _ops("JOB", 5000):
        j = ops._job_from(p, r.status)
        if jobmod.purge_due(j, today):
            doc = frappe.get_doc(DOCTYPE, r.name, for_update=True)
            p.update({**ops._job_payload(jobmod.purge_pii(j)), "phone": "", "address": ""})
            ops._save(doc, doc.status, p)
            n += 1
    return n


REMOTE_SYNC_TOKEN_HEADER = "X-Vita-Remote-Sync-Token"  # tên header


def _require_remote_sync_caller() -> None:
    if frappe.session.user == "Administrator" or matrix_admin.is_admin(frappe.get_roles()):
        return
    expected = str(get_setting("vita_remote_sync_token") or "")
    if metrics_lib.token_matches(frappe.get_request_header(REMOTE_SYNC_TOKEN_HEADER), expected):
        return
    frappe.local.response["http_status_code"] = 403
    raise PermissionDeniedError("remote_sync_forbidden")


def apply_remote_sync(job_id: str, remote_stage: str) -> dict[str, Any]:
    """Áp trạng thái chủ hàng gửi về (webhook/tác vụ nền): chỉ TẠO việc khi "Đang đóng gói".
    Chỉ System Manager/Administrator hoặc người gọi mang token webhook cấu hình (`vita_remote_sync_token`):
    quyền `write` thường không đủ vì thao tác này tạo/đổi việc của mọi kho."""
    _require_remote_sync_caller()
    name = frappe.db.get_value(DOCTYPE, {"idempotency_key": f"job:{job_id}"}, "name")
    cur = None
    doc = None
    p: dict[str, Any] = {}
    if name:
        doc, p = _load(name, "JOB", lock=True)
        cur = ops._job_from(p, doc.status)
    new = jobmod.sync_from_remote(cur, remote_stage, job_id)
    if new is None:
        return {"name": name, "status": cur.stage.value if cur else None, "changed": False}
    if doc is None:
        created = ops._create(
            "JOB",
            new.stage.value,
            {**ops._job_payload(new), "lines": [], "owner": ""},
            f"job:{job_id}",
        )
        return {"name": created.name, "status": new.stage.value, "changed": True}
    changed = new.stage != cur.stage if cur else True
    ops._save(doc, new.stage.value, {**p, **ops._job_payload(new)})
    return {"name": name, "status": new.stage.value, "changed": changed}
