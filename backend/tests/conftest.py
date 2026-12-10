"""Fixture `fake_frappe`: nạp lớp services/api với `frappe` giả, rồi dọn để test khác không dính."""

from __future__ import annotations

import sys
from collections.abc import Iterator

import pytest
from unit import fake_frappe as ff

_FRAPPE_BOUND = (
    ".services.",
    ".api.",
    "vita_core.frappe_api",
    "vita_core.request_context",
    "vita_core.integration_api",
    "vita_core.integration_runtime",
)


def _purge() -> None:
    for name in [m for m in sys.modules if any(t in m + "." for t in _FRAPPE_BOUND)]:
        if not name.startswith("vita_erp"):
            continue
        sys.modules.pop(name, None)
        parent, _, child = name.rpartition(".")
        pkg = sys.modules.get(parent)
        if pkg is not None and hasattr(pkg, child):
            delattr(pkg, child)


@pytest.fixture
def fake_frappe() -> Iterator[ff.FakeFrappe]:
    previous = sys.modules.get("frappe")
    _purge()
    fake = ff.install()
    try:
        yield fake
    finally:
        _purge()
        if previous is None:
            sys.modules.pop("frappe", None)
        else:
            sys.modules["frappe"] = previous
