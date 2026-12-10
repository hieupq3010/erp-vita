"""Composition root: nơi DUY NHẤT nối các module với nhau qua Port (module không import chéo).

Import frappe/services để trễ (trong hàm) để file này vẫn import được khi chạy test thuần.
"""

from __future__ import annotations

from vita_erp.vita_core.contracts import (
    ApprovalPort,
    BusinessTripPort,
    Ports,
    StockReservationPort,
    TenderLinkPort,
    WorkHandoverPort,
    WorkItemPort,
)


def _approval() -> ApprovalPort:
    from vita_erp.modules.approvals.services.approval_service import approval_port

    return approval_port()


def _business_trip() -> BusinessTripPort:
    from vita_erp.modules.approvals.services.trip_service import business_trip_port

    return business_trip_port()


def _stock_reservation() -> StockReservationPort:
    from vita_erp.modules.inventory.services.reservation_port import stock_reservation_port

    return stock_reservation_port()


def _tender_link() -> TenderLinkPort:
    from vita_erp.composition_tender import tender_link_port

    return tender_link_port()


def _work_items() -> WorkItemPort:
    from vita_erp.composition_tender import work_item_port

    return work_item_port()


def _work_handover() -> WorkHandoverPort:
    from vita_erp.modules.projects.services.handover_service import work_handover_port

    return work_handover_port()


def build_ports(requested: dict[str, bool]) -> Ports:
    ports = Ports(requested)
    ports.register_approval(_approval)
    ports.register_business_trip(_business_trip)
    ports.register_stock_reservation(_stock_reservation)
    ports.register_tender_link(_tender_link)
    ports.register_work_items(_work_items)
    ports.register_work_handover(_work_handover)
    return ports
