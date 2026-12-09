"""Kiểu dùng chung: khoá tồn, số lượng Decimal, helper bất biến tồn không âm."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from vita_erp.vita_core.invariants import assert_invariant

from .errors import InvalidQuantityError, NegativeStockError

# (kho, mặt hàng, lô). Hàng không quản lý lô dùng lô rỗng "".
Key = tuple[str, str, str]
Stock = Mapping[Key, Decimal]

ZERO = Decimal(0)
NO_EXPIRY_SORT = date.max


def to_qty(value: Any, *, allow_zero: bool = False, name: str = "qty") -> Decimal:
    """Chuyển về Decimal hữu hạn; cấm float (mất chính xác). Mặc định bắt buộc > 0."""
    if isinstance(value, float) or isinstance(value, bool):
        raise InvalidQuantityError(f"{name}: float/bool không hợp lệ")
    try:
        d = Decimal(str(value).strip()) if not isinstance(value, Decimal) else value
    except InvalidOperation as e:
        raise InvalidQuantityError(f"{name}: không phải số") from e
    if not d.is_finite():
        raise InvalidQuantityError(f"{name}: không hữu hạn")
    if d < 0 or (d == 0 and not allow_zero):
        raise InvalidQuantityError(f"{name}: phải {'>= 0' if allow_zero else '> 0'}")
    return d


def total_qty(stock: Stock, *, item: str | None = None) -> Decimal:
    return sum((q for (_, i, _), q in stock.items() if item is None or i == item), ZERO)


def assert_stock_valid(stock: Stock, name: str) -> None:
    """Bất biến: không dòng tồn nào âm."""
    assert_invariant(all(q >= 0 for q in stock.values()), f"{name}.non_negative")


def move(stock: Stock, key: Key, delta: Decimal) -> dict[Key, Decimal]:
    """Trả sổ mới sau khi cộng `delta` vào `key`; ném NegativeStockError nếu thành âm."""
    cur = stock.get(key, ZERO)
    new = cur + delta
    if new < 0:
        raise NegativeStockError(f"tồn âm tại {key}: {cur} {delta}")
    out = dict(stock)
    if new == 0:
        out.pop(key, None)
    else:
        out[key] = new
    return out
