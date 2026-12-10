"""Thử lại khối khi gặp errno 1020/1213: chỉ lớp ngoài cùng, tối đa 5 lần, rollback giữa các lần."""

from __future__ import annotations

import importlib
import sys
import types
from collections.abc import Iterator
from typing import Any

import pytest


class _Deadlock(Exception):
    pass


@pytest.fixture
def mod(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    fr = types.ModuleType("frappe")
    fr.QueryDeadlockError = _Deadlock  # type: ignore[attr-defined]
    fr.db = types.SimpleNamespace(rollbacks=0)  # type: ignore[attr-defined]
    fr.db.rollback = lambda: setattr(fr.db, "rollbacks", fr.db.rollbacks + 1)
    monkeypatch.setitem(sys.modules, "frappe", fr)
    m = importlib.import_module("vita_erp.vita_core.db_retry")
    m = importlib.reload(m)
    monkeypatch.setattr(m.time, "sleep", lambda _s: None)
    m._fr = fr  # type: ignore[attr-defined]
    yield m
    sys.modules.pop("vita_erp.vita_core.db_retry", None)  # không để lại bản gắn frappe giả


def test_retries_then_succeeds(mod: Any) -> None:
    calls = {"n": 0}

    @mod.retry_on_lock_conflict
    def fn() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise _Deadlock(1020)
        return "ok"

    assert fn() == "ok"
    assert calls["n"] == 3 and mod._fr.db.rollbacks == 2


def test_gives_up_after_five(mod: Any) -> None:
    calls = {"n": 0}

    @mod.retry_on_lock_conflict
    def fn() -> None:
        calls["n"] += 1
        raise _Deadlock(1213)

    with pytest.raises(_Deadlock):
        fn()
    assert calls["n"] == 5


def test_other_errors_not_retried_and_nested_passes_through(mod: Any) -> None:
    inner_calls = {"n": 0}

    @mod.retry_on_lock_conflict
    def inner() -> None:
        inner_calls["n"] += 1
        raise _Deadlock(1020)

    @mod.retry_on_lock_conflict
    def outer() -> None:
        inner()

    with pytest.raises(_Deadlock):
        outer()
    assert inner_calls["n"] == 5  # retry ở lớp ngoài, lớp trong không tự rollback
    assert mod._fr.db.rollbacks == 4

    @mod.retry_on_lock_conflict
    def bad() -> None:
        raise ValueError("x")

    with pytest.raises(ValueError):
        bad()


def test_backoff_range(mod: Any) -> None:
    for a in range(1, 6):
        assert 0.02 <= mod.backoff_seconds(a) <= 0.1
