"""Cấu hình nghiệp vụ: thứ tự ưu tiên, JSON hỏng, ngưỡng lỗi, mặc định không bị sửa."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.vita_core import settings_defaults as sd

KEY = "vita_default_approval_levels"


def test_resolve_order_settings_then_conf_then_default() -> None:
    assert sd.resolve(KEY, '["A", "B"]', ["C"]) == ["A", "B"]
    assert sd.resolve(KEY, None, ["C"]) == ["C"]
    assert sd.resolve(KEY, "", ["C"]) == ["C"]
    assert sd.resolve(KEY, None, None) == ["Direct Manager", "Director"]


@pytest.mark.parametrize("bad", ["[not json", "{oops", '["unterminated'])
def test_invalid_json_falls_through(bad: str) -> None:
    assert sd.resolve(KEY, bad, ["C"]) == ["C"]
    assert sd.resolve(KEY, bad, None) == ["Direct Manager", "Director"]


def test_empty_values_are_skipped_but_false_is_kept() -> None:
    assert sd.resolve("vita_allow_ceo_post_approval", False, True) is False
    assert sd.resolve("vita_allow_ceo_post_approval", None, None) is False
    assert sd.resolve("vita_commission_rates", "{}", {}) == {}


def test_defaults_are_not_mutated() -> None:
    got = sd.resolve(KEY, None, None)
    got.append("X")
    assert sd.DEFAULTS[KEY] == ["Direct Manager", "Director"]
    rates = sd.resolve("vita_commission_rates", None, None)
    rates["seller"] = "1"
    assert sd.DEFAULTS["vita_commission_rates"] == {}


def test_purchase_threshold_default_is_five_million() -> None:
    assert sd.purchase_threshold("5000000") == Decimal("5000000")
    assert sd.purchase_threshold(None) == Decimal("5000000")


@pytest.mark.parametrize("bad", ["abc", "-1", "", "NaN", "Infinity", object()])
def test_purchase_threshold_bad_values_use_default(bad: object) -> None:
    assert sd.purchase_threshold(bad) == Decimal("5000000")


def test_purchase_threshold_zero_is_valid() -> None:
    assert sd.purchase_threshold("0") == Decimal(0)


@given(st.decimals(min_value=0, max_value=10**12, allow_nan=False, allow_infinity=False))
def test_purchase_threshold_roundtrip_non_negative(d: Decimal) -> None:
    out = sd.purchase_threshold(d)
    assert out == d
    assert out >= 0


@given(st.one_of(st.text(), st.integers(), st.none(), st.floats(allow_nan=True)))
def test_purchase_threshold_never_negative_or_raises(v: object) -> None:
    out = sd.purchase_threshold(v)
    assert out.is_finite()
    assert out >= 0


def test_as_levels() -> None:
    assert sd.as_levels(["A", "B"], KEY) == ["A", "B"]
    for bad in (None, [], [""], ["A", 1], "A", {"a": 1}):
        assert sd.as_levels(bad, KEY) == ["Direct Manager", "Director"]
    out = sd.as_levels(None, KEY)
    out.append("X")
    assert sd.DEFAULTS[KEY] == ["Direct Manager", "Director"]
