"""Nhập kho: kiểm tra dòng nhận hàng, đối chiếu serial, ghi sổ (thuần, Decimal)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vita_erp.vita_core.invariants import assert_invariant

from .common import Key, Stock, assert_stock_valid, move, total_qty
from .errors import ReceiptValidationError

TRACK_NONE = "none"
TRACK_LOT = "lot"
TRACK_SERIAL = "serial"


@dataclass(frozen=True)
class ReceiptLine:
    item: str
    qty: Decimal
    remaining: Decimal  # còn lại trên PO = qty đặt - đã nhận
    tracking: str = TRACK_NONE
    lot: str = ""
    expiry: date | None = None
    needs_expiry: bool = False
    serials: tuple[str, ...] = ()


@dataclass(frozen=True)
class SerialReconcile:
    missing: tuple[str, ...]  # có trong danh mục NCC, chưa nhận
    extra: tuple[str, ...]  # quét nhưng không có trong danh mục (chỉ khi có danh mục)
    duplicate: tuple[str, ...]


def validate_line(line: ReceiptLine, today: date) -> list[str]:
    """Danh sách mã lỗi của một dòng (rỗng = hợp lệ)."""
    errs: list[str] = []
    if line.qty <= 0:
        errs.append("QTY_NOT_POSITIVE")
    if line.qty > line.remaining:
        errs.append("QTY_OVER_REMAINING")
    if line.tracking == TRACK_LOT and not line.lot:
        errs.append("LOT_REQUIRED")
    if line.needs_expiry:
        if line.expiry is None:
            errs.append("EXPIRY_REQUIRED")
        elif line.expiry < today:
            errs.append("EXPIRY_PASSED")
    if line.tracking == TRACK_SERIAL:
        norm = [s.strip().casefold() for s in line.serials]
        if len(norm) != line.qty or len(set(norm)) != len(norm) or "" in norm:
            errs.append("SERIAL_MISMATCH")
    return errs


def reconcile_serials(scanned: list[str], catalog: list[str] | None) -> SerialReconcile:
    """Đối chiếu serial không phân biệt hoa/thường."""
    seen: set[str] = set()
    dup: list[str] = []
    dup_keys: set[str] = set()
    for s in scanned:
        k = s.strip().casefold()
        if k in seen and k not in dup_keys:
            dup.append(s.strip())
            dup_keys.add(k)
        seen.add(k)
    if not catalog:
        return SerialReconcile((), (), tuple(dup))
    cat = {c.strip().casefold(): c.strip() for c in catalog}
    missing = tuple(v for k, v in cat.items() if k not in seen)
    extra = tuple(sorted(k for k in seen if k not in cat))
    return SerialReconcile(missing, extra, tuple(dup))


def check_existing_lot(
    *, item: str, expiry: date | None, existing_item: str | None, existing_expiry: date | None
) -> list[str]:
    """Lô đã tồn tại: sai mặt hàng hoặc khác hạn dùng đều là lỗi."""
    if existing_item is None:
        return []
    errs: list[str] = []
    if existing_item != item:
        errs.append("LOT_OTHER_ITEM")
    if existing_expiry != expiry:
        errs.append("LOT_EXPIRY_DIFFERS")
    return errs


@dataclass(frozen=True)
class ReceiptPlan:
    stock: dict[Key, Decimal]
    errors: dict[int, list[str]]  # chỉ số dòng -> mã lỗi
    received_total: Decimal
    remaining_after: dict[int, Decimal]


def simulate_receipt(
    stock: Stock, warehouse: str, lines: list[ReceiptLine], today: date
) -> ReceiptPlan:
    """Không ghi DB: trả sổ mới (nếu mọi dòng hợp lệ) hoặc các lỗi theo dòng."""
    errors = {i: e for i, ln in enumerate(lines) if (e := validate_line(ln, today))}
    remaining = {i: ln.remaining - ln.qty for i, ln in enumerate(lines)}
    if errors:
        return ReceiptPlan(dict(stock), errors, Decimal(0), remaining)
    before = total_qty(stock)
    out = dict(stock)
    for ln in lines:
        out = move(out, (warehouse, ln.item, ln.lot), ln.qty)
    received = sum((ln.qty for ln in lines), Decimal(0))
    assert_invariant(total_qty(out) == before + received, "receipt.conservation")
    assert_stock_valid(out, "receipt")
    return ReceiptPlan(out, errors, received, remaining)


def post_receipt(
    stock: Stock, warehouse: str, lines: list[ReceiptLine], today: date
) -> dict[Key, Decimal]:
    plan = simulate_receipt(stock, warehouse, lines, today)
    if plan.errors:
        raise ReceiptValidationError(f"dòng lỗi: {plan.errors}")
    return plan.stock
