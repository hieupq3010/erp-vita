"""Gap M: dịch vụ CRM vận hành (lead, khách, phiếu kỹ thuật, mục tiêu phễu) với frappe giả.

Quyền thật (ma trận + Data Scope) được kiểm ở live spec; đây kiểm quy tắc nghiệp vụ và ghi dữ liệu.
"""

from __future__ import annotations

import importlib
from datetime import date, datetime
from typing import Any

import pytest
from vita_erp.vita_core.errors import InvalidArgumentError, PermissionDeniedError

LEAD, OUT, DUTY = "Vita Lead", "Vita Lead Outcome", "Vita Sales Duty"
NOW = datetime(2026, 12, 10, 12, 0, 0)


class Env:
    """Gói các mô-đun dịch vụ + sổ thông báo/audit; `approve` điều khiển quyền quản lý."""

    def __init__(self, fake: Any, mp: pytest.MonkeyPatch) -> None:
        self.fake, self.mp = fake, mp
        self.notes: list[tuple[list[str], str]] = []
        self.audits: list[tuple[str, str, str]] = []
        self.approve = True
        self.can_users: set[str] = set()
        fake.session.user = "sale@x"
        fake.utils.now = lambda: NOW.isoformat(sep=" ")
        fake.exists_users = {"sale@x", "boss@x", "kt@x", "b@x"}
        doc_cls = type(fake.get_doc({"doctype": "X"}))
        raw_insert = doc_cls.insert

        def insert(doc: Any, **kw: Any) -> Any:  # Frappe thật gắn owner/creation khi insert
            doc._values.setdefault("owner", fake.session.user)
            doc._values.setdefault("creation", NOW.isoformat(sep=" "))
            return raw_insert(doc, **kw)

        mp.setattr(doc_cls, "insert", insert)
        orig = fake.db.exists
        fake.db.exists = lambda dt, n: (n in fake.exists_users) if dt == "User" else orig(dt, n)

    def load(self, name: str) -> Any:
        mod = importlib.import_module(f"vita_erp.modules.crm.services.{name}")
        for attr, fn in {
            "check": lambda _m, action, *_r: None if self._ok(action) else self._deny(),
            "can": lambda _m, action, *_r: self._ok(action),
            "can_user": lambda u, *_a: u in self.can_users,
            "action_predicate": lambda *_a: lambda _rec: True,
            "write_audit": lambda dt, n, a, d=None: self.audits.append((dt, n, a)),
        }.items():
            if hasattr(mod, attr):
                self.mp.setattr(mod, attr, fn)
        if hasattr(mod, "notify"):
            self.mp.setattr(
                mod.notify,
                "notify",
                lambda users, kind, title, *a, **k: self.notes.append((list(users), kind)) or 1,
            )
        if hasattr(mod, "cs"):
            self.mp.setattr(mod.cs, "require_customer_visible", lambda _c: None)
        if hasattr(mod, "_stamp"):
            self.mp.setattr(mod, "_stamp", lambda: {})
        return mod

    def _ok(self, action: str) -> bool:
        return self.approve or action != "approve"

    def _deny(self) -> None:
        raise PermissionDeniedError("NO_PERMISSION")


@pytest.fixture
def env(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Env:
    return Env(fake_frappe, monkeypatch)


def _lead(f: Any, name: str = "L1", **kw: Any) -> None:
    base: dict[str, Any] = {
        "lead_name": "Lan",
        "status": "Open",
        "lead_owner": "sale@x",
        "owner": "sale@x",
        "escalation_level": 0,
        "is_deleted": 0,
    }
    f.put(LEAD, name, **{**base, **kw})


# ---------------------------------------------------------------- lead
def test_log_outcome_moves_status_resets_clock_and_audits(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake, waiting_since="2026-12-09 01:00:00", escalation_level=1)
    out = svc.log_outcome("L1", "CALL", "INTERESTED", "Quan tâm máy tạo oxy")
    row = env.fake.row(LEAD, "L1")
    assert out["status"] == row["status"] == "Interested"
    assert row["escalation_level"] == 0 and row["last_contact_on"] == date.today()
    stored = next(iter(env.fake.store[OUT].values()))
    assert (
        stored["result"] == "INTERESTED"
        and stored["lead"] == "L1"
        and stored["logged_by"] == "sale@x"
    )
    assert (LEAD, "L1", "outcome") in env.audits


def test_log_outcome_no_answer_keeps_status_and_clock(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake, waiting_since="2026-12-09 01:00:00", escalation_level=1)
    svc.log_outcome("L1", "CALL", "NO_ANSWER", "")
    row = env.fake.row(LEAD, "L1")
    assert (
        row["status"] == "Open"
        and row["escalation_level"] == 1
        and row["waiting_since"] == "2026-12-09 01:00:00"
    )
    with pytest.raises(InvalidArgumentError):
        svc.log_outcome("L1", "CALL", "CALL_BACK", "")  # thiếu ngày hẹn
    assert len(env.fake.store[OUT]) == 1  # lỗi không để lại dòng nửa vời


def test_log_outcome_refuses_deleted_lead_and_converted_status_stays(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake, "L2", is_deleted=1)
    with pytest.raises(InvalidArgumentError):
        svc.log_outcome("L2", "CALL", "INTERESTED")
    env.fake.put(
        LEAD,
        "L3",
        lead_name="x",
        status="Converted",
        owner="sale@x",
        escalation_level=0,
        is_deleted=0,
    )
    assert svc.log_outcome("L3", "ZALO", "QUOTED")["status"] == "Converted"


def test_tags_are_normalized_and_audited(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake)
    assert svc.set_tags("L1", ["VIP", "vip", " Bệnh viện "])["tags"] == ["VIP", "Bệnh viện"]
    assert env.fake.row(LEAD, "L1")["tags"] == "VIP, Bệnh viện"
    with pytest.raises(InvalidArgumentError):
        svc.set_tags("L1", ["x" * 40])


def test_duty_toggle_is_self_only_and_listed_with_load(env: Env) -> None:
    svc = env.load("lead_ops_service")
    assert svc.my_duty()["on_duty"] is False
    svc.set_duty(True)
    assert svc.my_duty()["on_duty"] is True
    _lead(env.fake, "L1")
    _lead(env.fake, "L9", status="Converted")  # lead đã đóng không tính tải
    rows = svc.list_on_duty()
    assert rows == [{"user": "sale@x", "since": rows[0]["since"], "open_leads": 1}]
    svc.set_duty(False)
    assert svc.list_on_duty() == []


def _duty(f: Any, *users: str) -> None:
    for u in users:
        f.put(DUTY, f"D-{u}", duty_user=u, on_duty=1)


def test_auto_assign_picks_least_loaded_permitted_on_duty(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _duty(env.fake, "a@x", "b@x", "kt@x")
    env.can_users = {"a@x", "b@x"}  # kt@x không có quyền ghi CRM
    for i in range(2):
        _lead(env.fake, f"A{i}", lead_owner="a@x")
    _lead(env.fake, "L1", lead_owner="boss@x", owner="boss@x")
    out = svc.auto_assign("L1")
    assert out["lead_owner"] == "b@x"
    row = env.fake.row(LEAD, "L1")
    assert row["lead_owner"] == row["owner"] == "b@x" and row["escalation_level"] == 0
    assert (["b@x"], "lead.assigned") in env.notes


def test_auto_assign_needs_manager_and_someone_on_duty(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake)
    with pytest.raises(InvalidArgumentError):
        svc.auto_assign("L1")  # không ai trực: lỗi rõ ràng, không giao bừa
    env.approve = False
    with pytest.raises(PermissionDeniedError):
        svc.auto_assign("L1")


def test_reassign_requires_target_to_be_able_to_write(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake)
    with pytest.raises(InvalidArgumentError):
        svc.reassign("L1", "kt@x")
    env.can_users = {"kt@x"}
    assert svc.reassign("L1", "kt@x")["lead_owner"] == "kt@x"


def test_escalation_remind_then_reassign_then_nobody(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _duty(env.fake, "b@x")
    env.can_users = {"b@x"}
    _lead(env.fake, "R", waiting_since="2026-12-10 07:30:00")  # 4.5 giờ -> nhắc
    _lead(env.fake, "X", waiting_since="2026-12-10 02:00:00")  # 10 giờ -> chuyển
    _lead(env.fake, "F", waiting_since="2026-12-10 11:00:00")  # 1 giờ -> chưa
    dry = svc._escalate(True, NOW)
    assert {c["name"]: c["step"] for c in dry["candidates"]} == {"R": "REMIND", "X": "REASSIGN"}
    assert env.fake.row(LEAD, "R")["escalation_level"] == 0  # dry-run không ghi
    done = svc._escalate(False, NOW)
    by = {d["name"]: d for d in done["done"]}
    assert by["R"]["action"] == "reminded" and env.fake.row(LEAD, "R")["escalation_level"] == 1
    assert by["X"]["action"] == "reassigned" and env.fake.row(LEAD, "X")["lead_owner"] == "b@x"
    assert env.fake.row(LEAD, "X")["escalation_level"] == 2
    again = svc._escalate(False, NOW)  # idempotent: mỗi lead tối đa 2 bậc
    assert (
        [d["name"] for d in again["done"]] == ["R"]
        or again["done"] == []
        or all(d["name"] != "X" for d in again["done"])
    )
    env.fake.store[DUTY].clear()
    _lead(env.fake, "N", waiting_since="2026-12-09 01:00:00")
    last = {d["name"]: d for d in svc._escalate(False, NOW)["done"]}
    assert (
        last["N"]["action"] == "no_one_on_duty" and env.fake.row(LEAD, "N")["escalation_level"] == 2
    )


def test_escalation_ignores_closed_and_deleted(env: Env) -> None:
    svc = env.load("lead_ops_service")
    _lead(env.fake, "C", status="Converted", waiting_since="2026-12-01 00:00:00")
    _lead(env.fake, "D", is_deleted=1, waiting_since="2026-12-01 00:00:00")
    assert svc._escalate(True, NOW)["candidates"] == []


# ---------------------------------------------------------------- khách
CUS = "Customer"


def _cust(f: Any, name: str = "KH1", **kw: Any) -> None:
    f.put(
        CUS,
        name,
        customer_name=name,
        tax_id="",
        mobile_no="0911000111",
        email_id="",
        customer_type="Company",
        owner="sale@x",
        **kw,
    )


def test_change_request_flow_applies_only_after_other_user_approves(env: Env) -> None:
    svc = env.load("customer_ops_service")
    _cust(env.fake)
    r = svc.request_change("KH1", "mobile_no", "0905 111 222", "Khách đổi số")
    assert r["status"] == "PENDING"
    row = next(iter(env.fake.store["Vita Data Change Request"].values()))
    assert row["old_value"] == "0911000111" and row["new_value"] == "0905111222"
    assert env.fake.row(CUS, "KH1")["mobile_no"] == "0911000111"  # chưa đổi khi chưa duyệt
    with pytest.raises(InvalidArgumentError):
        svc.request_change("KH1", "mobile_no", "0905111333", "lại")  # đang có đề nghị chờ
    name = row["name"]
    env.fake.store["Vita Data Change Request"][name]["owner"] = "sale@x"
    with pytest.raises(InvalidArgumentError):
        svc.decide_change(name, 1)  # tự duyệt
    env.fake.session.user = "boss@x"
    assert svc.decide_change(name, 1, "OK")["status"] == "APPROVED"
    assert env.fake.row(CUS, "KH1")["mobile_no"] == "0905111222"
    with pytest.raises(InvalidArgumentError):
        svc.decide_change(name, 1)  # đã xử lý
    assert (["sale@x"], "customer.change_decided") in env.notes


def test_change_request_rejects_stale_and_invalid_and_keeps_data_when_rejected(env: Env) -> None:
    svc = env.load("customer_ops_service")
    _cust(env.fake)
    with pytest.raises(InvalidArgumentError):
        svc.request_change("KH1", "mobile_no", "123", "x")
    with pytest.raises(InvalidArgumentError):
        svc.request_change("KH1", "mobile_no", "0905111222", "")  # thiếu lý do
    with pytest.raises(InvalidArgumentError):
        svc.request_change("KH1", "customer_group", "VIP", "x")  # không thuộc nhóm nhạy cảm
    name = svc.request_change("KH1", "tax_id", "0312345678", "Cập nhật MST")["name"]
    env.fake.session.user = "boss@x"
    env.fake.store["Vita Data Change Request"][name]["owner"] = "sale@x"
    env.fake.row(CUS, "KH1")["tax_id"] = "9999999999"  # dữ liệu đổi sau khi đề nghị
    with pytest.raises(InvalidArgumentError):
        svc.decide_change(name, 1)
    assert svc.decide_change(name, 0, "Không đủ hồ sơ")["status"] == "REJECTED"
    assert env.fake.row(CUS, "KH1")["tax_id"] == "9999999999"


def test_decide_change_requires_approve_permission(env: Env) -> None:
    svc = env.load("customer_ops_service")
    _cust(env.fake)
    name = svc.request_change("KH1", "email_id", "kh@bv.vn", "đổi email")["name"]
    env.approve = False
    env.fake.session.user = "boss@x"
    with pytest.raises(PermissionDeniedError):
        svc.decide_change(name, 1)
    assert env.fake.row("Vita Data Change Request", name)["status"] == "PENDING"


def test_ownership_claim_release_extend_and_manager_reassign(env: Env) -> None:
    svc = env.load("customer_ops_service")
    _cust(env.fake)
    a = (
        svc.assign_customer_owner("KH1")
        if hasattr(svc, "assign_customer_owner")
        else svc.assign_owner("KH1", days=30)
    )
    assert a["owner_user"] == "sale@x"
    env.approve = False
    env.fake.session.user = "b@x"
    with pytest.raises(InvalidArgumentError):
        svc.assign_owner("KH1")  # đã có chủ, b@x không phải quản lý
    with pytest.raises(PermissionDeniedError):
        svc.release_owner("KH1")
    env.approve = True
    assert svc.assign_owner("KH1", "b@x", 60)["owner_user"] == "b@x"
    actives = [
        r for r in env.fake.store["Vita Customer Ownership"].values() if r["status"] == "ACTIVE"
    ]
    assert [r["owner_user"] for r in actives] == ["b@x"]  # luôn đúng một chủ ACTIVE
    env.fake.session.user = "b@x"
    before = svc.extend_owner("KH1", 10)["valid_until"]
    assert before > actives[0]["assigned_on"].isoformat()
    assert svc.release_owner("KH1")["released"] is True


def test_expire_due_marks_expired_and_notifies(env: Env) -> None:
    svc = env.load("customer_ops_service")
    OW = "Vita Customer Ownership"
    env.fake.put(
        OW, "O1", customer="KH1", owner_user="a@x", status="ACTIVE", valid_until="2026-12-01"
    )
    env.fake.put(
        OW, "O2", customer="KH2", owner_user="a@x", status="ACTIVE", valid_until="2026-12-10"
    )
    assert svc.expire_due(date(2026, 12, 10)) == 1
    assert (
        env.fake.row(OW, "O1")["status"] == "EXPIRED"
        and env.fake.row(OW, "O2")["status"] == "ACTIVE"
    )
    assert (["a@x"], "customer.ownership_expired") in env.notes


def test_segments_save_validate_and_preview(env: Env) -> None:
    svc = env.load("customer_ops_service")
    rules = [{"field": "open_deals", "op": "gte", "value": "1"}]
    saved = svc.save_segment("Khách có deal", rules, "mô tả", 1)
    assert svc.list_segments()[0]["rules"] == [{"field": "open_deals", "op": "gte", "value": "1"}]
    with pytest.raises(InvalidArgumentError):
        svc.save_segment("x", [{"field": "owner", "op": "eq", "value": "a"}])
    with pytest.raises(InvalidArgumentError):
        svc.save_segment("", rules)
    env.mp.setattr(
        svc,
        "_scoped_customers",
        lambda *_a: [
            {
                "name": "KH1",
                "customer_name": "A",
                "creation": "2026-01-01",
                "modified": "2026-12-01",
            },
            {
                "name": "KH2",
                "customer_name": "B",
                "creation": "2026-01-01",
                "modified": "2026-12-01",
            },
        ],
    )
    env.mp.setattr(
        svc, "_deal_facts", lambda _n: {"KH1": {"open": 2, "won": 0, "last": date(2026, 12, 1)}}
    )
    res = svc.segment_customers(saved["name"])
    assert res["count"] == 1 and res["total"] == 2 and res["customers"][0]["name"] == "KH1"
    env.fake.session.user = "b@x"
    assert svc.list_segments() != []  # dùng chung: người khác trong scope thấy
    assert svc.preview_segment([{"field": "idle_days", "op": "gte", "value": "5"}])["count"] == 2
    with pytest.raises(PermissionDeniedError):
        svc.delete_segment(saved["name"])  # chỉ người tạo xoá


def test_segment_not_shared_is_private(env: Env) -> None:
    svc = env.load("customer_ops_service")
    svc.save_segment("Riêng", [{"field": "has_tax_id", "op": "eq", "value": True}], "", 0)
    env.fake.session.user = "b@x"
    assert svc.list_segments() == []


# ---------------------------------------------------------------- phiếu kỹ thuật
TK = "Vita Service Ticket"


def test_ticket_full_lifecycle_with_role_split(env: Env) -> None:
    svc = env.load("ticket_service")
    env.mp.setattr(
        svc,
        "can",
        lambda _m, action, *_r: (
            env._ok(action) if env.fake.session.user != "kt@x" else action == "read"
        ),
    )
    t = svc.create({"customer": "KH1", "subject": "Máy kêu to", "ticket_type": "REPAIR"})
    name = t["name"]
    assert t["status"] == "NEW"
    env.can_users = {"kt@x"}
    assert svc.set_status(name, "ASSIGNED", "kt@x")["technician"] == "kt@x"
    assert (["kt@x"], "ticket.assigned") in env.notes
    env.fake.session.user = (
        "kt@x"  # kỹ thuật viên: sửa phiếu của mình dù không có quyền ghi ma trận
    )
    assert svc.get_ticket(name)["status"] == "ASSIGNED"
    assert svc.set_status(name, "IN_PROGRESS")["status"] == "IN_PROGRESS"
    with pytest.raises(InvalidArgumentError):
        svc.set_status(name, "RESOLVED", resolution=" ")
    done = svc.set_status(name, "RESOLVED", resolution="Thay bộ lọc")
    assert done["status"] == "RESOLVED" and done["resolved_on"] != ""
    with pytest.raises(PermissionDeniedError):
        svc.set_status(name, "CLOSED")  # kỹ thuật viên không tự đóng phiếu
    env.fake.session.user = "sale@x"
    assert svc.set_status(name, "CLOSED")["status"] == "CLOSED"
    with pytest.raises(Exception, match="Không chuyển phiếu"):
        svc.set_status(name, "IN_PROGRESS")


def test_ticket_assign_rejects_unknown_or_unpermitted_technician(env: Env) -> None:
    svc = env.load("ticket_service")
    name = svc.create({"customer": "KH1", "subject": "Lắp đặt"})["name"]
    with pytest.raises(InvalidArgumentError):
        svc.set_status(name, "ASSIGNED", "ghost@x")
    env.can_users = set()
    with pytest.raises(InvalidArgumentError):
        svc.set_status(name, "ASSIGNED", "kt@x")  # tồn tại nhưng không có quyền xem phiếu


def test_ticket_list_scopes_and_other_technician_cannot_touch(env: Env) -> None:
    svc = env.load("ticket_service")
    env.fake.put(
        TK,
        "T1",
        customer="KH1",
        subject="a",
        status="ASSIGNED",
        technician="kt@x",
        owner="sale@x",
        priority="NORMAL",
    )
    env.fake.put(
        TK,
        "T2",
        customer="KH2",
        subject="b",
        status="NEW",
        technician="",
        owner="boss@x",
        priority="NORMAL",
    )
    assert {r["name"] for r in svc.list_tickets("all")} == {"T1", "T2"}
    assert {r["name"] for r in svc.list_tickets("opened")} == {"T1"}
    env.fake.session.user = "kt@x"
    assert {r["name"] for r in svc.list_tickets("mine")} == {"T1"}
    env.mp.setattr(
        svc, "can", lambda _m, action, rec=None: action == "read" and rec is None
    )  # chỉ quyền module, không quyền bản ghi
    env.mp.setattr(svc, "action_predicate", lambda *_a: lambda _rec: False)
    assert {r["name"] for r in svc.list_tickets("all")} == {
        "T1"
    }  # chỉ phiếu được giao, không lộ T2
    with pytest.raises(PermissionDeniedError):
        svc.get_ticket("T2")
    with pytest.raises(InvalidArgumentError):
        svc.list_tickets("everyone")


# ---------------------------------------------------------------- mục tiêu phễu
def test_set_sales_target_upserts_and_requires_manager(env: Env) -> None:
    svc = env.load("funnel_service")
    a = svc.set_sales_target("sale@x", "QUARTER", 2026, 4, "500000000")
    b = svc.set_sales_target("sale@x", "QUARTER", 2026, 4, "600000000")
    assert a["name"] == b["name"] and len(env.fake.store["Vita Sales Target"]) == 1
    assert env.fake.row("Vita Sales Target", a["name"])["amount"] == "600000000"
    with pytest.raises(InvalidArgumentError):
        svc.set_sales_target("ghost@x", "QUARTER", 2026, 4, "1")
    with pytest.raises(InvalidArgumentError):
        svc.set_sales_target("sale@x", "QUARTER", 2026, 4, "abc")
    with pytest.raises(InvalidArgumentError):
        svc.set_sales_target("sale@x", "QUARTER", 2026, 9, "1")
    env.approve = False
    with pytest.raises(PermissionDeniedError):
        svc.set_sales_target("sale@x", "QUARTER", 2026, 4, "1")


def test_advanced_funnel_uses_only_visible_deals_and_audit_events(env: Env) -> None:
    svc = env.load("funnel_service")
    pipe = "Bệnh viện - Thiết bị"
    s1, s2 = "Xác định nhu cầu", "Trình bày & Demo"
    today = date.today().isoformat()
    deals = [
        {
            "name": "D1",
            "pipeline": pipe,
            "stage": s2,
            "status": "Open",
            "stage_since": "2020-01-01",
            "amount": "100",
            "probability": 20,
            "sales_person": "sale@x",
            "title": "cũ",
            "owner": "sale@x",
        },
        {
            "name": "D2",
            "pipeline": pipe,
            "stage": "Thắng",
            "status": "Won",
            "stage_since": today,
            "amount": "300",
            "probability": 100,
            "sales_person": "sale@x",
            "title": "thắng",
            "owner": "sale@x",
        },
    ]
    env.mp.setattr(svc, "visible_deals", lambda _all: deals)
    env.fake.put(
        "Comment",
        "C1",
        reference_doctype="Vita Deal",
        comment_type="Info",
        reference_name="D1",
        content=f'{{"actor":"x","detail":{{"from":"{s1}","to":"{s2}"}},"vita_audit":"stage"}}',
        creation=today,
    )
    env.fake.put(
        "Comment",
        "C2",
        reference_doctype="Vita Deal",
        comment_type="Info",
        reference_name="OTHER",
        content=f'{{"detail":{{"from":"{s1}","to":"{s2}"}},"vita_audit":"stage"}}',
        creation=today,
    )
    env.fake.put(
        "Comment",
        "C3",
        reference_doctype="Vita Deal",
        comment_type="Info",
        reference_name="D1",
        content="không phải JSON",
        creation=today,
    )
    env.fake.put(
        "Vita Sales Target",
        "T1",
        sales_person="sale@x",
        period_type="YEAR",
        year=date.today().year,
        period_index=0,
        amount="4000",
    )
    out = svc.advanced(True)
    assert out["quarter"]["target"] == "1000" and out["quarter"]["source"] == "YEAR"
    me = out["sales"][0]
    assert (
        me["signed"] == "300"
        and me["weighted"] == "20"
        and me["stalled"] == 1
        and me["coverage"] == "2.9"
    )
    conv = next(c for c in out["conversion"] if c["pipeline"] == pipe)
    first = next(s for s in conv["stages"] if s["stage"] == s1)
    assert first["advanced"] == 1  # sự kiện của deal ngoài scope (OTHER) bị bỏ
    assert out["win_rate"] == {"won": 1, "lost": 0, "rate": "100.0"}
    assert out["stalled"]["count"] == 1 and out["stalled"]["items"][0]["name"] == "D1"


def test_create_customer_inline_dedupes_then_forces_and_owns(env: Env) -> None:
    svc = env.load("customer_ops_service")
    env.mp.setattr(svc, "ownership_days", lambda: 90)
    env.fake.put(
        CUS, "OLD", customer_name="Bệnh viện A", tax_id="0312345678", mobile_no="0911000111"
    )
    dup = svc.create_customer({"customer_name": "bệnh viện a", "tax_id": "0312345678"})
    assert dup["status"] == "DUPLICATES" and dup["matches"][0]["customer"] == "OLD"
    assert len(env.fake.store[CUS]) == 1  # không ghi khi trùng
    ok = svc.create_customer({"customer_name": "Phòng khám B", "mobile_no": "0905 111 222"})
    assert ok["status"] == "CREATED"
    assert env.fake.row(CUS, ok["name"])["mobile_no"] == "0905111222"
    own = next(
        r for r in env.fake.store["Vita Customer Ownership"].values() if r["customer"] == ok["name"]
    )
    assert own["owner_user"] == "sale@x" and own["status"] == "ACTIVE"
    forced = svc.create_customer({"customer_name": "bệnh viện a", "tax_id": "0312345678"}, True)
    assert forced["status"] == "CREATED"
    for bad in (
        {"customer_name": ""},
        {"customer_name": "X", "customer_type": "Alien"},
        {"customer_name": "X", "mobile_no": "12"},
        {"customer_name": "X", "tax_id": "123"},
    ):
        with pytest.raises(InvalidArgumentError):
            svc.create_customer(bad)


def test_notification_routes_accept_document_names_and_open_query_but_not_external() -> None:
    from vita_erp.vita_core import notify_logic as nl

    for ok in (
        "/vita/crm/leads/LEAD-0001",
        "/vita/crm/tickets?open=TK-0001",
        "/vita/crm/customers/GM%20Nh%C3%A0%20thu%E1%BB%91c",
    ):
        assert nl.clean("k", "t", "", ok)[3] == ok
    for bad in ("//evil.com", "https://x", "/vita/../x", "/vita/a?b=<s>"):
        with pytest.raises(InvalidArgumentError):
            nl.clean("k", "t", "", bad)
