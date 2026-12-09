from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from vita_erp.modules.tender_kanban.domain import kanban as kb
from vita_erp.modules.tender_kanban.domain import package as pk
from vita_erp.modules.tender_moq.domain import tower as tw
from vita_erp.modules.tender_moq.domain.contract_quota import apply_annex, quota_breakdown
from vita_erp.modules.tender_moq.domain.shelf_life_fefo import Batch, Requirement, explain_batch
from vita_erp.vita_core.errors import InvalidArgumentError

D = Decimal


def test_clean_fields_create_requires_name_and_customer() -> None:
    with pytest.raises(InvalidArgumentError):
        pk.clean_fields({"tender_name": "A"}, creating=True)
    out = pk.clean_fields(
        {
            "tender_name": " Gói 1 ",
            "customer": "BV A",
            "bid_value": "1000",
            "bid_close": "2026-12-31",
        },
        creating=True,
    )
    assert out["tender_name"] == "Gói 1" and out["bid_value"] == D(1000)
    assert out["bid_close"] == date(2026, 12, 31)


def test_clean_fields_rejects_unknown_and_guarantee_over_value() -> None:
    with pytest.raises(InvalidArgumentError):
        pk.clean_fields({"status": "X"}, creating=False)
    with pytest.raises(InvalidArgumentError):
        pk.clean_fields({"bid_value": "100", "guarantee_amount": "200"}, creating=False)


def test_watchers_dedupe_exclude_and_cap() -> None:
    assert pk.clean_watchers(["a", "b", "a", " ", "c"], exclude=["b"]) == ["a", "c"]
    with pytest.raises(InvalidArgumentError):
        pk.clean_watchers([f"u{i}" for i in range(pk.MAX_WATCHERS + 1)])


def test_clean_tasks_limits() -> None:
    row = {"title": "x", "assignee": "a", "due_date": "2026-12-20"}
    assert pk.clean_tasks([row])[0].due_date
    with pytest.raises(InvalidArgumentError):
        pk.clean_tasks([])
    with pytest.raises(InvalidArgumentError):
        pk.clean_tasks([{"title": "t"}] * (pk.MAX_TASKS + 1))
    with pytest.raises(InvalidArgumentError):
        pk.clean_tasks([{"title": " "}])


def test_template_tasks_not_empty() -> None:
    rows = pk.template_tasks(kb.S_INVITE, "", date(2026, 12, 9))
    assert rows and all(r["title"] and r["due_date"] for r in rows)


def test_annex_extends_and_blocks_cut_below_called() -> None:
    assert apply_annex(D(100), D(0), D(5), D(50), D(20)) == D(20)
    with pytest.raises(Exception, match="below already called"):
        apply_annex(D(100), D(0), D(0), D(90), D(-50))
    with pytest.raises(ValueError):
        apply_annex(D(100), D(0), D(0), D(0), D(0))


def test_quota_breakdown_and_tone() -> None:
    q = quota_breakdown(D(100), D(0), D(10), D(105))
    assert q["max_allowed"] == D(110) and q["remaining_max"] == D(5)
    assert q["tolerance_used"] == D(5)
    assert tw.usage_tone(D(79)) == "success"
    assert tw.usage_tone(D(80)) == "warning"
    assert tw.usage_tone(D(95)) == "danger"


def test_progress_pct() -> None:
    assert tw.progress_pct(D(50), D(200)) == D("25.0")
    assert tw.progress_pct(D(500), D(200)) == D(100)
    assert tw.progress_pct(D(0), D(0)) == D(0)


def _ln(t: str, s: str, q: int, v: int) -> tw.PoolLineVal:
    return tw.PoolLineVal("p", t, s, D(q), D(v), D(0), D(0))


def test_pool_totals_only_committed_and_withdrawn() -> None:
    lines = [
        _ln("INTERNAL_DEMAND", "PROPOSED", 10, 100),
        _ln("EXTERNAL_PARTNER", "PROPOSED", 20, 200),
        _ln("EXTERNAL_PARTNER", "CONFIRMED", 30, 300),
        _ln("INTERNAL_DEMAND", "WITHDRAWN", 40, 400),
    ]
    assert tw.pool_totals(lines, only_committed=True) == {"qty": D(40), "value": D(400)}
    assert tw.pool_totals(lines, only_committed=False)["qty"] == D(60)
    assert tw.proactive_qty([_ln("INTERNAL_PROACTIVE", "PROPOSED", 7, 0)]) == D(7)


def test_ledger_totals_sum() -> None:
    e = [{"a": "34", "b": "33"}, {"a": "1", "b": "2"}]
    assert tw.ledger_totals(e, ["a", "b"]) == {"a": D(35), "b": D(35)}


def test_explain_batch_reasons() -> None:
    req = Requirement(delivery_date=date(2026, 12, 1), min_months=D(6))
    b = Batch("L1", date(2027, 1, 1), date(2025, 1, 1), D(10), "VERIFIED", "MISSING", "")
    ex = explain_batch(b, req, D(0))
    assert not ex.eligible
    assert {"EXPIRY_BELOW_MONTHS", "MISSING_CQ", "MISSING_REG_NO"} <= set(ex.reasons)
    ok = Batch("L2", date(2028, 1, 1), date(2026, 1, 1), D(10), "VERIFIED", "VERIFIED", "R1")
    assert explain_batch(ok, req, D(10)).eligible
