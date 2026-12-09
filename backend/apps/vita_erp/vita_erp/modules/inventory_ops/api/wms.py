"""Endpoint màn Kho (việc kho, xuất/nhận theo phiếu, cảnh báo, soạn gộp, chuyến, bàn giao tiền).

Mỏng: `module_guard` -> `map_errors` -> dịch vụ (dịch vụ tự `check` quyền). Ghi dùng POST.
"""

# ruff: noqa: E501
from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import wms_service as svc

M = "mod_inventory_ops"


def _j(v: Any, default: Any = None) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else default
    return default if v is None else v


def _b(v: Any) -> bool:
    return bool(int(v)) if not isinstance(v, bool) else v


# ---- Việc kho -------------------------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_jobs(owner: str = "", ship_method: str = "") -> dict[str, Any]:
    return svc.list_jobs(owner, ship_method)


@frappe.whitelist()
@module_guard(M)
@map_errors
def job_detail(name: str) -> dict[str, Any]:
    return svc.job_detail(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_wms_job(job_id: str, warehouse: str, lines: Any, owner: str = "", ship_method: str = "Tự giao", remote_owner: Any = 0, recipient: str = "", phone: str = "", address: str = "", cod_amount: Any = 0, order_ref: str = "") -> dict[str, Any]:  # fmt: skip
    return svc.create_wms_job(job_id, warehouse, _j(lines, []), owner, ship_method, _b(remote_owner), recipient, phone, address, cod_amount, order_ref)  # fmt: skip


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def set_shipping(
    name: str, carrier: str = "", tracking: str = "", fee: Any = 0, fee_payer: str = ""
) -> dict[str, Any]:
    return svc.set_shipping(name, carrier, tracking, fee, fee_payer)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def finish_job(name: str, action: str, args: Any = None) -> dict[str, Any]:
    return svc.finish_job(name, action, _j(args, {}))


# ---- Xuất / nhận ----------------------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def issue_queue(warehouse: str = "") -> list[dict[str, Any]]:
    return svc.issue_queue(warehouse)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_issue_lines(warehouse: str, lines: Any) -> dict[str, Any]:
    return svc.simulate_issue_lines(warehouse, _j(lines, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_issue_lines(warehouse: str, lines: Any, request_id: str, job: str = "") -> dict[str, Any]:
    return svc.post_issue_lines(warehouse, _j(lines, []), request_id, job)


@frappe.whitelist()
@module_guard(M)
@map_errors
def inbound_list(warehouse: str = "") -> list[dict[str, Any]]:
    return svc.inbound_list(warehouse)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_inbound(supplier: str, po: str, warehouse: str, lines: Any) -> dict[str, Any]:
    return svc.create_inbound(supplier, po, warehouse, _j(lines, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def check_serials(name: str, item: str, scanned: Any) -> dict[str, Any]:
    return svc.check_serials(name, item, _j(scanned, []))


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_inbound(name: str, lines: Any) -> dict[str, Any]:
    return svc.simulate_inbound(name, _j(lines, []))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receive_inbound(name: str, lines: Any, request_id: str) -> dict[str, Any]:
    return svc.receive_inbound(name, _j(lines, []), request_id)


# ---- Cảnh báo / tồn theo chủ hàng -------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def expiring_batches(warehouse: str = "", days: Any = 270) -> list[dict[str, object]]:
    return svc.expiring_batches(warehouse, int(days))


@frappe.whitelist()
@module_guard(M)
@map_errors
def below_reorder(warehouse: str = "") -> list[dict[str, str]]:
    return svc.below_reorder_items(warehouse)


@frappe.whitelist()
@module_guard(M)
@map_errors
def stock_by_owner(warehouse: str = "") -> list[dict[str, object]]:
    return svc.stock_by_owner(warehouse)


# ---- Soạn gộp -------------------------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def wave_candidates(warehouse: str) -> list[dict[str, Any]]:
    return svc.wave_candidates(warehouse)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_wave_jobs(warehouse: str, jobs: Any, allow_partial: Any = 1) -> dict[str, Any]:
    return svc.simulate_wave_from_jobs(warehouse, _j(jobs, []), _b(allow_partial))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_wave_jobs(warehouse: str, jobs: Any, allow_partial: Any = 1) -> dict[str, Any]:
    return svc.create_wave_from_jobs(warehouse, _j(jobs, []), _b(allow_partial))


@frappe.whitelist()
@module_guard(M)
@map_errors
def wave_detail(name: str) -> dict[str, Any]:
    return svc.wave_detail(name)


@frappe.whitelist()
@module_guard(M)
@map_errors
def list_waves() -> list[dict[str, Any]]:
    return svc.list_waves()


# ---- Chuyến tự giao ---------------------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def list_trips() -> list[dict[str, Any]]:
    return svc.list_trips()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_trip(driver: str, plate: str = "") -> dict[str, Any]:
    return svc.create_trip(driver, plate)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def trip_add_job(trip: str, job: str) -> dict[str, Any]:
    return svc.trip_add_job(trip, job)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def trip_remove_job(trip: str, job: str) -> dict[str, Any]:
    return svc.trip_remove_job(trip, job)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def trip_move_job(trip: str, job: str, index: Any) -> dict[str, Any]:
    return svc.trip_move_job(trip, job, int(index))


# ---- Bàn giao tiền ----------------------------------------------------------------------------
@frappe.whitelist()
@module_guard(M)
@map_errors
def cash_overview() -> dict[str, Any]:
    return svc.cash_overview()


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_handover(
    owner: str, amount: Any, receiver: str, note: str = "", photo: str = ""
) -> dict[str, Any]:
    return svc.create_handover(owner, amount, receiver, note, photo)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_handover(name: str, accept: Any = 1) -> dict[str, Any]:
    return svc.decide_handover(name, _b(accept))


# ---- Đồng bộ chủ hàng -------------------------------------------------------------------------
@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def apply_remote_sync(job_id: str, remote_stage: str) -> dict[str, Any]:
    return svc.apply_remote_sync(job_id, remote_stage)
