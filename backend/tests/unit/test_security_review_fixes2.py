"""Hồi quy vòng rà soát bảo mật 3: CRM tender/thùng rác, WMS theo kho, leo thang vị trí, dự án/rủi ro,
quy tắc lương, CORS dev-live. Lớp Frappe chạy với `fake_frappe` (người dùng "me@x", vị trí "P")."""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from vita_erp.vita_core import rbac, registry
from vita_erp.vita_core.errors import PermissionDeniedError

ALL_ON = dict.fromkeys(registry.ALL_MODULES, True)
S = rbac.Scope


@pytest.fixture
def core(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from vita_erp.vita_core import frappe_api

    state: dict[str, Any] = {
        "matrix": {},
        "modules": dict(ALL_ON),
        "user": rbac.User("me@x", frozenset({"P"}), frozenset({"D1"}), frozenset({"B1"})),
    }
    monkeypatch.setattr(frappe_api, "_requested_modules", lambda: dict(state["modules"]))
    monkeypatch.setattr(frappe_api, "_load_matrix", lambda: state["matrix"])
    monkeypatch.setattr(
        frappe_api,
        "_current_user",
        lambda user_id=None: (
            state["user"]
            if user_id in (None, state["user"].id)
            else rbac.User(user_id, frozenset())
        ),
    )
    frappe_api.state = state  # type: ignore[attr-defined]
    fake_frappe.session.user = "me@x"
    fake_frappe.roles = ["Employee"]
    return frappe_api


def grant(core: Any, module: str, action: str, *scopes: S, pos: str = "P") -> None:
    g = core.state["matrix"].get(pos, ())
    core.state["matrix"][pos] = (*g, rbac.Grant(module, action, frozenset(scopes)))


def svc(path: str) -> Any:
    return importlib.import_module(f"vita_erp.modules.{path}")


# ---------------- HIGH 1: CRM ----------------
def _tenders(fake: Any) -> None:
    fake.put("Customer", "C1", customer_name="C1", owner="me@x")  # khách của chính người gọi
    fake.put("Vita Tender", "T1", customer="C1", tender_name="a", status="Open", won_qty=1,
             called_qty=0, owner="o@x", department="D1", branch="B1")  # fmt: skip
    fake.put("Vita Tender", "T2", customer="C1", tender_name="b", status="Open", won_qty=1,
             called_qty=0, owner="o@x", department="D9", branch="B9")  # fmt: skip


def test_customer_tabs_hides_tenders_without_tender_read(core: Any, fake_frappe: Any) -> None:
    _tenders(fake_frappe)
    grant(core, "mod_crm", "read", S.COMPANY_ALL)
    ws = svc("crm.services.workspace_service")
    assert ws.customer_tabs("C1")["tenders"] == []


def test_customer_tabs_filters_tenders_by_scope(core: Any, fake_frappe: Any) -> None:
    _tenders(fake_frappe)
    grant(core, "mod_crm", "read", S.COMPANY_ALL)
    grant(core, "mod_tender_moq", "read", S.DEPARTMENT)
    ws = svc("crm.services.workspace_service")
    assert [t["name"] for t in ws.customer_tabs("C1")["tenders"]] == ["T1"]
    grant(core, "mod_tender_moq", "read", S.COMPANY_ALL)
    assert [t["name"] for t in ws.customer_tabs("C1")["tenders"]] == ["T1", "T2"]


def test_trash_list_filters_each_record_by_delete_scope(core: Any, fake_frappe: Any) -> None:
    for n, dep in (("D-1", "D1"), ("D-2", "D9")):
        fake_frappe.put("Vita Deal", n, title=n, deleted_reason="x", deleted_by="u", deleted_at=None,
                        is_deleted=1, owner="o@x", department=dep, branch=None)  # fmt: skip
    grant(core, "mod_crm", "delete", S.DEPARTMENT)
    ws = svc("crm.services.workspace_service")
    assert [r["name"] for r in ws.trash_list("deal")] == ["D-1"]


# ---------------- HIGH 2: WMS ----------------
def _wms(fake: Any) -> tuple[Any, Any]:
    fake.put("Warehouse", "WH1", owner="x@x", branch="B1")
    fake.put("Warehouse", "WH2", owner="x@x", branch="B2")
    for n, wh in (("J1", "WH1"), ("J2", "WH2")):
        payload = json.dumps({"warehouse": wh, "owner": "", "lines": [], "job_id": n})
        fake.put("Vita Inventory Op", n, op_type="JOB", status="Cần soạn", owner="x@x",
                 creation=None, modified=None, payload=payload)  # fmt: skip
    return svc("inventory_ops.services.wms_service"), svc("inventory_ops.services.ops_service")


def test_list_jobs_and_issue_queue_filtered_per_warehouse(core: Any, fake_frappe: Any) -> None:
    wms, _ = _wms(fake_frappe)
    grant(core, "mod_inventory_ops", "read", S.BRANCH_WAREHOUSE)
    names = [j["name"] for c in wms.list_jobs()["columns"] for j in c["jobs"]]
    assert names == ["J1"]
    assert [r["name"] for r in wms.issue_queue("")] == ["J1"]  # warehouse rỗng != mọi kho
    with pytest.raises(PermissionDeniedError):
        wms.issue_queue("WH2")


def test_job_detail_and_action_deny_other_branch(core: Any, fake_frappe: Any) -> None:
    wms, ops = _wms(fake_frappe)
    grant(core, "mod_inventory_ops", "read", S.BRANCH_WAREHOUSE)
    grant(core, "mod_inventory_ops", "write", S.BRANCH_WAREHOUSE)
    assert wms.job_detail("J1")["name"] == "J1"
    with pytest.raises(PermissionDeniedError):
        wms.job_detail("J2")
    with pytest.raises(PermissionDeniedError):
        ops.job_action("J2", "cancel", {})
    ops.job_action("J1", "cancel", {})
    assert fake_frappe.row("Vita Inventory Op", "J1")["status"] != "Cần soạn"


def test_stock_by_owner_empty_warehouse_limited_to_readable(
    core: Any, fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    wms, _ = _wms(fake_frappe)
    fake_frappe.put("Warehouse", "WH1", owner="x@x", branch="B1", is_group=0, disabled=0)
    fake_frappe.put("Warehouse", "WH2", owner="x@x", branch="B2", is_group=0, disabled=0)
    seen: list[list[str]] = []

    def snapshot(whs: list[str], _items: list[str]) -> dict[Any, Any]:
        seen.append(list(whs))
        return {}

    port = SimpleNamespace(snapshot=snapshot, expiries=lambda _i: {})
    monkeypatch.setattr(wms.ports, "stock_port", lambda: port)
    grant(core, "mod_inventory_ops", "read", S.BRANCH_WAREHOUSE)
    wms.stock_by_owner("")
    assert seen == [["WH1"]]


def test_cash_overview_counts_only_readable_jobs(core: Any, fake_frappe: Any) -> None:
    wms, _ = _wms(fake_frappe)
    from vita_erp.modules.inventory_ops.domain import job as jobmod

    for n, wh in (("J1", "WH1"), ("J2", "WH2")):
        row = fake_frappe.row("Vita Inventory Op", n)
        row["status"] = jobmod.Stage.DONE.value
        row["payload"] = json.dumps({"warehouse": wh, "owner": "Chủ", "cash_collected": "100"})
    grant(core, "mod_inventory_ops", "read", S.BRANCH_WAREHOUSE)
    owners = wms.cash_overview()["owners"]
    assert len(owners) == 1
    assert "100" in {str(v) for v in owners[0].values()} and "200" not in {
        str(v) for v in owners[0].values()
    }


def test_apply_remote_sync_requires_system_manager_or_token(core: Any, fake_frappe: Any) -> None:
    wms, _ = _wms(fake_frappe)
    grant(core, "mod_inventory_ops", "write", S.COMPANY_ALL)  # quyền write thường KHÔNG đủ
    with pytest.raises(PermissionDeniedError):
        wms.apply_remote_sync("NEW", "Đang đóng gói")
    fake_frappe.conf["vita_remote_sync_token"] = "tok"
    fake_frappe.headers[wms.REMOTE_SYNC_TOKEN_HEADER] = "bad"
    with pytest.raises(PermissionDeniedError):
        wms._require_remote_sync_caller()
    fake_frappe.headers[wms.REMOTE_SYNC_TOKEN_HEADER] = "tok"
    wms._require_remote_sync_caller()  # token đúng: qua cổng
    fake_frappe.headers.clear()
    fake_frappe.roles = ["System Manager"]
    wms._require_remote_sync_caller()


# ---------------- HIGH 3: leo thang vị trí ----------------
def test_exceeds_caller_domain() -> None:
    from vita_erp.modules.hrm.domain import profile as pf

    g = rbac.Grant
    low = [g("m", "read", frozenset({S.OWN_ONLY}))]
    assert pf.exceeds_caller(low, low) == []
    assert pf.exceeds_caller([g("m", "read", frozenset({S.COMPANY_ALL}))], low) == ["m.read"]
    assert pf.exceeds_caller([g("m", "approve", frozenset({S.OWN_ONLY}))], low) == ["m.approve"]
    assert pf.exceeds_caller(low, [g("m", "read", frozenset({S.COMPANY_ALL}))]) == []


def _hr(core: Any, fake: Any) -> Any:
    grant(core, "mod_hrm", "edit_profile", S.COMPANY_ALL)
    grant(core, "mod_hrm", "read", S.COMPANY_ALL)
    core.state["matrix"]["Low"] = (rbac.Grant("mod_hrm", "read", frozenset({S.OWN_ONLY})),)
    core.state["matrix"]["CEO"] = (rbac.Grant("mod_hrm", "approve", frozenset({S.COMPANY_ALL})),)
    fake.put("Designation", "Low")
    fake.put("Designation", "CEO")
    fake.put("Employee", "E1", employee_name="N", designation="Low2", user_id="e1@x", department="D1",
             branch="B1", status="Active", cell_number="")  # fmt: skip
    return svc("hrm.services.profile_service")


def test_assign_position_blocks_escalation(core: Any, fake_frappe: Any) -> None:
    ps = _hr(core, fake_frappe)
    with pytest.raises(PermissionDeniedError):
        ps.assign_position("E1", "CEO")
    ps.assign_position("E1", "Low")  # tập quyền nằm trong người gọi: được
    fake_frappe.roles = ["System Manager"]
    ps.assign_position("E1", "CEO")  # cấp cao hơn cần System Manager


def test_update_profile_designation_blocks_escalation(core: Any, fake_frappe: Any) -> None:
    ps = _hr(core, fake_frappe)
    with pytest.raises(PermissionDeniedError):
        ps.update_employee_profile("E1", "N", "CEO")
    assert fake_frappe.row("Employee", "E1")["designation"] == "Low2"
    ps.update_employee_profile("E1", "N", "Low")
    assert fake_frappe.row("Employee", "E1")["designation"] == "Low"


# ---------------- MEDIUM 4+5: dự án ----------------
def _projects(fake: Any) -> tuple[Any, Any]:
    fake.put("Vita Project", "P1", title="a", manager="me@x", status="Open", owner="o@x",
             department="D9", branch=None, members_json="[]")  # fmt: skip
    fake.put("Vita Project", "P2", title="b", manager="z@x", status="Open", owner="o@x",
             department="D9", branch=None, members_json="[]")  # fmt: skip
    fake.put("Vita Project", "P3", title="c", manager="z@x", status="Open", owner="o@x",
             department="D1", branch=None, members_json=json.dumps(["me@x"]))  # fmt: skip
    for n, pr in (("W1", "P1"), ("W2", "P2")):
        fake.put("Vita Work Item", n, title=n, project=pr, status="Open", assigned_by="o@x",
                 assignee="", co_workers_json="[]", watchers_json="[]", owner="o@x",
                 department="D9", parent_item=None)  # fmt: skip
    return svc("projects.services.project_service"), svc("projects.services.portfolio_service")


def test_projects_lists_filtered_by_scope_manager_member(core: Any, fake_frappe: Any) -> None:
    ps, _ = _projects(fake_frappe)
    grant(core, "mod_projects", "read", S.DEPARTMENT)
    assert sorted(p["name"] for p in ps.list_projects()) == ["P1", "P3"]
    assert sorted(i["name"] for i in ps.board("")["items"]) == ["W1"]
    with pytest.raises(PermissionDeniedError):
        ps.board("P2")
    assert ps.counters()["open"] == 0  # không có vai trò trong việc nào


def test_risk_write_checks_project_record(core: Any, fake_frappe: Any) -> None:
    _, pf = _projects(fake_frappe)
    fake_frappe.put("Vita Project Risk", "R2", project="P2", status="Open", owner="o@x")
    grant(core, "mod_projects", "write", S.DEPARTMENT)
    with pytest.raises(PermissionDeniedError):
        pf.add_risk("P2", "t")
    with pytest.raises(PermissionDeniedError):
        pf.set_risk_status("R2", "Mitigating")


# ---------------- MEDIUM 10: quy tắc lương ----------------
def test_comp_rules_and_simulate_need_staff_permission(core: Any, fake_frappe: Any) -> None:
    grant(core, "mod_hrm_comp", "read", S.OWN_ONLY)
    comp = svc("hrm_comp.services.comp_service")
    with pytest.raises(PermissionDeniedError):
        comp.list_rules()
    with pytest.raises(PermissionDeniedError):
        comp.simulate_run("2026-12", [])
    grant(core, "mod_hrm_comp", "view_cost_margin", S.COMPANY_ALL)
    assert comp.list_rules() == []


# ---------------- MEDIUM 11: CORS ----------------
def test_cors_origin_exact_host() -> None:
    path = Path(__file__).resolve().parents[3] / "scripts" / "dev_live" / "util.py"
    spec = importlib.util.spec_from_file_location("dev_live_util", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ok = ("http://localhost:5210", "http://127.0.0.1:5210", "http://[::1]:5210", "http://localhost")
    bad = ("http://localhost.evil.com", "http://127.0.0.1.evil.com:5210", "http://localhostx",
           "https://localhost", "http://localhost@evil.com", "http://evil.com", "", "null")  # fmt: skip
    assert all(mod.cors_origin_allowed(o) for o in ok)
    assert not any(mod.cors_origin_allowed(o) for o in bad)
