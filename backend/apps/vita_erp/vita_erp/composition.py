"""Composition root: nơi DUY NHẤT nối các module với nhau qua Port (module không import chéo).

Import frappe/services để trễ (trong hàm) để file này vẫn import được khi chạy test thuần.
"""

from __future__ import annotations

from vita_erp.vita_core.contracts import ApprovalPort, Ports


def _approval() -> ApprovalPort:
    from vita_erp.modules.approvals.services.approval_service import approval_port

    return approval_port()


def build_ports(requested: dict[str, bool]) -> Ports:
    ports = Ports(requested)
    ports.register_approval(_approval)
    return ports
