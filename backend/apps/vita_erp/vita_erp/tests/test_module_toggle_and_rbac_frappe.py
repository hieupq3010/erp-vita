"""Bật/tắt module và RBAC theo vị trí trên Frappe + MariaDB thật.

Kiểm những gì unit test thuần không với tới: decorator `module_guard` trên API whitelisted,
`doc_events` tự bỏ qua khi module tắt, hook `has_permission` / `permission_query_conditions` cho
MỌI DocType trong DOCTYPE_MODULE (SQL chạy thật trên MariaDB), `upsert_position_role_matrix` và
`set_module` chỉ cho System Manager.

Ngữ nghĩa kỳ vọng (độc lập với rbac.py, viết lại từ quy tắc 02-rbac-and-module-toggle.md):
  OWN_ONLY: owner == user; DEPARTMENT: department của chứng từ == phòng ban của nhân viên;
  BRANCH_WAREHOUSE: branch của chứng từ == chi nhánh của nhân viên; COMPANY_ALL: tất cả;
  APPROVER_QUEUE: cho phép khi user nằm trong `pending_approvers` của phiếu duyệt (chính phiếu, hoặc
  chứng từ được phiếu trỏ tới). Bộ chứng từ dựng ở đây không có phiếu duyệt nên vẫn từ chối;
  TestEmployeeRoleAndApproverQueue kiểm riêng trường hợp có phiếu.
Nhiều phạm vi của cùng một vị trí = hợp (OR). Không có dòng ma trận = từ chối.
"""

from __future__ import annotations

import importlib
import itertools
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import frappe

from vita_erp.tests import utils as tu
from vita_erp.vita_core import frappe_api, rbac, registry
from vita_erp.vita_core.doctype_map import DOCTYPE_MODULE
from vita_erp.vita_core.errors import (
    CoreModuleLockedError,
    InvalidArgumentError,
    InvalidGrantError,
    PermissionDeniedError,
    UnknownModuleError,
    VitaError,
)

DEPT_A, DEPT_B = "VT-DEPT-A", "VT-DEPT-B"
BRANCH_A, BRANCH_B = "VT-BR-A", "VT-BR-B"
SCOPED_MODULES = tuple(sorted(set(DOCTYPE_MODULE.values())))
SCOPES = tuple(s.value for s in rbac.Scope)
FAR = datetime(2030, 1, 1, 8, 0, 0)

# Trường bắt buộc tối thiểu của từng DocType (insert bằng ignore_links, nên giá trị Link tuỳ ý).
REQUIRED: dict[str, dict[str, Any]] = {
    "Vita Approval Request": {"ref_doctype": "X", "ref_name": "Y", "requester": "Administrator"},
    "Vita Approval Delegation": {
        "delegator": "Administrator",
        "delegate": "Guest",
        "valid_from": FAR,
        "valid_to": FAR + timedelta(days=1),
    },
    "Vita Purchase Request": {"title": "t"},
    "Vita Sales Quotation": {"customer": "c"},
    "Vita Contract": {"title": "t", "party": "p"},
    "Vita Stock Reservation": {"item": "i", "qty": 1},
    "Vita Invoice Draft": {"customer": "c"},
    "Vita Price Rule": {"item": "i", "price_mode": "fixed"},
    "Vita Promotion": {"title": "t"},
    "Vita Leave Request": {
        "employee": "e",
        "leave_type": "Khác",
        "from_date": date(2030, 1, 2),
        "to_date": date(2030, 1, 2),
    },
    "Vita Leave Balance": {"employee": "e", "year": 2030},
    "Vita Checkin": {"employee": "e", "time": FAR, "lat": 10.0, "lng": 106.0},
    "Vita Geofence": {"geofence_name": "g", "lat": 10.0, "lng": 106.0, "radius_m": 100},
    "Vita Tender": {"tender_name": "t"},
    "Vita Tender Call Off": {"tender": "t", "qty": 1, "delivery_date": date(2030, 1, 2)},
    "Vita Purchase Pool": {"pool_type": "INTERNAL"},
}
LISTABLE = tuple(dt for dt in DOCTYPE_MODULE if dt in REQUIRED)  # 16 DocType có bảng riêng


def _guarded_calls() -> list[tuple[str, Any, dict[str, Any]]]:
    def fn(path: str, name: str) -> Any:
        return getattr(importlib.import_module(f"vita_erp.modules.{path}"), name)

    return [
        ("mod_approvals", fn("approvals.api.endpoints", "my_queue"), {}),
        (
            "mod_purchase",
            fn("purchase.api.endpoints", "create_request"),
            {"title": "t", "supplier": "s", "lines_json": "[]"},
        ),
        ("mod_sales", fn("sales.api.sales_api", "simulate_quotation"), {"lines": "[]"}),
        (
            "mod_contracts",
            fn("contracts.api.endpoints", "create_contract"),
            {"title": "t", "party": "p", "value": "1", "start_date": "2030-01-01"},
        ),
        (
            "mod_inventory",
            fn("inventory.api.reservation", "simulate_reserve"),
            {"item": "I", "warehouse": "W", "qty": "1"},
        ),
        ("mod_accounting", fn("accounting.api.invoice", "simulate_invoice"), {"lines_json": "[]"}),
        (
            "mod_retail",
            fn("retail.api.retail_api", "simulate_order"),
            {"customer": "C", "lines": "[]"},
        ),
        ("mod_hrm", fn("hrm.api.hrm", "my_day"), {}),
        (
            "mod_tender_moq",
            fn("tender_moq.api.tender_moq", "simulate_call_off"),
            {"tender": "T", "qty": "1"},
        ),
    ]


class TestModuleToggle(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.actor = tu.make_actor("tg-actor", grants=tu.full_grants())
        cls.plain = tu.get_or_create_user(tu.user_email("tg-plain"), roles=())

    def setUp(self) -> None:
        super().setUp()
        tu.set_module_flags(tu.modules_on())
        frappe.local.response.pop("http_status_code", None)

    # ---- API whitelisted + module_guard ----

    def test_every_module_api_is_403_when_its_module_is_disabled(self) -> None:
        for module, fn, kwargs in _guarded_calls():
            tu.set_module_flags(tu.modules_on(off=(module,)))
            frappe.local.response.pop("http_status_code", None)
            with tu.as_user(self.actor.user), self.assertRaises(frappe.PermissionError) as ctx:
                fn(**kwargs)
            self.assertIn("ERR_MODULE_DISABLED", str(ctx.exception), module)
            self.assertEqual(frappe.local.response.get("http_status_code"), 403, module)

    def test_module_api_is_not_blocked_by_guard_when_module_enabled(self) -> None:
        for module, fn, kwargs in _guarded_calls():
            with tu.as_user(self.actor.user):
                try:
                    fn(**kwargs)
                except Exception as exc:  # lỗi nghiệp vụ do tham số giả là bình thường
                    self.assertNotIn("ERR_MODULE_DISABLED", str(exc), module)

    def test_sales_simulate_works_when_enabled_and_blocks_when_disabled(self) -> None:
        from vita_erp.modules.sales.api import sales_api

        lines = json.dumps([{"qty": "2", "unit_price": "1000", "tax_rate": "10"}])
        with tu.as_user(self.actor.user):
            out = sales_api.simulate_quotation(lines)
            self.assertTrue(out["simulated"])
            self.assertEqual(Decimal(out["total"]), Decimal(2200))
            tu.set_module_flags(tu.modules_on(off=("mod_sales",)))
            with self.assertRaises(frappe.PermissionError):
                sales_api.simulate_quotation(lines)

    def test_module_api_methods_are_whitelisted(self) -> None:
        for _module, fn, _kwargs in _guarded_calls():
            frappe.is_whitelisted(fn)  # ném nếu chưa whitelisted

    def test_disabled_module_does_not_delete_data(self) -> None:
        doc = frappe.get_doc({"doctype": "Vita Contract", "title": "keep", "party": "p"})
        doc.insert(ignore_permissions=True)
        tu.set_module_flags(tu.modules_on(off=("mod_contracts",)))
        self.assertTrue(frappe.db.exists("Vita Contract", doc.name))
        tu.set_module_flags(tu.modules_on())
        self.assertTrue(frappe.db.exists("Vita Contract", doc.name))

    # ---- doc_events ----

    def test_batch_validate_hook_skips_silently_when_tender_moq_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_tender_moq",)))
        item = tu.create_item()
        batch = tu.create_batch(item, date.today() + timedelta(days=400))
        self.assertEqual(
            int(frappe.db.get_value("Batch", batch, "custom_compliance_ready") or 0), 0
        )
        tu.set_module_flags(tu.modules_on())
        doc = frappe.get_doc("Batch", batch)
        doc.save(ignore_permissions=True)
        self.assertEqual(
            int(frappe.db.get_value("Batch", batch, "custom_compliance_ready") or 0), 1
        )

    def test_batch_hook_clears_flag_when_cq_pending(self) -> None:
        item = tu.create_item()
        batch = tu.create_batch(item, date.today() + timedelta(days=400), cq="PENDING")
        self.assertEqual(
            int(frappe.db.get_value("Batch", batch, "custom_compliance_ready") or 0), 0
        )

    def _quotation_with_reservation(self) -> tuple[Any, str]:
        quote = frappe.get_doc(
            {
                "doctype": "Vita Sales Quotation",
                "customer": "c",
                "total": 0,
                "lines_json": "[]",
                "status": "Confirmed",
            }
        )
        quote.insert(ignore_permissions=True)
        row = frappe.get_doc(
            {
                "doctype": "Vita Stock Reservation",
                "item": "I",
                "warehouse": "W",
                "qty": 5,
                "lot_id": "L",
                "reserved_for": quote.name,
                "status": "RESERVED",
            }
        )
        row.insert(ignore_permissions=True)
        return quote, str(row.name)

    def _submit_and_cancel(self, quote: Any) -> None:
        quote.flags.ignore_permissions = True
        quote.submit()
        quote.cancel()

    def test_cancel_hook_releases_reservations_when_inventory_on(self) -> None:
        quote, row = self._quotation_with_reservation()
        self._submit_and_cancel(quote)
        self.assertEqual(frappe.db.get_value("Vita Stock Reservation", row, "status"), "RELEASED")

    def test_cancel_hook_is_silent_noop_when_inventory_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_inventory",)))
        quote, row = self._quotation_with_reservation()
        self._submit_and_cancel(quote)  # không được ném lỗi
        self.assertEqual(frappe.db.get_value("Vita Stock Reservation", row, "status"), "RESERVED")

    # ---- mod_core + set_module ----

    def test_mod_core_cannot_be_disabled_via_set_module(self) -> None:
        for value in (0, "0", False):
            with self.assertRaises(CoreModuleLockedError) as ctx:
                frappe_api.set_module("mod_core", value)
            self.assertEqual(ctx.exception.code, "ERR_CORE_MODULE_LOCKED")

    def test_mod_core_cannot_be_disabled_via_module_config_doc(self) -> None:
        frappe.db.savepoint("vt_core_lock")  # hook ném sau khi dòng đã chèn: hoàn tác phần chèn
        try:
            with self.assertRaises(CoreModuleLockedError):
                if frappe.db.exists(
                    "Vita Module Config", "mod_core"
                ):  # after_install đã seed hàng này
                    row = frappe.get_doc("Vita Module Config", "mod_core")
                    row.enabled = 0
                    row.save(ignore_permissions=True)
                else:
                    frappe.get_doc(
                        {"doctype": "Vita Module Config", "module_id": "mod_core", "enabled": 0}
                    ).insert(ignore_permissions=True)
        finally:
            frappe.db.rollback(save_point="vt_core_lock")

    def test_mod_core_stays_on_in_effective_state_and_bootstrap(self) -> None:
        self.assertTrue(registry.effective_state({})["mod_core"])
        with tu.as_user(self.actor.user):
            self.assertTrue(frappe_api.bootstrap()["modules"]["mod_core"])

    def test_set_module_toggles_flag_cache_and_writes_audit(self) -> None:
        out = frappe_api.set_module("mod_sales", 0)
        self.assertFalse(out["mod_sales"])
        self.assertFalse(frappe_api.requested_modules()["mod_sales"])
        out = frappe_api.set_module("mod_sales", "1")
        self.assertTrue(out["mod_sales"])
        self.assertTrue(frappe_api.requested_modules()["mod_sales"])
        audits = frappe.get_all(
            "Comment",
            filters={"reference_doctype": "Vita Module Config", "reference_name": "mod_sales"},
            pluck="content",
        )
        self.assertTrue(any("set_module" in (c or "") for c in audits))

    def test_set_module_rejects_unknown_module_and_bad_flag(self) -> None:
        with self.assertRaises(UnknownModuleError):
            frappe_api.set_module("mod_does_not_exist", 1)
        with self.assertRaises(InvalidArgumentError):
            frappe_api.set_module("mod_sales", "yes")

    def test_set_module_enforces_hard_dependencies(self) -> None:
        with self.assertRaises(VitaError):  # tender/retail đang bật, phụ thuộc inventory
            frappe_api.set_module("mod_inventory", 0)
        tu.set_module_flags(tu.modules_on(off=("mod_inventory",)))
        with self.assertRaises(VitaError):  # inventory đang tắt
            frappe_api.set_module("mod_tender_moq", 1)

    def test_non_system_manager_cannot_set_module(self) -> None:
        before = tu.snapshot_module_flags()
        for user in (self.plain, "Guest"):
            frappe.local.response.pop("http_status_code", None)
            with tu.as_user(user), self.assertRaises(PermissionDeniedError):
                frappe_api.set_module("mod_sales", 0)
            self.assertEqual(frappe.local.response.get("http_status_code"), 403)
        self.assertEqual(tu.snapshot_module_flags(), before)

    def test_system_manager_actor_can_set_module(self) -> None:
        with tu.as_user(self.actor.user):
            self.assertFalse(frappe_api.set_module("mod_sales", 0)["mod_sales"])

    def test_module_config_doc_edit_refreshes_cache(self) -> None:
        frappe_api.requested_modules()  # nạp cache
        name = frappe.db.get_value("Vita Module Config", {"module_id": "mod_accounting"})
        doc = frappe.get_doc("Vita Module Config", name)
        doc.enabled = 0
        doc.save(ignore_permissions=True)
        self.assertFalse(frappe_api.requested_modules()["mod_accounting"])


class TestUpsertPositionRoleMatrix(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.position = tu.get_or_create_designation("VT Upsert Pos")
        cls.plain = tu.get_or_create_user(tu.user_email("up-plain"), roles=())
        cls.sales_read = {"module": "mod_sales", "action": "read", "scopes": ["OWN_ONLY"]}
        cls.sales_create = {
            "module": "mod_sales",
            "action": "create",
            "scopes": ["DEPARTMENT", "OWN_ONLY"],
        }

    def setUp(self) -> None:
        super().setUp()
        tu.set_matrix(self.position, [])

    def _upsert(self, grants: list[dict[str, Any]]) -> dict[str, Any]:
        return frappe_api.upsert_position_role_matrix(self.position, json.dumps(grants))

    def _rows(self) -> int:
        return frappe.db.count("Vita Position Role Matrix", {"position": self.position})

    def test_upsert_inserts_then_is_idempotent(self) -> None:
        first = self._upsert([self.sales_read, self.sales_create])
        self.assertEqual((first["inserted"], first["updated"], first["deleted"]), (2, 0, 0))
        second = self._upsert([self.sales_read, self.sales_create])
        self.assertEqual((second["inserted"], second["updated"], second["deleted"]), (0, 0, 0))
        self.assertEqual(self._rows(), 2)

    def test_upsert_updates_scopes_and_deletes_missing_rows(self) -> None:
        self._upsert([self.sales_read, self.sales_create])
        widened = {**self.sales_read, "scopes": ["COMPANY_ALL"]}
        out = self._upsert([widened])
        self.assertEqual((out["inserted"], out["updated"], out["deleted"]), (0, 1, 1))
        grants = frappe_api._load_matrix()[self.position]
        self.assertEqual(
            {(g.module, g.action, g.scopes) for g in grants},
            {("mod_sales", "read", frozenset({rbac.Scope.COMPANY_ALL}))},
        )

    def test_upsert_empty_list_revokes_everything(self) -> None:
        self._upsert([self.sales_read])
        out = self._upsert([])
        self.assertEqual(out["deleted"], 1)
        self.assertEqual(self._rows(), 0)
        self.assertNotIn(self.position, frappe_api._load_matrix())

    def test_upsert_invalidates_matrix_cache(self) -> None:
        frappe_api._load_matrix()  # nạp cache với trạng thái rỗng
        self._upsert([self.sales_read])
        self.assertIn(self.position, frappe_api._load_matrix())

    def test_upsert_writes_audit_on_designation(self) -> None:
        self._upsert([self.sales_read])
        audits = frappe.get_all(
            "Comment",
            filters={"reference_doctype": "Designation", "reference_name": self.position},
            pluck="content",
        )
        self.assertTrue(any("upsert_position_role_matrix" in (c or "") for c in audits))

    def test_invalid_grants_are_rejected_and_change_nothing(self) -> None:
        self._upsert([self.sales_read])
        bad_payloads = [
            [{"module": "mod_sales", "action": "read", "scopes": ["NOT_A_SCOPE"]}],
            [{"module": "mod_sales", "action": "read", "scopes": []}],
            [{"module": "mod_nope", "action": "read", "scopes": ["OWN_ONLY"]}],
            [{"module": "mod_sales", "action": "fly", "scopes": ["OWN_ONLY"]}],
            [self.sales_read, self.sales_read],
            [{"module": "mod_sales", "action": "read", "scopes": ["OWN_ONLY"], "x": 1}],
        ]
        for payload in bad_payloads:
            with self.assertRaises(InvalidGrantError):
                self._upsert(payload)
        with self.assertRaises(InvalidGrantError):
            frappe_api.upsert_position_role_matrix(self.position, "{not json")
        self.assertEqual(self._rows(), 1)

    def test_unknown_position_is_rejected(self) -> None:
        with self.assertRaises(InvalidArgumentError):
            frappe_api.upsert_position_role_matrix("VT Position That Does Not Exist", "[]")

    def test_non_system_manager_is_refused(self) -> None:
        for user in (self.plain, "Guest"):
            frappe.local.response.pop("http_status_code", None)
            with tu.as_user(user), self.assertRaises(PermissionDeniedError):
                self._upsert([self.sales_read])
            self.assertEqual(frappe.local.response.get("http_status_code"), 403)
        self.assertEqual(self._rows(), 0)


class TestScopeSemantics(tu.VitaTestCase):
    """Mỗi phạm vi (và hợp phạm vi) x mọi DocType: has_permission + SQL permission_query_conditions."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.users: dict[str, tu.Actor] = {}
        for scope in SCOPES:
            cls.users[scope] = cls._actor(scope.lower(), (scope,))
        cls.users["MULTI"] = cls._actor("multi", ("OWN_ONLY", "DEPARTMENT"))
        cls.users["NO_GRANT"] = tu.make_actor(
            "sc-nogrant", department=DEPT_A, branch=BRANCH_A, grants=[]
        )
        cls.users["NO_DEPT"] = tu.make_actor(
            "sc-nodept",
            designation="VT Scope NoDept",
            grants=tu.full_grants(SCOPED_MODULES, ("DEPARTMENT", "BRANCH_WAREHOUSE"), ("read",)),
        )
        cls.docs: dict[str, dict[str, str]] = {}
        cls.meta: dict[str, tuple[str, str, str]] = {}
        cls._create_docs()

    @classmethod
    def _actor(cls, tag: str, scopes: tuple[str, ...]) -> tu.Actor:
        return tu.make_actor(
            f"sc-{tag}",
            designation=f"VT Scope {tag}",
            grants=tu.full_grants(SCOPED_MODULES, scopes, ("read",)),
            department=DEPT_A,
            branch=BRANCH_A,
        )

    @classmethod
    def _create_docs(cls) -> None:
        owner_o, owner_m = cls.users["OWN_ONLY"].user, cls.users["MULTI"].user
        cls.meta = {
            "dept_a": ("Administrator", DEPT_A, BRANCH_B),
            "br_a": ("Administrator", DEPT_B, BRANCH_A),
            "both_a": ("Administrator", DEPT_A, BRANCH_A),
            "none": ("Administrator", DEPT_B, BRANCH_B),
            "own_o": (owner_o, DEPT_B, BRANCH_B),
            "own_m": (owner_m, DEPT_B, BRANCH_B),
        }
        for dt in LISTABLE:
            cls.docs[dt] = {}
            for label, (owner, dept, branch) in cls.meta.items():
                doc = frappe.get_doc(
                    {**REQUIRED[dt], "doctype": dt, "department": dept, "branch": branch}
                )
                doc.insert(ignore_permissions=True, ignore_links=True)
                frappe.db.set_value(dt, doc.name, "owner", owner, update_modified=False)
                cls.docs[dt][label] = str(doc.name)

    def setUp(self) -> None:
        super().setUp()
        tu.set_module_flags(tu.modules_on())

    # ---- oracle độc lập ----

    def _visible_labels(self, scopes: tuple[str, ...], who: tu.Actor) -> set[str]:
        out: set[str] = set()
        for label, (owner, dept, branch) in self.meta.items():
            hit = (
                "COMPANY_ALL" in scopes
                or ("OWN_ONLY" in scopes and owner == who.user)
                or ("DEPARTMENT" in scopes and dept == DEPT_A)
                or ("BRANCH_WAREHOUSE" in scopes and branch == BRANCH_A)
            )  # APPROVER_QUEUE: không bao giờ khớp
            if hit:
                out.add(label)
        return out

    def _sql_visible(self, dt: str, user: str) -> set[str]:
        by_name = {name: label for label, name in self.docs[dt].items()}
        with tu.as_user(user):
            cond = frappe_api.permission_query_conditions(user, dt)
        query = f"select name from `tab{dt}` where name in %(names)s"  # noqa: S608
        if cond:
            query += f" and {cond}"
        rows = frappe.db.sql_list(query, {"names": tuple(by_name)})
        return {by_name[n] for n in rows}

    def _list_visible(self, dt: str, user: str) -> set[str]:
        by_name = {name: label for label, name in self.docs[dt].items()}
        with tu.as_user(user):
            rows = frappe.get_list(
                dt, filters={"name": ["in", list(by_name)]}, pluck="name", limit_page_length=0
            )
        return {by_name[n] for n in rows}

    def _perm(self, user: str, dt: str, label: str, ptype: str = "read") -> bool:
        owner, dept, branch = self.meta[label]
        stand_in = SimpleNamespace(doctype=dt, owner=owner, department=dept, branch=branch)
        with tu.as_user(user):
            return bool(frappe_api.has_permission(stand_in, user, ptype))

    # ---- danh sách (SQL thật) ----

    def test_query_conditions_sql_valid_and_exact_for_every_scope_and_doctype(self) -> None:
        for scope in (*SCOPES, "MULTI"):
            who = self.users[scope]
            scopes = ("OWN_ONLY", "DEPARTMENT") if scope == "MULTI" else (scope,)
            for dt in LISTABLE:
                self.assertEqual(
                    self._sql_visible(dt, who.user),
                    self._visible_labels(scopes, who),
                    f"{scope} / {dt}",
                )

    def test_get_list_applies_same_conditions_as_hook(self) -> None:
        for scope in (*SCOPES, "MULTI"):
            who = self.users[scope]
            scopes = ("OWN_ONLY", "DEPARTMENT") if scope == "MULTI" else (scope,)
            for dt in LISTABLE:
                self.assertEqual(
                    self._list_visible(dt, who.user),
                    self._visible_labels(scopes, who),
                    f"get_list {scope} / {dt}",
                )

    def test_no_cross_scope_leakage_for_narrow_scopes(self) -> None:
        for dt in LISTABLE:
            own = self._sql_visible(dt, self.users["OWN_ONLY"].user)
            dept = self._sql_visible(dt, self.users["DEPARTMENT"].user)
            branch = self._sql_visible(dt, self.users["BRANCH_WAREHOUSE"].user)
            self.assertEqual(own, {"own_o"}, dt)
            self.assertEqual(dept, {"dept_a", "both_a"}, dt)
            self.assertEqual(branch, {"br_a", "both_a"}, dt)

    def test_company_all_returns_empty_condition_and_all_rows(self) -> None:
        user = self.users["COMPANY_ALL"].user
        for dt in LISTABLE:
            with tu.as_user(user):
                self.assertEqual(frappe_api.permission_query_conditions(user, dt), "")
            self.assertEqual(self._sql_visible(dt, user), set(self.meta))

    def test_approver_queue_scope_sees_nothing_from_list_hook(self) -> None:
        user = self.users["APPROVER_QUEUE"].user
        for dt in LISTABLE:
            with tu.as_user(user):
                cond = frappe_api.permission_query_conditions(user, dt)
            # DocType có phiếu duyệt đi kèm lọc theo pending_approvers; còn lại không thấy dòng nào
            if "pending_approvers like" not in cond and "approver" not in cond.lower():
                self.assertEqual(cond, "1=0", dt)
            self.assertEqual(self._sql_visible(dt, user), set(), dt)

    def test_department_scope_without_department_sees_nothing(self) -> None:
        user = self.users["NO_DEPT"].user
        for dt in LISTABLE:
            self.assertEqual(self._sql_visible(dt, user), set(), dt)

    def test_deny_by_default_for_user_without_matrix_rows(self) -> None:
        user = self.users["NO_GRANT"].user
        for dt in LISTABLE:
            self.assertEqual(self._sql_visible(dt, user), set(), dt)

    def test_user_without_employee_record_sees_nothing(self) -> None:
        stray = tu.get_or_create_user(tu.user_email("sc-stray"))
        for dt in LISTABLE:
            self.assertEqual(self._sql_visible(dt, stray), set(), dt)

    # ---- has_permission cho mọi DocType, kể cả Single ----

    def test_has_permission_read_exact_for_every_scope_and_doctype(self) -> None:
        for scope in (*SCOPES, "MULTI"):
            who = self.users[scope]
            scopes = ("OWN_ONLY", "DEPARTMENT") if scope == "MULTI" else (scope,)
            visible = self._visible_labels(scopes, who)
            for dt in DOCTYPE_MODULE:
                for label in self.meta:
                    self.assertEqual(
                        self._perm(who.user, dt, label), label in visible, f"{scope}/{dt}/{label}"
                    )

    def test_has_permission_only_grants_the_actions_in_the_matrix(self) -> None:
        user = self.users["COMPANY_ALL"].user  # chỉ có read
        for dt in DOCTYPE_MODULE:
            self.assertTrue(self._perm(user, dt, "none", "read"), dt)
            for ptype in ("write", "create", "delete", "submit", "cancel", "print", "export"):
                self.assertFalse(self._perm(user, dt, "none", ptype), f"{dt}/{ptype}")

    def test_has_permission_denies_unknown_permission_type(self) -> None:
        self.assertFalse(
            self._perm(self.users["COMPANY_ALL"].user, "Vita Contract", "none", "share")
        )

    @staticmethod
    def _frappe_perm(doc: Any, ptype: str, user: str) -> bool:
        return bool(frappe.has_permission(doc.doctype, ptype, doc=doc, user=user))

    def test_frappe_has_permission_honours_ptype_through_the_real_hook_dispatch(self) -> None:
        """frappe.has_permission gọi hook qua frappe.call(doc=, ptype=, user=): tham số tên `ptype`.

        Hook phải khai báo tham số tên `ptype`: nếu Frappe lọc mất nó thì mọi hành động bị coi là
        `read` và vị trí chỉ có quyền đọc vẫn ghi được. Kỳ vọng đúng: ghi bị từ chối.
        """
        user = self.users["COMPANY_ALL"].user  # ma trận chỉ có `read`
        doc = frappe.get_doc("Vita Contract", self.docs["Vita Contract"]["none"])
        with tu.as_user(user):
            self.assertTrue(self._frappe_perm(doc, "read", user))
            self.assertFalse(self._frappe_perm(doc, "write", user))

    def test_frappe_has_permission_read_respects_scope_for_real_documents(self) -> None:
        user = self.users["OWN_ONLY"].user
        mine = frappe.get_doc("Vita Contract", self.docs["Vita Contract"]["own_o"])
        other = frappe.get_doc("Vita Contract", self.docs["Vita Contract"]["none"])
        with tu.as_user(user):
            self.assertTrue(self._frappe_perm(mine, "read", user))
            self.assertFalse(self._frappe_perm(other, "read", user))

    def test_client_get_enforces_scope_on_detail_view(self) -> None:
        """Giống GET /api/resource/<doctype>/<name>: chứng từ ngoài phạm vi bị chặn."""
        user = self.users["OWN_ONLY"].user
        mine = self.docs["Vita Contract"]["own_o"]
        other = self.docs["Vita Contract"]["none"]
        with tu.as_user(user):
            got = frappe.call("frappe.client.get", doctype="Vita Contract", name=mine)
            self.assertEqual(got["name"], mine)
            with self.assertRaises(frappe.PermissionError):
                frappe.call("frappe.client.get", doctype="Vita Contract", name=other)

    # ---- module tắt ----

    def test_disabled_module_denies_every_doctype_of_that_module(self) -> None:
        user = self.users["COMPANY_ALL"].user
        for module in SCOPED_MODULES:
            flags = tu.modules_on(off=(module,))
            tu.set_module_flags(flags)
            effective = registry.effective_state(flags)
            for dt, owner_module in DOCTYPE_MODULE.items():
                want = effective[owner_module]
                self.assertEqual(self._perm(user, dt, "none"), want, f"{module}/{dt}")
            for dt in LISTABLE:
                expected = set(self.meta) if effective[DOCTYPE_MODULE[dt]] else set()
                self.assertEqual(self._sql_visible(dt, user), expected, f"{module}/{dt}")
                with tu.as_user(user):
                    cond = frappe_api.permission_query_conditions(user, dt)
                self.assertEqual(cond == "1=0", not effective[DOCTYPE_MODULE[dt]], f"{module}/{dt}")
        tu.set_module_flags(tu.modules_on())

    # ---- thứ bậc vị trí ----

    def test_lower_position_never_exceeds_higher_position(self) -> None:
        """Cùng một người đổi vị trí thấp -> giữa -> cao: tập hành động và tập chứng từ chỉ nở ra."""
        low = tu.get_or_create_designation("VT Rank Low")
        mid = tu.get_or_create_designation("VT Rank Mid")
        high = tu.get_or_create_designation("VT Rank High")
        tu.set_matrix(low, tu.full_grants(SCOPED_MODULES, ("OWN_ONLY",), ("read",)))
        tu.set_matrix(
            mid,
            tu.full_grants(SCOPED_MODULES, ("OWN_ONLY", "DEPARTMENT"), ("read", "create", "write")),
        )
        tu.set_matrix(high, tu.full_grants(SCOPED_MODULES, ("COMPANY_ALL",)))
        who = tu.make_actor("sc-rank", designation=low, department=DEPT_A, branch=BRANCH_A)
        seen_actions: list[dict[str, set[str]]] = []
        seen_rows: list[set[str]] = []
        for position in (low, mid, high):
            frappe.db.set_value("Employee", who.employee, "designation", position)
            with tu.as_user(who.user):
                perms = frappe_api.bootstrap()["permissions"]
            seen_actions.append({m: set(a) for m, a in perms.items()})
            seen_rows.append(self._sql_visible("Vita Contract", who.user))
        for narrower, wider in itertools.pairwise(seen_actions):
            for module, actions in narrower.items():
                self.assertLessEqual(actions, wider[module], module)
        for narrower_rows, wider_rows in itertools.pairwise(seen_rows):
            self.assertLessEqual(narrower_rows, wider_rows)
        self.assertEqual(
            seen_rows[0], set()
        )  # thấp: OWN_ONLY nhưng người này không sở hữu dòng nào
        self.assertEqual(seen_rows[2], set(self.meta))

    # ---- check() + tự duyệt ----

    def test_check_blocks_self_approval_but_allows_other_owner(self) -> None:
        approver = tu.make_actor(
            "sc-approver",
            designation="VT Scope Approver",
            grants=[("mod_approvals", "approve", ("COMPANY_ALL",))],
        )
        with tu.as_user(approver.user):
            with self.assertRaises(PermissionDeniedError):
                frappe_api.check("mod_approvals", "approve", rbac.Record(owner=approver.user))
            frappe_api.check("mod_approvals", "approve", rbac.Record(owner="Administrator"))

    def test_check_rejects_guest_with_403(self) -> None:
        with tu.as_user("Guest"), self.assertRaises(PermissionDeniedError):
            frappe_api.check("mod_sales", "read")
        self.assertEqual(frappe.local.response.get("http_status_code"), 403)


class TestEmployeeRoleAndApproverQueue(tu.VitaTestCase):
    """DocPerm vai trò Employee để hook ma trận quyết định, và phạm vi APPROVER_QUEUE thật."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        if not frappe.db.exists("Role", "Employee"):
            frappe.get_doc({"doctype": "Role", "role_name": "Employee"}).insert(
                ignore_permissions=True
            )

    def test_employee_role_actor_is_decided_by_the_matrix_and_has_no_direct_write(self) -> None:
        """DocPerm Employee chỉ có read/print/export/report: ghi trực tiếp (REST /api/resource) bị
        chặn ở lớp DocPerm; mọi thay đổi đi qua service (ignore_permissions) sau khi api kiểm ma trận."""
        allowed = tu.make_actor(
            "er-allowed",
            designation="VT Emp Allowed",
            roles=("Employee",),
            grants=[
                ("mod_contracts", "create", ("OWN_ONLY",)),
                ("mod_contracts", "read", ("OWN_ONLY",)),
                ("mod_contracts", "write", ("OWN_ONLY",)),
            ],
        )
        denied = tu.make_actor(
            "er-denied", designation="VT Emp Denied", roles=("Employee",), grants=[]
        )
        values = {"doctype": "Vita Contract", "title": "t", "party": "p"}
        with tu.as_user(allowed.user):
            with self.assertRaises(frappe.PermissionError):  # DocPerm Employee không có create
                frappe.get_doc(values).insert()
            doc = frappe.get_doc(values).insert(ignore_permissions=True)  # đường service
            self.assertEqual(doc.owner, allowed.user)
            self.assertTrue(frappe.has_permission("Vita Contract", "read", doc=doc))
            self.assertFalse(  # DocPerm không có write dù ma trận cấp write
                frappe.has_permission("Vita Contract", "write", doc=doc)
            )
        with tu.as_user(denied.user):
            self.assertFalse(  # DocPerm cho đọc, ma trận (deny by default) chặn
                frappe.has_permission("Vita Contract", "read", doc=doc)
            )

    def test_has_permission_reads_owner_from_db_not_from_the_in_memory_object(self) -> None:
        owner = tu.make_actor(
            "er-owner",
            designation="VT Emp Owner",
            roles=("Employee",),
            grants=[("mod_contracts", "read", ("OWN_ONLY",))],
        )
        doc = frappe.get_doc(
            {"doctype": "Vita Contract", "title": "t", "party": "p", "owner": "x@example.com"}
        ).insert(ignore_permissions=True)
        frappe.db.set_value("Vita Contract", doc.name, "owner", "someone-else@example.com")
        with tu.as_user(owner.user):
            forged = frappe.get_doc("Vita Contract", doc.name)
            forged.owner = owner.user  # người gọi tự sửa owner trong bộ nhớ
            self.assertFalse(frappe_api.has_permission(forged, owner.user, "read"))

    def test_settings_doctypes_stay_closed_to_employee_role(self) -> None:
        user = tu.make_actor("er-settings", designation="VT Emp Settings", roles=("Employee",))
        with tu.as_user(user.user):
            for dt in ("Vita Module Config", "Vita Position Role Matrix", "Vita HRM Settings"):
                self.assertFalse(frappe.has_permission(dt, "read"), dt)

    def test_approver_queue_scope_lists_and_reads_only_requests_waiting_for_the_user(self) -> None:
        position = "VT AQ Approver"
        grants = [
            ("mod_approvals", "read", ("APPROVER_QUEUE",)),
            ("mod_approvals", "approve", ("COMPANY_ALL",)),
        ]
        first = tu.make_actor("aq-1", designation=position, roles=("Employee",), grants=grants)
        second = tu.make_actor("aq-2", designation=position, roles=("Employee",))
        requester = tu.make_actor("aq-req", grants=tu.full_grants())
        from vita_erp.modules.approvals.services import approval_service

        name = approval_service.submit(
            "Vita Purchase Request",
            tu.uid("PR"),
            Decimal(1000),
            requester.user,
            [[first.user], [second.user]],
            48,
        )

        def visible(user: str) -> list[str]:
            with tu.as_user(user):
                return list(frappe.get_list("Vita Approval Request", pluck="name"))

        def readable(user: str) -> bool:
            doc = frappe.get_doc("Vita Approval Request", name)
            with tu.as_user(user):
                return bool(frappe.has_permission(doc.doctype, "read", doc=doc, user=user))

        self.assertEqual(visible(first.user), [name])
        self.assertTrue(readable(first.user))
        self.assertEqual(visible(second.user), [])  # chưa tới lượt
        self.assertFalse(readable(second.user))
        self.assertEqual(
            frappe.db.get_value("Vita Approval Request", name, "pending_approvers"),
            f",{first.user},",
        )
        with tu.as_user(first.user):
            from vita_erp.modules.approvals.api import endpoints as approvals_api

            approvals_api.approve(name)
        self.assertEqual(visible(first.user), [])  # đã duyệt: rời hàng đợi
        self.assertEqual(
            frappe.db.get_value("Vita Approval Request", name, "pending_approvers"),
            f",{second.user},",
        )
