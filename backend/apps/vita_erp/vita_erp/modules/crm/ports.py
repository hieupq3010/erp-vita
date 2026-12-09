# ruff: noqa: E501
"""Port của mod_crm sang module khác (đơn hàng/công nợ/ticket/hợp đồng/báo giá) + null-object.

mod_crm không import module khác. Composition root đăng ký factory thật bằng `register_*`; module đích
tắt hoặc chưa đăng ký -> trả null-object (dữ liệu rỗng, KHÔNG làm crash hồ sơ 360).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Protocol, cast

from vita_erp.vita_core.registry import effective_state

from .domain.c360 import ContractRow, CycleOrder, OrderRow, TicketRow


class OrdersPort(Protocol):
    def orders(self, customer: str) -> Sequence[OrderRow]: ...
    def order_bags(self, customer: str) -> Sequence[CycleOrder]:
        """Túi quy đổi theo conversion_factor UOM; SKU không có quy đổi bị bỏ (đã log ở nguồn)."""
        ...


class ReceivablePort(Protocol):
    def outstanding(self, customer: str) -> Decimal: ...


class TicketPort(Protocol):
    def tickets(self, customer: str) -> Sequence[TicketRow]: ...


class ContractsPort(Protocol):
    def contracts(self, customer: str) -> Sequence[ContractRow]: ...


class DownstreamDocsPort(Protocol):
    """Tạo Báo giá/Hợp đồng từ Deal; BẮT BUỘC idempotent theo `key` (gọi lại trả cùng tham chiếu)."""

    def create_quotation(self, key: str, customer: str, deal: str) -> str: ...
    def create_contract(self, key: str, customer: str, deal: str) -> str: ...


class NullOrders:
    def orders(self, customer: str) -> Sequence[OrderRow]:
        return ()

    def order_bags(self, customer: str) -> Sequence[CycleOrder]:
        return ()


class NullReceivable:
    def outstanding(self, customer: str) -> Decimal:
        return Decimal(0)


class NullTickets:
    def tickets(self, customer: str) -> Sequence[TicketRow]:
        return ()


class NullContracts:
    def contracts(self, customer: str) -> Sequence[ContractRow]:
        return ()


class NullDownstream:
    """Module đích tắt: không tạo gì, trả chuỗi rỗng (conversion vẫn xong phần Khách/Deal)."""

    def create_quotation(self, key: str, customer: str, deal: str) -> str:
        return ""

    def create_contract(self, key: str, customer: str, deal: str) -> str:
        return ""


# nguồn -> module cung cấp
SOURCE_MODULE: Mapping[str, str] = {
    "orders": "mod_sales",
    "receivable": "mod_accounting",
    "tickets": "mod_service",
    "contracts": "mod_contracts",
    "downstream": "mod_sales",
}

_FACTORIES: dict[str, Callable[[], object]] = {}


def register(source: str, factory: Callable[[], object]) -> None:
    if source not in SOURCE_MODULE:
        raise ValueError(f"unknown crm port source: {source}")
    _FACTORIES[source] = factory


def reset_registry() -> None:
    _FACTORIES.clear()


def _live(source: str, requested: Mapping[str, bool]) -> bool:
    mod = SOURCE_MODULE[source]
    on = effective_state(requested).get(mod, bool(requested.get(mod, False)))
    return on and source in _FACTORIES


def orders_port(requested: Mapping[str, bool]) -> OrdersPort:
    return cast(OrdersPort, _FACTORIES["orders"]()) if _live("orders", requested) else NullOrders()


def receivable_port(requested: Mapping[str, bool]) -> ReceivablePort:
    if _live("receivable", requested):
        return cast(ReceivablePort, _FACTORIES["receivable"]())
    return NullReceivable()


def tickets_port(requested: Mapping[str, bool]) -> TicketPort:
    return (
        cast(TicketPort, _FACTORIES["tickets"]()) if _live("tickets", requested) else NullTickets()
    )


def contracts_port(requested: Mapping[str, bool]) -> ContractsPort:
    if _live("contracts", requested):
        return cast(ContractsPort, _FACTORIES["contracts"]())
    return NullContracts()


def downstream_port(requested: Mapping[str, bool]) -> DownstreamDocsPort:
    if _live("downstream", requested):
        return cast(DownstreamDocsPort, _FACTORIES["downstream"]())
    return NullDownstream()


def available_sources(requested: Mapping[str, bool]) -> tuple[str, ...]:
    return tuple(s for s in ("orders", "receivable", "tickets", "contracts") if _live(s, requested))
