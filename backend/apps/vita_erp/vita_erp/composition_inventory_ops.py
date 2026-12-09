"""Adapter Frappe ORM cho `StockPort` của `inventory_ops` — thuộc composition root.

`inventory_ops` không import module tồn kho; file này (ngoài `modules/`) đọc Stock Ledger Entry +
Batch thật. `modules.inventory_ops.ports.stock_port()` nạp mặc định qua importlib theo
`DEFAULT_FACTORY` khi composition root chưa gọi `set_stock_port`. `frappe` chỉ import trễ trong
phương thức nên file vẫn import được khi chạy test thuần.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

DEFAULT_FACTORY = "vita_erp.composition_inventory_ops:build_stock_port"
VOUCHER_TYPE = "Vita Inventory Op"


def _d(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _frappe() -> Any:
    from vita_erp.modules.inventory_ops.domain.errors import StockPortUnavailableError

    try:
        import frappe  # type: ignore[import-not-found]
    except ImportError as e:  # môi trường không có Frappe
        raise StockPortUnavailableError("Frappe không khả dụng") from e
    return frappe


class FrappeStockPort:
    """StockPort trên Stock Ledger Entry + Batch (khoá = kho, mặt hàng, lô); kho đường cũng ở đây."""

    def snapshot(
        self, warehouses: list[str], items: list[str]
    ) -> dict[tuple[str, str, str], Decimal]:
        frappe = _frappe()
        filters: dict[str, Any] = {"warehouse": ["in", warehouses], "is_cancelled": 0}
        if items:
            filters["item_code"] = ["in", items]
        out: dict[tuple[str, str, str], Decimal] = {}
        rows = frappe.get_all(
            "Stock Ledger Entry",
            filters=filters,
            fields=["warehouse", "item_code", "batch_no", "actual_qty"],
            limit_page_length=100000,
        )
        for r in rows:
            k = (r.warehouse, r.item_code, r.batch_no or "")
            out[k] = out.get(k, Decimal(0)) + Decimal(str(r.actual_qty))
        return {k: v for k, v in out.items() if v != 0}

    def expiries(self, items: list[str]) -> dict[tuple[str, str], date]:
        frappe = _frappe()
        rows = frappe.get_all(
            "Batch",
            filters={"item": ["in", items]} if items else {},
            fields=["item", "batch_id", "expiry_date"],
            limit_page_length=100000,
        )
        return {(r.item, r.batch_id): _d(r.expiry_date) for r in rows if r.expiry_date}

    def post_movements(
        self, deltas: dict[tuple[str, str, str], Decimal], *, ref: str, idempotency_key: str
    ) -> None:
        from vita_erp.modules.inventory_ops.domain.errors import StockPortUnavailableError

        frappe = _frappe()
        if frappe.db.exists("Stock Ledger Entry", {"voucher_no": idempotency_key}):
            return  # idempotent
        cur = self.snapshot(sorted({k[0] for k in deltas}), [])
        for k, d in deltas.items():
            if cur.get(k, Decimal(0)) + d < 0:
                raise StockPortUnavailableError(f"tồn âm tại {k}")
        for (wh, item, lot), d in deltas.items():
            frappe.get_doc(
                {
                    "doctype": "Stock Ledger Entry",
                    "item_code": item,
                    "warehouse": wh,
                    "batch_no": lot,
                    "actual_qty": float(d),  # cột Float của ERPNext; số học vẫn bằng Decimal
                    "is_cancelled": 0,
                    "posting_date": date.today(),
                    "voucher_type": VOUCHER_TYPE,
                    "voucher_no": idempotency_key,
                    "docstatus": 1,
                }
            ).insert(ignore_permissions=True)  # quyền đã kiểm ở check() của service


def build_stock_port() -> Any:
    return FrappeStockPort()
