"""Port của mod_inventory_ops: tồn kho/FEFO và gửi chủ hàng. KHÔNG import module `inventory`.

Composition root gọi `set_stock_port(factory)` để nối module tồn kho thật; mặc định là null-object
(không có tồn, mọi lệnh ghi bị từ chối bằng ERR_STOCK_PORT_UNAVAILABLE).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Protocol

from .domain.common import Key, Stock
from .domain.errors import StockPortUnavailableError
from .domain.job import RemoteResult


class StockPort(Protocol):
    def snapshot(self, warehouses: list[str], items: list[str]) -> dict[Key, Decimal]:
        """Tồn hiện tại theo (kho, mặt hàng, lô); kho đường (transit) cũng được lưu ở đây."""
        ...

    def expiries(self, items: list[str]) -> dict[tuple[str, str], date]:
        """Hạn dùng theo (mặt hàng, lô); lô không hạn không có khoá."""
        ...

    def post_movements(self, deltas: dict[Key, Decimal], *, ref: str, idempotency_key: str) -> None:
        """Ghi sổ các chênh lệch (dương = nhập, âm = xuất) trong MỘT giao dịch; idempotent."""
        ...


class RemoteShipPort(Protocol):
    def ship(self, job_id: str, *, idempotency_key: str) -> RemoteResult: ...


class NullStockPort:
    def snapshot(self, warehouses: list[str], items: list[str]) -> dict[Key, Decimal]:
        return {}

    def expiries(self, items: list[str]) -> dict[tuple[str, str], date]:
        return {}

    def post_movements(self, deltas: dict[Key, Decimal], *, ref: str, idempotency_key: str) -> None:
        raise StockPortUnavailableError("module tồn kho chưa nối hoặc đang tắt")


class NullRemoteShipPort:
    def ship(self, job_id: str, *, idempotency_key: str) -> RemoteResult:
        return RemoteResult.BUSINESS


class InMemoryStockPort:
    """Bản nhớ trong cho test/dev offline; idempotent theo `idempotency_key`."""

    def __init__(
        self, stock: Stock | None = None, expiries: dict[tuple[str, str], date] | None = None
    ) -> None:
        self.stock: dict[Key, Decimal] = dict(stock or {})
        self._exp: dict[tuple[str, str], date] = dict(expiries or {})
        self._seen: set[str] = set()

    def snapshot(self, warehouses: list[str], items: list[str]) -> dict[Key, Decimal]:
        return {
            k: q
            for k, q in self.stock.items()
            if k[0] in warehouses and (not items or k[1] in items)
        }

    def expiries(self, items: list[str]) -> dict[tuple[str, str], date]:
        return {k: v for k, v in self._exp.items() if not items or k[0] in items}

    def post_movements(self, deltas: dict[Key, Decimal], *, ref: str, idempotency_key: str) -> None:
        if idempotency_key in self._seen:
            return
        trial = dict(self.stock)
        for k, d in deltas.items():
            nv = trial.get(k, Decimal(0)) + d
            if nv < 0:
                raise StockPortUnavailableError(f"tồn âm tại {k}")
            trial[k] = nv
        self.stock = {k: v for k, v in trial.items() if v != 0}
        self._seen.add(idempotency_key)


DEFAULT_STOCK_FACTORY = "vita_erp.composition_inventory_ops:build_stock_port"


def _default_stock_port() -> StockPort:
    """Mặc định nạp adapter Frappe ở composition root bằng importlib (module không import trực tiếp)."""
    try:
        mod, _, fn = DEFAULT_STOCK_FACTORY.partition(":")
        port: StockPort = getattr(importlib.import_module(mod), fn)()
        return port
    except ImportError:
        return NullStockPort()


_stock_factory: Callable[[], StockPort] = _default_stock_port
_remote_factory: Callable[[], RemoteShipPort] = NullRemoteShipPort


def set_stock_port(factory: Callable[[], StockPort]) -> None:
    global _stock_factory
    _stock_factory = factory


def set_remote_port(factory: Callable[[], RemoteShipPort]) -> None:
    global _remote_factory
    _remote_factory = factory


def stock_port() -> StockPort:
    return _stock_factory()


def remote_port() -> RemoteShipPort:
    return _remote_factory()


def diff_movements(before: Stock, after: Stock) -> dict[Key, Decimal]:
    """Chênh lệch sổ để ghi qua port (bỏ khoá không đổi)."""
    keys = set(before) | set(after)
    out = {k: after.get(k, Decimal(0)) - before.get(k, Decimal(0)) for k in keys}
    return {k: v for k, v in out.items() if v != 0}
