"""Endpoint Quy trình kho: guard module -> dịch vụ (service tự `check` quyền). Trả dict thuần."""

from __future__ import annotations

from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.frappe_api import map_errors, module_guard

from ..services import ops_service as svc

M = "mod_inventory_ops"


def _j(v: Any) -> Any:
    if isinstance(v, str):
        return frappe.parse_json(v) if v.strip() else None
    return v


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_receipt(warehouse: str, lines: Any) -> dict[str, Any]:
    return svc.simulate_receipt(warehouse, _j(lines))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_receipt(warehouse: str, lines: Any, request_id: str) -> dict[str, Any]:
    return svc.post_receipt(warehouse, _j(lines), request_id)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_issue(
    warehouse: str, item: str, qty: Any, designated_lot: str | None = None
) -> dict[str, Any]:
    return svc.simulate_issue(warehouse, item, qty, designated_lot)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_issue(
    warehouse: str, item: str, qty: Any, request_id: str, designated_lot: str | None = None
) -> dict[str, Any]:
    return svc.post_issue(warehouse, item, qty, request_id, designated_lot)


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_transfer(source: str, dest: str, lines: Any) -> dict[str, Any]:
    return svc.simulate_transfer(source, dest, _j(lines))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_transfer(source: str, dest: str, lines: Any) -> dict[str, Any]:
    return svc.create_transfer(source, dest, _j(lines))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def dispatch_transfer(name: str) -> dict[str, Any]:
    return svc.dispatch_transfer(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def receive_transfer(name: str, received: Any) -> dict[str, Any]:
    return svc.receive_transfer(name, _j(received))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def close_transfer(name: str, cancel: Any = 0) -> dict[str, Any]:
    return svc.close_transfer(name, bool(int(cancel)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_wave(warehouse: str, orders: Any, allow_partial: Any = 1) -> dict[str, Any]:
    return svc.simulate_wave(warehouse, _j(orders), bool(int(allow_partial)))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_wave(warehouse: str, orders: Any, allow_partial: Any = 1) -> dict[str, Any]:
    return svc.create_wave(warehouse, _j(orders), bool(int(allow_partial)))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def advance_wave(name: str, to: str) -> dict[str, Any]:
    return svc.advance_wave(name, to)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_stocktake(warehouse: str) -> dict[str, Any]:
    return svc.create_stocktake(warehouse)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def start_count(name: str) -> dict[str, Any]:
    return svc.start_count(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def submit_count(name: str, counted: Any) -> dict[str, Any]:
    return svc.submit_count(name, _j(counted))


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def decide_stocktake(name: str, approve: Any) -> dict[str, Any]:
    return svc.decide_stocktake(name, bool(int(approve)))


@frappe.whitelist()
@module_guard(M)
@map_errors
def simulate_stocktake_adjustment(name: str) -> dict[str, Any]:
    return svc.simulate_stocktake_adjustment(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def post_stocktake_adjustment(name: str) -> dict[str, Any]:
    return svc.post_stocktake_adjustment(name)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def create_job(
    job_id: str, ship_method: str, remote_owner: Any = 0, recipient: str = ""
) -> dict[str, Any]:
    return svc.create_job(job_id, ship_method, bool(int(remote_owner)), recipient)


@frappe.whitelist(methods=["POST"])
@module_guard(M)
@map_errors
def job_action(name: str, action: str, args: Any = None) -> dict[str, Any]:
    return svc.job_action(name, action, _j(args) or {})
