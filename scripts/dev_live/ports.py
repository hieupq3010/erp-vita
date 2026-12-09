"""Adapter Port cho hrm_comp (bảng công): đọc bảng thật của hrm/approvals bằng ORM.

vita_erp chưa có adapter Frappe cho các Port này (chỉ null-object), nên dev-live gắn qua
`frappe.conf["vita_hrm_comp_ports"]`. Chỉ nạp dữ liệu; tính công vẫn do hrm_comp.domain.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from .shim import frappe


class DevAttendance:
    def checkins(self, employee: str, start: date, end: date) -> Mapping[date, Sequence[Any]]:
        from vita_erp.modules.hrm_comp.domain.timesheet import Checkin  # noqa: PLC0415

        rows = frappe.get_all(
            "Vita Checkin", filters={"employee": employee, "time": ["between", [start, datetime.combine(end, datetime.max.time())]]},
            fields=["time", "inside_geofence"], order_by="time asc", limit_page_length=100000,
        )
        out: dict[date, list[Any]] = {}
        for r in rows:
            t = r.time if isinstance(r.time, datetime) else datetime.fromisoformat(str(r.time))
            out.setdefault(t.date(), []).append(Checkin(t.hour * 60 + t.minute, not bool(r.inside_geofence)))
        return out

    def add_supplement(self, employee: str, at: datetime, reason: str, _added_by: str) -> None:
        frappe.get_doc({"doctype": "Vita Checkin", "employee": employee, "time": at, "inside_geofence": 1,
                        "geofence": f"Bổ sung: {reason}"[:140]}).insert(ignore_permissions=True)


class DevLeave:
    def paid_leave(self, employee: str, start: date, end: date) -> Mapping[date, Any]:
        from vita_erp.modules.hrm_comp.domain.timesheet import LeavePart  # noqa: PLC0415

        rows = frappe.get_all(
            "Vita Leave Request", filters={"employee": employee, "status": "Approved"},
            fields=["leave_type", "from_date", "to_date", "from_half", "to_half"],
        )
        out: dict[date, Any] = {}
        for r in rows:
            if "không lương" in (r.leave_type or "").lower():
                continue
            a, b = _d(r.from_date), _d(r.to_date)
            d = a
            while d <= b:
                if start <= d <= end:
                    out[d] = LeavePart.PM if (d == a and r.from_half) else LeavePart.AM if (d == b and r.to_half) else LeavePart.FULL
                d += timedelta(days=1)
        return out


class DevHolidays:
    def holidays(self, start: date, end: date) -> frozenset[date]:
        rows = frappe.get_all("Holiday", filters={"holiday_date": ["between", [start, end]]}, pluck="holiday_date")
        return frozenset(_d(x) for x in rows)


class DevExemption:
    def is_exempt(self, employee: str, on: date) -> bool:
        st = frappe.db.get_value("Employee", employee, "status")
        row = frappe.db.get_value("Vita Leave Balance", {"employee": employee, "year": on.year}, "exempt_from_checkin")
        return st == "Active" and bool(row)


def _d(v: Any) -> date:
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def build_ports() -> Any:
    from vita_erp.modules.approvals.services.trip_service import business_trip_port  # noqa: PLC0415
    from vita_erp.modules.hrm_comp.ports import PortSet  # noqa: PLC0415

    return PortSet(attendance=DevAttendance(), leave=DevLeave(), trips=business_trip_port(), holidays=DevHolidays(), exemption=DevExemption())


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
