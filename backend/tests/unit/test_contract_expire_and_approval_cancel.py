"""Hết hạn hợp đồng thủ công + huỷ báo giá đóng phiếu duyệt đang mở (frappe giả, port giả)."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.approvals.domain import serialization as ser
from vita_erp.modules.contracts.domain import lifecycle as ct
from vita_erp.modules.sales.domain import quotation as q
from vita_erp.vita_core.contracts import ApprovalOutcome, DirectApproval

TODAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 9, 9, 0)

# ---------------- contracts: quyết định thuần ----------------


def test_plan_expiry_scheduler_needs_past_end_date() -> None:
    assert ct.plan_expiry(ct.ACTIVE, date(2026, 12, 8), TODAY) is True
    assert ct.plan_expiry(ct.ACTIVE, TODAY, TODAY) is False  # trọn ngày kết thúc
    assert ct.plan_expiry(ct.ACTIVE, None, TODAY) is False


def test_plan_expiry_manual_allows_early_and_is_idempotent() -> None:
    assert ct.plan_expiry(ct.ACTIVE, date(2030, 1, 1), TODAY, manual=True) is True
    assert ct.plan_expiry(ct.ACTIVE, None, TODAY, manual=True) is True
    assert ct.plan_expiry(ct.EXPIRED, date(2020, 1, 1), TODAY, manual=True) is False
    assert ct.plan_expiry(ct.EXPIRED, date(2020, 1, 1), TODAY) is False


@pytest.mark.parametrize("status", [ct.DRAFT, ct.TERMINATED])
def test_plan_expiry_manual_rejects_other_states(status: str) -> None:
    with pytest.raises(ct.BadTransitionError) as ei:
        ct.plan_expiry(status, date(2020, 1, 1), TODAY, manual=True)
    assert ei.value.code == "ERR_BAD_TRANSITION"


@given(
    status=st.sampled_from([ct.DRAFT, ct.ACTIVE, ct.EXPIRED, ct.TERMINATED]),
    end=st.one_of(st.none(), st.dates(min_value=date(2000, 1, 1), max_value=date(2040, 1, 1))),
    manual=st.booleans(),
)
def test_plan_expiry_true_iff_transition_exists(
    status: str, end: date | None, manual: bool
) -> None:
    try:
        planned = ct.plan_expiry(status, end, TODAY, manual=manual)
    except ct.BadTransitionError:
        assert status in (ct.DRAFT, ct.TERMINATED) and (manual or ct.is_expired(end, TODAY))
        return
    if planned:
        assert ct.next_status(status, ct.EXPIRE) == ct.EXPIRED


# ---------------- contracts: service/api ----------------


@pytest.fixture
def contract_env(fake_frappe: Any) -> Any:
    from vita_erp.modules.contracts.api import endpoints as api
    from vita_erp.modules.contracts.services import contract_service as svc

    fake_frappe.put("Vita Module Config", "c1", module_id="mod_contracts", enabled=1)
    fake_frappe.put("Vita Contract", "C-1", status=ct.ACTIVE, end_date="2030-01-01")
    fake_frappe.put("Vita Contract", "C-2", status=ct.ACTIVE, end_date="2020-01-01")
    fake_frappe.put("Vita Contract", "C-3", status=ct.DRAFT, end_date=None)
    return api, svc


def _audits(fake: Any, name: str) -> list[dict[str, Any]]:
    return [
        json.loads(r["content"])
        for r in fake.store.get("Comment", {}).values()
        if r["reference_name"] == name
    ]


def test_manual_expire_writes_audit_and_is_idempotent(fake_frappe: Any, contract_env: Any) -> None:
    _, svc = contract_env
    out = svc.expire_manually("C-1", "  hết   hiệu lực  theo thoả thuận ")
    assert out["status"] == ct.EXPIRED and out["changed"] is True
    assert fake_frappe.row("Vita Contract", "C-1")["status"] == ct.EXPIRED
    audits = _audits(fake_frappe, "C-1")
    assert len(audits) == 1
    assert audits[0]["vita_audit"] == "expire_contract_manually"
    assert audits[0]["actor"] == "tester@x"
    assert audits[0]["detail"] == {"reason": "hết hiệu lực theo thoả thuận", "from": ct.ACTIVE}
    again = svc.expire_manually("C-1", "gọi lại")
    assert again["changed"] is False and len(_audits(fake_frappe, "C-1")) == 1


def test_manual_expire_requires_reason_and_valid_state(fake_frappe: Any, contract_env: Any) -> None:
    _, svc = contract_env
    with pytest.raises(Exception, match="reason is required"):
        svc.expire_manually("C-1", "   ")
    with pytest.raises(ct.BadTransitionError):
        svc.expire_manually("C-3", "x")  # Draft
    assert fake_frappe.row("Vita Contract", "C-1")["status"] == ct.ACTIVE
    assert not _audits(fake_frappe, "C-3")


def test_scheduler_and_manual_share_decision(fake_frappe: Any, contract_env: Any) -> None:
    _, svc = contract_env
    assert svc.expire_due_contracts() == 1  # chỉ C-2 quá hạn
    assert fake_frappe.row("Vita Contract", "C-2")["status"] == ct.EXPIRED
    assert fake_frappe.row("Vita Contract", "C-1")["status"] == ct.ACTIVE
    assert svc.expire_due_contracts() == 0


def test_expire_api_uses_lock_unlock_and_module_guard(
    fake_frappe: Any, contract_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    api, _ = contract_env
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(api, "check", lambda m, a, *_: seen.append((m, a)))
    api.expire_contract_manually("C-1", "ok")
    assert seen == [("mod_contracts", "lock_unlock")]
    fake_frappe.put("Vita Module Config", "c1", module_id="mod_contracts", enabled=0)
    fake_frappe.cache().data.clear()  # cờ module đang được cache
    with pytest.raises(fake_frappe.PermissionError, match="ERR_MODULE_DISABLED"):
        api.expire_contract_manually("C-1", "ok")


# ---------------- approvals: đóng phiếu mở ----------------


def test_cancel_open_request_pure() -> None:
    out = ser.cancel_open_request(ser.PENDING, "[]", "u@x", "CANCELLED", NOW)
    assert out is not None
    status, audit = out
    assert status == ser.REJECTED
    row = json.loads(audit)[0]
    assert row["cancelled"] is True and row["reason"] == "CANCELLED" and row["approve"] is False
    assert ser.cancel_open_request(ser.PENDING_CEO_T5, None, "u@x", "r", NOW) is not None
    assert "u@x" in ser.prior_actors(audit)  # audit vẫn đọc được bằng helper cũ


@pytest.mark.parametrize("status", [ser.APPROVED, ser.REJECTED])
def test_cancel_open_request_leaves_closed_untouched(status: str) -> None:
    assert ser.cancel_open_request(status, "[]", "u@x", "r", NOW) is None


@given(status=st.sampled_from([ser.PENDING, ser.PENDING_CEO_T5, ser.APPROVED, ser.REJECTED]))
def test_cancel_open_request_is_idempotent(status: str) -> None:
    first = ser.cancel_open_request(status, "[]", "u", "r", NOW)
    if first is None:
        return
    assert ser.cancel_open_request(first[0], first[1], "u", "r", NOW) is None


def test_default_port_cancel_is_noop() -> None:
    assert DirectApproval().cancel_open_requests("Vita Sales Quotation", "QN-1", "r") == 0


def _req(
    fake: Any, name: str, status: str, ref: str = "QN-1", doctype: str = "Vita Sales Quotation"
) -> None:
    fake.put(
        "Vita Approval Request",
        name,
        ref_doctype=doctype,
        ref_name=ref,
        status=status,
        audit_json="[]",
    )


def test_frappe_adapter_closes_only_matching_open_requests(fake_frappe: Any) -> None:
    from vita_erp.modules.approvals.services.approval_service import FrappeApproval

    _req(fake_frappe, "R1", ser.PENDING)
    _req(fake_frappe, "R2", ser.PENDING_CEO_T5)
    _req(fake_frappe, "R3", ser.APPROVED)
    _req(fake_frappe, "R4", ser.REJECTED)
    _req(fake_frappe, "R5", ser.PENDING, ref="QN-2")
    _req(fake_frappe, "R6", ser.PENDING, doctype="Vita Purchase Request")
    port = FrappeApproval()
    assert port.cancel_open_requests("Vita Sales Quotation", "QN-1", "CANCELLED") == 2
    status = {
        n: fake_frappe.row("Vita Approval Request", n)["status"]
        for n in ("R1", "R2", "R3", "R4", "R5", "R6")
    }
    assert status == dict(
        R1="REJECTED", R2="REJECTED", R3="APPROVED", R4="REJECTED", R5="PENDING", R6="PENDING"
    )
    assert (
        json.loads(fake_frappe.row("Vita Approval Request", "R1")["audit_json"])[0]["reason"]
        == "CANCELLED"
    )
    assert fake_frappe.row("Vita Approval Request", "R3")["audit_json"] == "[]"  # không đụng
    assert port.cancel_open_requests("Vita Sales Quotation", "QN-1", "CANCELLED") == 0  # idempotent


# ---------------- sales: cancel_quotation đóng phiếu mở cùng giao dịch ----------------


class FakeStock:
    def __init__(self) -> None:
        self.released: list[tuple[str, str]] = []

    def release(self, reserved_for: str, reason: str) -> int:
        self.released.append((reserved_for, reason))
        return 1


class FakeApprovalPort:
    def __init__(self, open_requests: int) -> None:
        self.open = open_requests
        self.calls: list[tuple[str, str, str]] = []

    def request(self, *_a: Any) -> ApprovalOutcome:  # pragma: no cover - không dùng
        raise AssertionError

    def cancel_open_requests(self, doctype: str, name: str, reason: str) -> int:
        self.calls.append((doctype, name, reason))
        closed, self.open = self.open, 0  # lần sau không còn phiếu mở
        return closed


@pytest.fixture
def sales(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.modules.sales.services import quotation_service as svc

    stock, appr = FakeStock(), FakeApprovalPort(2)

    class _Ports:
        stock_reservation = stock
        approval = appr

    monkeypatch.setattr(svc, "get_ports", lambda: _Ports())
    return svc, stock, appr


@pytest.mark.parametrize("status", [q.DRAFT, q.PENDING, q.APPROVED, q.CONFIRMED])
def test_cancel_quotation_closes_open_approvals(fake_frappe: Any, sales: Any, status: str) -> None:
    svc, stock, appr = sales
    fake_frappe.put("Vita Sales Quotation", "QN-1", status=status)
    out = svc.cancel_quotation("QN-1")
    assert out == {"name": "QN-1", "status": q.CANCELLED, "released": 1, "approvals_closed": 2}
    assert appr.calls == [("Vita Sales Quotation", "QN-1", q.CANCEL_REASON)]
    assert stock.released == [("QN-1", q.CANCEL_REASON)]
    assert fake_frappe.row("Vita Sales Quotation", "QN-1")["status"] == q.CANCELLED


def test_cancel_quotation_idempotent_and_rejects_illegal(fake_frappe: Any, sales: Any) -> None:
    svc, _, appr = sales
    fake_frappe.put("Vita Sales Quotation", "QN-1", status=q.PENDING)
    assert svc.cancel_quotation("QN-1")["approvals_closed"] == 2
    again = svc.cancel_quotation("QN-1")
    assert again["status"] == q.CANCELLED and again["approvals_closed"] == 0
    fake_frappe.put("Vita Sales Quotation", "QN-2", status=q.REJECTED)
    calls_before = len(appr.calls)
    with pytest.raises(q.BadTransitionError):
        svc.cancel_quotation("QN-2")
    assert len(appr.calls) == calls_before  # lỗi trước mọi tác dụng phụ


def test_cancel_with_real_adapter_end_to_end(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vita_erp.modules.approvals.services.approval_service import FrappeApproval
    from vita_erp.modules.sales.services import quotation_service as svc

    class _Ports:
        stock_reservation = FakeStock()
        approval = FrappeApproval()

    monkeypatch.setattr(svc, "get_ports", lambda: _Ports())
    fake_frappe.put("Vita Sales Quotation", "QN-1", status=q.PENDING)
    _req(fake_frappe, "R1", ser.PENDING)
    _req(fake_frappe, "R2", ser.APPROVED)
    out = svc.cancel_quotation("QN-1")
    assert out["approvals_closed"] == 1
    assert fake_frappe.row("Vita Approval Request", "R1")["status"] == "REJECTED"
    assert fake_frappe.row("Vita Approval Request", "R2")["status"] == "APPROVED"
