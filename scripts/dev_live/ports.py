"""Adapter dev-live cho StockPort của inventory_ops (hrm_comp đã có adapter thật ở vita_erp.composition_hrm_comp)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .shim import frappe


def _d(v: Any) -> date:
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


class DevStockPort:
    """StockPort của inventory_ops trên Stock Ledger Entry + Batch (khoá = kho, mặt hàng, lô)."""

    def snapshot(self, warehouses: list[str], items: list[str]) -> dict[tuple[str, str, str], Any]:
        from decimal import Decimal  # noqa: PLC0415

        filters: dict[str, Any] = {"warehouse": ["in", warehouses], "is_cancelled": 0}
        if items:
            filters["item_code"] = ["in", items]
        out: dict[tuple[str, str, str], Any] = {}
        for r in frappe.get_all("Stock Ledger Entry", filters=filters, fields=["warehouse", "item_code", "batch_no", "actual_qty"], limit_page_length=100000):
            k = (r.warehouse, r.item_code, r.batch_no or "")
            out[k] = out.get(k, Decimal(0)) + Decimal(str(r.actual_qty))
        return {k: v for k, v in out.items() if v != 0}

    def expiries(self, items: list[str]) -> dict[tuple[str, str], date]:
        rows = frappe.get_all("Batch", filters={"item": ["in", items]} if items else {}, fields=["item", "batch_id", "expiry_date"])
        return {(r.item, r.batch_id): _d(r.expiry_date) for r in rows if r.expiry_date}

    def post_movements(self, deltas: dict[tuple[str, str, str], Any], *, ref: str, idempotency_key: str) -> None:
        from vita_erp.modules.inventory_ops.domain.errors import StockPortUnavailableError  # noqa: PLC0415

        if frappe.db.exists("Stock Ledger Entry", {"voucher_no": idempotency_key}):
            return
        cur = self.snapshot(sorted({k[0] for k in deltas}), [])
        for k, d in deltas.items():
            if cur.get(k, 0) + d < 0:
                raise StockPortUnavailableError(f"tồn âm tại {k}")
        for (wh, item, lot), d in deltas.items():
            frappe.get_doc({"doctype": "Stock Ledger Entry", "item_code": item, "warehouse": wh, "batch_no": lot, "actual_qty": float(d),
                            "is_cancelled": 0, "posting_date": date.today(), "voucher_type": "Vita Inventory Op", "voucher_no": idempotency_key,
                            "docstatus": 1}).insert(ignore_permissions=True)


def install_stock_port() -> None:
    from vita_erp.modules.inventory_ops import ports as ops_ports  # noqa: PLC0415

    ops_ports.set_stock_port(DevStockPort)
