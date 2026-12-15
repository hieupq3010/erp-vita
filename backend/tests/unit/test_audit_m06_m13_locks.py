"""Vá M-06..M-09, M-13 (modules hrm/purchase/tender_moq/projects/contracts): khoá hàng, cờ module, Decimal."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

LINES = '[{"item": "A", "qty": "10", "unit_price": "1"}]'


# ---------------- M-07 purchase: mọi chuyển trạng thái khoá hàng ----------------


def test_purchase_transitions_lock_row(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from vita_erp.modules.purchase.services import request_service as s

    class _Appr:
        def request(self, *_a: Any) -> Any:
            raise AssertionError("không cần duyệt")

        def cancel_open_requests(self, *_a: Any) -> int:
            return 0

    class _Ports:
        approval = _Appr()

    monkeypatch.setattr(s, "get_ports", lambda: _Ports())
    fake_frappe.put(
        "Vita Purchase Request",
        "PR-1",
        status="Approved",
        lines_json=LINES,
        received_qty="0",
        total="1",
    )
    s.create_po("PR-1")
    s.mark_received("PR-1", "4")
    s.mark_received("PR-1", "6")
    reads = [r for r in fake_frappe.reads if r[0] == "Vita Purchase Request"]
    assert reads and all(r[2] for r in reads)  # mọi get_doc đều for_update=True


def test_purchase_submit_finalize_reopen_lock(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.purchase.services import request_service as s

    fake_frappe.put("Vita Purchase Request", "PR-2", status="Draft", lines_json=LINES, total="1")
    monkeypatch.setattr(s, "_threshold", lambda: Decimal("5000000"))
    s.submit("PR-2", "u@x")
    reads = [r for r in fake_frappe.reads if r[0] == "Vita Purchase Request"]
    assert reads and all(r[2] for r in reads)


# ---------------- M-09 scheduler tôn trọng cờ module ----------------


def test_contract_scheduler_skips_when_module_off(fake_frappe: Any) -> None:
    from vita_erp.modules.contracts.services import contract_service as svc

    fake_frappe.put("Vita Module Config", "c1", module_id="mod_contracts", enabled=0)
    fake_frappe.put("Vita Contract", "C-2", status="Active", end_date="2020-01-01")
    fake_frappe.cache().data.clear()
    assert svc.expire_due_contracts() == 0
    assert fake_frappe.row("Vita Contract", "C-2")["status"] == "Active"
    fake_frappe.put("Vita Module Config", "c1", module_id="mod_contracts", enabled=1)
    fake_frappe.cache().data.clear()
    assert svc.expire_due_contracts() == 1


def test_projects_schedulers_skip_when_module_off(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.projects.services import task_service as ts
    from vita_erp.vita_core import registry

    monkeypatch.setattr(registry, "effective_state", lambda _req: {"mod_projects": False})
    assert ts.run_recurring()["skipped"] == "module_disabled"
    assert ts.send_daily_digest()["skipped"] == "module_disabled"
    monkeypatch.setattr(registry, "effective_state", lambda _req: {"mod_projects": True})
    assert "skipped" not in ts.run_recurring()
    assert "skipped" not in ts.send_daily_digest()


# ---------------- M-08 tender_moq: khoá call_off, paid_amount Decimal ----------------


def test_record_delivery_locks_call_off_and_blocks_overrun(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.tender_moq.services import common as c
    from vita_erp.modules.tender_moq.services import contract_service as cs

    fake_frappe.put(c.CALL_OFF, "CO-1", tender="T-1", qty=10)
    fake_frappe.put(c.TENDER_DELIVERY, "D-0", call_off="CO-1", qty=7)
    monkeypatch.setattr(cs, "_get", lambda _n: type("T", (), {"department": "", "branch": ""})())
    monkeypatch.setattr(cs, "check", lambda *_a, **_k: None)
    monkeypatch.setattr(c, "rec_of", lambda _t: None)
    with pytest.raises(Exception, match="vượt"):
        cs.record_delivery("T-1", "CO-1", 4, 100)
    assert (c.CALL_OFF, "CO-1", True) in fake_frappe.reads


def test_to_dec_float_has_no_binary_noise() -> None:
    from vita_erp.modules.hrm.services.logic import to_dec as hrm_dec
    from vita_erp.modules.tender_moq.services.logic import to_dec as tm_dec

    for fn in (hrm_dec, tm_dec):
        assert fn(0.1) + fn(0.2) == Decimal("0.3")
        assert fn(None) == 0 and fn("") == 0 and fn("1.25") == Decimal("1.25")
        assert fn(1500000.0) == Decimal("1500000.0")
        assert fn(Decimal("2.5")) == Decimal("2.5")


def test_paid_amount_accumulates_without_drift(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.tender_moq.services import common as c
    from vita_erp.modules.tender_moq.services import contract_service as cs

    fake_frappe.put(c.TENDER_DELIVERY, "D-1", tender="T-1", amount=1, paid_amount=0.1)
    monkeypatch.setattr(cs, "_get", lambda _n: object())
    monkeypatch.setattr(cs, "check", lambda *_a, **_k: None)
    monkeypatch.setattr(c, "rec_of", lambda _t: None)
    out = cs.record_payment("D-1", "0.2")
    assert fake_frappe.row(c.TENDER_DELIVERY, "D-1")["paid_amount"] == 0.3
    assert out["outstanding"] in ("0.7", "0.700000")


# ---------------- M-06 hrm leave ----------------


def test_balance_row_recovers_from_duplicate_insert(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.hrm.services import leave_service as ls

    class Dup(Exception):
        pass

    fake_frappe.DuplicateEntryError = Dup  # type: ignore[attr-defined]
    calls = {"n": 0}
    real = fake_frappe.db.get_value

    def gv(doctype: str, filters: Any, *a: Any, **k: Any) -> Any:
        if doctype == ls.BALANCE_DT and isinstance(filters, dict):
            calls["n"] += 1
            if calls["n"] == 1:
                return None  # lần đọc đầu: chưa có
            return "LB-1"  # sau lần chèn trùng: đối thủ đã tạo
        return real(doctype, filters, *a, **k)

    fake_frappe.put(ls.BALANCE_DT, "LB-1", employee="E1", year=2026)
    monkeypatch.setattr(fake_frappe.db, "get_value", gv)

    def boom(self: Any, **_k: Any) -> None:
        raise Dup()

    monkeypatch.setattr(type(fake_frappe.get_doc({"doctype": ls.BALANCE_DT})), "insert", boom)
    row = ls.balance_row("E1", 2026, lock=True, create=True)
    assert row.name == "LB-1"


def test_request_leave_locks_employee_before_overlap(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.hrm.services import leave_service as ls

    order: list[str] = []
    emp = type("E", (), {"name": "E1", "department": "", "branch": "", "designation": ""})()
    monkeypatch.setattr(ls, "current_employee", lambda: emp)
    monkeypatch.setattr(ls, "check", lambda *_a, **_k: None)
    monkeypatch.setattr(ls, "own_record", lambda _e: None)

    def gv(doctype: str, filters: Any, field: str = "name", **kw: Any) -> Any:
        if doctype == "Employee" and kw.get("for_update"):
            order.append("lock")
        return None

    def ga(*_a: Any, **_k: Any) -> Any:
        order.append("overlap")
        return ["REQ-9"]  # trùng -> dừng sớm

    monkeypatch.setattr(fake_frappe.db, "get_value", gv)
    monkeypatch.setattr(fake_frappe, "get_all", ga)
    with pytest.raises(ValueError, match="overlaps"):
        ls.request_leave("Annual", "2026-12-14", "2026-12-14")
    assert order[:2] == ["lock", "overlap"]
