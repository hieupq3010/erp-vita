"""Tiền / số lượng dùng Decimal. Cấm float cho tài chính."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Context, Decimal

from .invariants import assert_invariant


def quantize(value: Decimal, places: int = 2) -> Decimal:
    if not isinstance(value, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise TypeError("money requires Decimal, never float")
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def largest_remainder(total: Decimal, weights: Sequence[Decimal], places: int = 2) -> list[Decimal]:
    """Chia `total` theo `weights` sao cho tổng phần chia == total tuyệt đối.

    Hoà phần dư: ưu tiên dòng có chỉ số nhỏ hơn (xác định, tái lập).
    """
    if not weights:
        raise ValueError("weights must not be empty")
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    weight_sum = sum(weights, Decimal(0))
    if weight_sum == 0:
        raise ValueError("sum of weights must be positive")
    if not total.is_finite():
        raise ValueError("total must be finite")
    sign = -1 if total < 0 else 1
    # precision đủ rộng cho mọi chữ số, để scaleb không làm tròn theo context mặc định
    digits = max([len(total.as_tuple().digits), *(len(w.as_tuple().digits) for w in weights)])
    wide = Context(prec=max(28, digits + abs(places) + 4))
    scaled = total.scaleb(places, context=wide)
    if scaled != scaled.to_integral_value():
        raise ValueError("total has more decimals than places")
    target = total.copy_abs()  # abs() sẽ làm tròn theo context mặc định (28 chữ số)
    # số nguyên thuần: không phụ thuộc precision của Decimal
    units = int(target.scaleb(places, context=wide))
    wi = [int(w.scaleb(places, context=wide)) for w in weights]
    wsum = sum(wi)
    base = [units * w // wsum for w in wi]
    rem = [units * w % wsum for w in wi]
    leftover_units = units - sum(base)
    assert_invariant(0 <= leftover_units <= len(weights), "largest_remainder.leftover_bounds")
    order = sorted(range(len(weights)), key=lambda i: (-rem[i], i))
    for i in order[:leftover_units]:
        base[i] += 1
    ctx = Context(prec=max(28, len(str(units)) + 4))
    result = [Decimal(x).scaleb(-places, context=ctx) for x in base]
    result = [x.copy_negate() if sign < 0 else x for x in result]
    assert_invariant(sum(base) == units, "largest_remainder.conservation")
    return result
