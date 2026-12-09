"""Smoke: lớp api/ nạp được với `frappe` giả và module tắt => 403 (không chạm DB)."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

CASES: list[tuple[str, str, tuple[Any, ...]]] = [
    ("vita_erp.modules.treasury.api.treasury", "book_summary", ("B1",)),
    ("vita_erp.modules.treasury.api.treasury", "payos_webhook", ()),
    ("vita_erp.modules.einvoice.api.einvoice", "issue", ("E1",)),
    ("vita_erp.modules.accounting_reports.api.reports", "run_report", ("cash_book", "C", "2026-01-01", "2026-01-31")),
]  # fmt: skip


@pytest.mark.parametrize(("module", "fn", "args"), CASES)
def test_disabled_module_is_403(
    fake_frappe: Any, module: str, fn: str, args: tuple[Any, ...]
) -> None:
    mod = importlib.import_module(module)
    with pytest.raises(Exception) as ei:
        getattr(mod, fn)(*args)
    assert (
        "ERR_MODULE_DISABLED" in str(ei.value)
        or fake_frappe.local.response.get("http_status_code") == 403
    )
