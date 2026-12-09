"""Hồi quy cho ba lỗi do agent mutation phát hiện: số lớn, manifest sai mã hoá, percentile ở biên."""

from __future__ import annotations

from decimal import Context, Decimal, localcontext

import pytest
from vita_erp.vita_core.metrics import percentile
from vita_erp.vita_core.money import largest_remainder
from vita_erp.www._entry import ManifestError, load_manifest


def test_largest_remainder_keeps_digits_beyond_28_significant() -> None:
    total = Decimal("1234567890123456789012345678901234.56")
    parts = largest_remainder(total, [Decimal(1), Decimal(1), Decimal(1)], 2)
    with localcontext(
        Context(prec=60)
    ):  # sum() mặc định làm tròn theo 28 chữ số, nên cộng ở context rộng
        exact = sum(parts, Decimal(0))
        same = exact == total
    assert same
    assert all(len(p.as_tuple().digits) >= 30 for p in parts)


@pytest.mark.parametrize(
    ("pct", "n", "expected_rank"), [(56, 25, 14), (50, 4, 2), (100, 7, 7), (0, 5, 1)]
)
def test_percentile_integer_rank_at_boundaries(pct: float, n: int, expected_rank: int) -> None:
    values = [float(i) for i in range(1, n + 1)]
    assert percentile(values, pct) == float(expected_rank)


def test_load_manifest_rejects_non_utf8(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "manifest.json").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)
