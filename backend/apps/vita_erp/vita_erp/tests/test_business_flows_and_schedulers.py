"""Luồng nghiệp vụ đầu-cuối bằng hàm API thật + các scheduler gọi trực tiếp (MariaDB thật).

Phủ: duyệt tuần tự / quorum / T5 / uỷ quyền, mua hàng (duyệt -> PO -> nhận từng phần), báo giá
(xác nhận giữ tồn -> huỷ trả 100% + đóng phiếu duyệt), hợp đồng + scheduler hết hạn, danh sách kiểu
/api/resource + bootstrap + health + metrics, tích luỹ phép (3 loại nhân viên).

Mọi người dùng thao tác là System Manager có Employee + Vị trí "VT Flow Full" (ma trận đủ quyền,
COMPANY_ALL) vì DocPerm của DocType Vita chỉ cấp System Manager và nhiều service insert không
ignore_permissions. Quyền theo phạm vi đã kiểm riêng ở test_module_toggle_and_rbac_frappe.py.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from unittest import mock

import frappe

from vita_erp.modules.approvals.api import endpoints as approvals_api
from vita_erp.modules.approvals.services import approval_service
from vita_erp.modules.contracts.api import endpoints as contracts_api
from vita_erp.modules.contracts.domain.lifecycle import (
    BadTransitionError as ContractBadTransition,
)
from vita_erp.modules.contracts.domain.lifecycle import InvalidContractError
from vita_erp.modules.contracts.services import contract_service
from vita_erp.modules.hrm.services import accrual_service
from vita_erp.modules.purchase.api import endpoints as purchase_api
from vita_erp.modules.purchase.domain.request import BadTransitionError as PurchaseBadTransition
from vita_erp.modules.purchase.domain.request import InvalidReceiptError
from vita_erp.modules.sales.api import sales_api
from vita_erp.modules.sales.services.quotation_service import QuotationError
from vita_erp.tests import utils as tu
from vita_erp.vita_core import frappe_api, rbac
from vita_erp.vita_core.errors import (
    ApprovalError,
    InsufficientStockError,
    InvalidArgumentError,
    ModuleDisabledError,
    NoApproverError,
    PermissionDeniedError,
)

FULL = "VT Flow Full"
APPROVAL = tu.APPROVAL_DT


def dec(value: Any) -> Decimal:
    return Decimal(str(value))


class FlowBase(tu.VitaTestCase):
    """Người dùng + cấu hình chung: staff (người yêu cầu), mgr, ceo (T5), other (người được uỷ quyền)."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.mgr = tu.make_actor("fl-mgr", designation=FULL, grants=tu.full_grants())
        cls.staff = tu.make_actor("fl-staff", designation=FULL, reports_to=cls.mgr.employee)
        cls.ceo = tu.make_actor("fl-ceo", designation=FULL)
        cls.other = tu.make_actor("fl-other", designation=FULL)

    def setUp(self) -> None:
        super().setUp()
        # FrappeTestCase chỉ hoàn tác ở cuối lớp: uỷ quyền do test trước tạo sẽ rò sang test sau
        frappe.db.delete("Vita Approval Delegation")
        tu.set_module_flags(tu.modules_on())
        tu.set_vita_settings(
            vita_default_approval_levels=[self.mgr.user, self.ceo.user],
            vita_approval_sla_hours=48,
            vita_purchase_approval_threshold="5000000",
        )

    # ---- tiện ích duyệt ----

    def submit_request(
        self, levels: list[Any], *, ref: str | None = None, sla: int = 48, who: str | None = None
    ) -> str:
        # Chữ ký API không còn nhận số tiền/cấp duyệt/SLA từ người gọi (xem test hợp đồng ở dưới):
        # test luồng dùng thẳng hàm service nội bộ để dựng các cấp tuỳ ý.
        return self._service_submit(levels, ref=ref, sla=sla, who=who)

    def _service_submit(
        self,
        levels: list[Any],
        *,
        ref: str | None = None,
        sla: int = 48,
        who: str | None = None,
        mode: str | None = None,
    ) -> str:
        return approval_service.submit(
            "Vita Purchase Request",
            ref or tu.uid("PR"),
            Decimal(1000),
            who or self.staff.user,
            levels,
            sla,
            mode,
        )

    def act(self, user: str, name: str, approve: bool = True) -> dict[str, Any]:
        with tu.as_user(user):
            return (approvals_api.approve if approve else approvals_api.reject)(name)

    def row(self, name: str) -> Any:
        return frappe.db.get_value(
            APPROVAL,
            name,
            ["status", "current_level", "audit_json", "flow_json", "ref_name"],
            as_dict=True,
        )

    def audit(self, name: str) -> list[dict[str, Any]]:
        return json.loads(self.row(name).audit_json or "[]")


class TestApprovalFlows(FlowBase):
    def test_sequential_flow_manager_then_ceo_t5(self) -> None:
        name = self.submit_request([self.mgr.user, self.ceo.user])
        self.assertEqual(self.row(name).status, "PENDING")
        with self.assertRaises(ApprovalError):  # CEO chưa tới lượt: không được nhảy cóc
            self.act(self.ceo.user, name)
        step1 = self.act(self.mgr.user, name)
        self.assertEqual((step1["status"], step1["current_level"]), ("PENDING_CEO_T5", 1))
        with self.assertRaises(ApprovalError):  # bốn mắt: một người không duyệt hai lần
            self.act(self.mgr.user, name)
        final = self.act(self.ceo.user, name)
        self.assertEqual(final["status"], "APPROVED")
        with self.assertRaises(ApprovalError):  # đã đóng
            self.act(self.ceo.user, name)

    def test_parallel_mode_with_level_quorum_via_api(self) -> None:
        levels = [{"approvers": [self.mgr.user, self.other.user], "quorum": 2}, [self.ceo.user]]
        name = self._service_submit(levels, mode="PARALLEL")
        self.assertEqual(json.loads(self.row(name).flow_json)["mode"], "PARALLEL")
        self.assertEqual(self.act(self.ceo.user, name)["status"], "PENDING")  # không cần thứ tự
        self.assertEqual(self.act(self.mgr.user, name)["status"], "PENDING")  # cấp 1 mới 1/2
        with self.assertRaises(ApprovalError):  # bốn mắt
            self.act(self.mgr.user, name)
        self.assertEqual(self.act(self.other.user, name)["status"], "APPROVED")  # đủ quorum

    def test_parallel_mode_rejects_unknown_mode(self) -> None:
        with self.assertRaises(InvalidArgumentError):
            self._service_submit([self.mgr.user], mode="RANDOM")

    def test_requester_cannot_approve_own_request(self) -> None:
        name = self.submit_request([self.mgr.user, self.ceo.user])
        with self.assertRaises(ApprovalError):
            self.act(self.staff.user, name)

    def test_requester_is_removed_from_every_level_and_cannot_be_the_only_approver(self) -> None:
        with self.assertRaises(NoApproverError):
            self.submit_request([[self.staff.user]])
        name = self.submit_request([self.mgr.user, {"approvers": [self.ceo.user, self.staff.user]}])
        flow = json.loads(self.row(name).flow_json)
        self.assertEqual(flow["levels"][-1]["approvers"], [self.ceo.user])
        self.act(self.mgr.user, name)
        with self.assertRaises(
            ApprovalError
        ):  # người tạo không bao giờ duyệt cấp cuối của chính mình
            self.act(self.staff.user, name)

    def test_same_user_cannot_approve_two_levels(self) -> None:
        name = self.submit_request([self.mgr.user, self.mgr.user])
        self.act(self.mgr.user, name)
        with self.assertRaises(ApprovalError):
            self.act(self.mgr.user, name)
        self.assertEqual(self.row(name).status, "PENDING_CEO_T5")

    def test_parallel_quorum_level_needs_both_approvers(self) -> None:
        """Cấp có quorum 2 (song song): đủ hai người mới sang cấp CEO. Service chỉ dùng chế độ tuần tự
        giữa các cấp; song song nằm trong từng cấp qua quorum."""
        name = self.submit_request(
            [{"approvers": [self.mgr.user, self.other.user], "quorum": 2}, self.ceo.user]
        )
        first = self.act(self.mgr.user, name)
        self.assertEqual((first["status"], first["current_level"]), ("PENDING", 0))
        second = self.act(self.other.user, name)
        self.assertEqual((second["status"], second["current_level"]), ("PENDING_CEO_T5", 1))
        self.assertEqual(self.act(self.ceo.user, name)["status"], "APPROVED")

    def test_reject_closes_the_flow(self) -> None:
        name = self.submit_request([self.mgr.user, self.ceo.user])
        self.assertEqual(self.act(self.mgr.user, name, approve=False)["status"], "REJECTED")
        with self.assertRaises(ApprovalError):
            self.act(self.ceo.user, name)

    def test_my_queue_lists_only_requests_waiting_for_that_user(self) -> None:
        name = self.submit_request([self.mgr.user, self.ceo.user])
        with tu.as_user(self.mgr.user):
            self.assertIn(name, [i["name"] for i in approvals_api.my_queue()["items"]])
        for user in (self.ceo.user, self.other.user, self.staff.user):
            with tu.as_user(user):
                self.assertNotIn(name, [i["name"] for i in approvals_api.my_queue()["items"]])
        self.act(self.mgr.user, name)
        with tu.as_user(self.ceo.user):
            self.assertIn(name, [i["name"] for i in approvals_api.my_queue()["items"]])

    def test_levels_resolve_direct_manager_and_role_names(self) -> None:
        role = "VT Test Director"
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        frappe.get_doc("User", self.ceo.user).add_roles(role)
        name = self.submit_request(["Direct Manager", role])
        flow = json.loads(self.row(name).flow_json)
        self.assertEqual(
            [lv["approvers"] for lv in flow["levels"]], [[self.mgr.user], [self.ceo.user]]
        )

    def test_default_levels_come_from_settings_through_the_port(self) -> None:
        from vita_erp.vita_core.ports_registry import get_ports

        with tu.as_user(self.staff.user):
            outcome = get_ports().approval.request(
                "Vita Purchase Request", tu.uid("PR"), dec(10), self.staff.user
            )
        self.assertTrue(outcome.pending and not outcome.approved)

    # ---- T5: quá SLA chỉ nhắc, không tự duyệt ----

    def _expire_sla(self, name: str) -> None:
        past = frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-5)
        frappe.db.set_value(APPROVAL, name, "sla_deadline", past)

    def _reminded_refs(self, sendmail: mock.MagicMock) -> list[str]:
        return [str(c.kwargs.get("subject", "")) for c in sendmail.call_args_list]

    def test_t5_past_sla_sends_reminder_but_never_auto_approves(self) -> None:
        ref = tu.uid("PR-T5")
        name = self.submit_request([self.ceo.user], ref=ref)  # một cấp = cấp CEO (T5) ngay từ đầu
        self.assertEqual(self.row(name).status, "PENDING_CEO_T5")
        self._expire_sla(name)
        with mock.patch("frappe.sendmail") as sendmail:
            sent = approval_service.send_sla_reminders()
            again = approval_service.send_sla_reminders()
        self.assertGreaterEqual(sent, 1)
        self.assertGreaterEqual(again, 1)
        mine = [c for c in sendmail.call_args_list if ref in str(c.kwargs.get("subject", ""))]
        self.assertEqual(len(mine), 2)
        self.assertEqual(mine[0].kwargs["recipients"], [self.ceo.user])
        after = self.row(name)
        self.assertEqual(after.status, "PENDING_CEO_T5")  # không đổi, không APPROVED
        self.assertEqual(self.audit(name), [])
        self.assertEqual(self.act(self.ceo.user, name)["status"], "APPROVED")  # vẫn chờ đúng CEO

    def test_reminder_skips_requests_not_yet_at_t5_and_non_overdue_ones(self) -> None:
        early_ref, fresh_ref = tu.uid("PR-EARLY"), tu.uid("PR-FRESH")
        early = self.submit_request([self.mgr.user, self.ceo.user], ref=early_ref)
        self._expire_sla(early)  # quá SLA nhưng còn ở cấp 1 (chưa tới CEO)
        self.submit_request([self.ceo.user], ref=fresh_ref)  # T5 nhưng chưa quá SLA
        with mock.patch("frappe.sendmail") as sendmail:
            approval_service.send_sla_reminders()
        subjects = " ".join(self._reminded_refs(sendmail))
        self.assertNotIn(early_ref, subjects)
        self.assertNotIn(fresh_ref, subjects)

    def test_t5_clock_jump_far_beyond_sla_does_not_approve_or_skip_ceo(self) -> None:
        name = self.submit_request([self.mgr.user, self.ceo.user], sla=1)
        future = frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=500)
        with mock.patch.object(approval_service, "_now", return_value=future):
            step = self.act(self.mgr.user, name)
            self.assertEqual(step["status"], "PENDING_CEO_T5")
            with self.assertRaises(ApprovalError):
                self.act(self.other.user, name)  # không phải CEO, không có uỷ quyền
        self.assertEqual(self.row(name).status, "PENDING_CEO_T5")

    # ---- Uỷ quyền có thời hạn ----

    def _delegate(
        self, delegator: str, delegate: str, start_h: float, end_h: float
    ) -> dict[str, Any]:
        now = frappe.utils.now_datetime()
        with tu.as_user(delegator):
            return approvals_api.create_delegation(
                delegate,
                str(frappe.utils.add_to_date(now, hours=start_h)),
                str(frappe.utils.add_to_date(now, hours=end_h)),
                "đi công tác",
            )

    def test_active_delegate_can_approve_t5_and_it_is_audited(self) -> None:
        name = self.submit_request([self.ceo.user])
        with tu.as_user(self.other.user):
            self.assertNotIn(name, [i["name"] for i in approvals_api.my_queue()["items"]])
        self._delegate(self.ceo.user, self.other.user, -1, 1)
        with tu.as_user(self.other.user):
            self.assertIn(name, [i["name"] for i in approvals_api.my_queue()["items"]])
        self.assertEqual(self.act(self.other.user, name)["status"], "APPROVED")
        entry = self.audit(name)[-1]
        self.assertEqual((entry["actor"], entry["acted_for"]), (self.other.user, self.ceo.user))
        self.assertTrue(entry["via_delegation"])
        with self.assertRaises(ApprovalError):  # đã APPROVED: CEO gốc không duyệt thêm
            self.act(self.ceo.user, name)

    def test_expired_or_future_delegation_gives_no_authority(self) -> None:
        name = self.submit_request([self.ceo.user])
        now = frappe.utils.now_datetime()
        frappe.get_doc(  # API từ chối cửa sổ đã qua: dựng thẳng bằng ORM để kiểm đúng việc hết hạn
            {
                "doctype": "Vita Approval Delegation",
                "delegator": self.ceo.user,
                "delegate": self.other.user,
                "valid_from": frappe.utils.add_to_date(now, hours=-3),
                "valid_to": frappe.utils.add_to_date(now, hours=-1),
            }
        ).insert(ignore_permissions=True)
        self._delegate(self.ceo.user, self.other.user, 1, 3)  # chưa tới
        with self.assertRaises(ApprovalError):
            self.act(self.other.user, name)
        self.assertEqual(self.row(name).status, "PENDING_CEO_T5")

    def test_delegation_validation(self) -> None:
        with self.assertRaises(ApprovalError):  # tự uỷ quyền cho mình
            self._delegate(self.ceo.user, self.ceo.user, -1, 1)
        with self.assertRaises(ApprovalError):  # cửa sổ rỗng
            self._delegate(self.ceo.user, self.other.user, 2, 1)

    def test_delegate_cannot_act_for_the_requester(self) -> None:
        """Người yêu cầu uỷ quyền cho `other`: other không thành người duyệt phiếu của chính staff."""
        name = self.submit_request([self.mgr.user, self.ceo.user])
        self._delegate(self.staff.user, self.other.user, -1, 1)
        with self.assertRaises(ApprovalError):
            self.act(self.other.user, name)

    def test_api_is_blocked_when_approvals_module_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals",)))
        with tu.as_user(self.staff.user), self.assertRaises(frappe.PermissionError):
            approvals_api.submit_for_approval("Vita Purchase Request", "Y")

    # ---- hợp đồng API gửi duyệt (người gọi không điều khiển nội dung phiếu) ----

    def _pending_purchase(self, owner: str | None = None) -> str:
        """Phiếu mua đang chờ duyệt (tổng 7.500.000) do `owner` sở hữu, dựng thẳng bằng ORM."""
        who = owner or self.staff.user
        with tu.as_user(who):
            doc = frappe.get_doc(
                {
                    "doctype": "Vita Purchase Request",
                    "title": "t",
                    "supplier": "NCC",
                    "status": "Pending Approval",
                    "total": "7500000",
                    "lines_json": "[]",
                }
            ).insert(ignore_permissions=True)
        return str(doc.name)

    def test_api_takes_amount_and_levels_from_document_and_settings(self) -> None:
        ref = self._pending_purchase()
        with tu.as_user(self.staff.user):
            name = str(approvals_api.submit_for_approval("Vita Purchase Request", ref)["name"])
        row = frappe.db.get_value(
            APPROVAL, name, ["amount", "requester", "flow_json"], as_dict=True
        )
        self.assertEqual((dec(row.amount), row.requester), (dec("7500000"), self.staff.user))
        levels = [lv["approvers"] for lv in json.loads(row.flow_json)["levels"]]
        self.assertEqual(levels, [[self.mgr.user], [self.ceo.user]])

    def test_api_ignores_extra_caller_supplied_arguments_and_rejects_duplicates(self) -> None:
        import inspect

        params = inspect.signature(approvals_api.submit_for_approval).parameters
        self.assertEqual(list(params), ["ref_doctype", "ref_name"])
        ref = self._pending_purchase()
        with tu.as_user(self.staff.user):
            approvals_api.submit_for_approval("Vita Purchase Request", ref)
            with self.assertRaises(frappe.ValidationError) as ctx:
                approvals_api.submit_for_approval("Vita Purchase Request", ref)
        self.assertIn("ERR_DUPLICATE_APPROVAL", str(ctx.exception))
        self.assertEqual(frappe.local.response.get("http_status_code"), 409)

    def test_api_refuses_doctype_outside_allowlist_and_foreign_documents(self) -> None:
        with tu.as_user(self.staff.user), self.assertRaises(frappe.ValidationError):
            approvals_api.submit_for_approval("User", self.mgr.user)
        ref = self._pending_purchase(self.mgr.user)  # chứng từ của người khác, staff không có quyền
        scoped = tu.make_actor(
            "fl-scoped",
            designation="VT Scoped Submitter",
            grants=[
                ("mod_approvals", "create", ("OWN_ONLY",)),
                ("mod_purchase", "submit", ("OWN_ONLY",)),
            ],
        )
        with tu.as_user(scoped.user), self.assertRaises(frappe.PermissionError):
            approvals_api.submit_for_approval("Vita Purchase Request", ref)


class TestPurchaseFlow(FlowBase):
    def _create(self, qty: str = "10", price: str = "1000000") -> str:
        lines = json.dumps([{"qty": qty, "unit_price": price}])
        with tu.as_user(self.staff.user):
            return str(purchase_api.create_request("Mua thử", "NCC", lines)["name"])

    def _submit(self, name: str) -> dict[str, Any]:
        with tu.as_user(self.staff.user):
            return purchase_api.submit_request(name)

    def _approval_of(self, name: str) -> str:
        rows = frappe.get_all(
            APPROVAL,
            filters={"ref_doctype": "Vita Purchase Request", "ref_name": name},
            pluck="name",
        )
        self.assertEqual(len(rows), 1)
        return str(rows[0])

    def _status(self, name: str) -> str:
        return str(frappe.db.get_value("Vita Purchase Request", name, "status"))

    def test_large_request_approval_then_po_then_partial_and_full_receipt(self) -> None:
        name = self._create("10", "1000000")  # 10.000.000 >= ngưỡng 5.000.000
        self.assertEqual(self._status(name), "Draft")
        self.assertEqual(self._submit(name)["status"], "Pending Approval")
        req = self._approval_of(name)
        self.act(self.mgr.user, req)
        self.assertEqual(self.act(self.ceo.user, req)["status"], "APPROVED")
        # kết quả duyệt đã tự chuyển sang yêu cầu mua hàng qua hook vita_approval_handlers
        self.assertEqual(self._status(name), "Approved")
        with tu.as_user(self.staff.user):
            po = purchase_api.create_po(name, " PO-VT-1 ")
            self.assertEqual((po["status"], po["po_reference"]), ("PO Created", "PO-VT-1"))
            part = purchase_api.mark_received(name, "4")
            self.assertEqual(part["status"], "Partially Received")
            self.assertEqual((dec(part["received_qty"]), dec(part["ordered_qty"])), (4, 10))
            with self.assertRaises(InvalidReceiptError):  # 4 + 7 > 10
                purchase_api.mark_received(name, "7")
            again = purchase_api.mark_received(name, "3")
            self.assertEqual(
                (again["status"], dec(again["received_qty"])), ("Partially Received", 7)
            )
            done = purchase_api.mark_received(name)  # nhận nốt
            self.assertEqual((done["status"], dec(done["received_qty"])), ("Completed", 10))
            with self.assertRaises(InvalidReceiptError):
                purchase_api.mark_received(name)
            with self.assertRaises(PurchaseBadTransition):  # đã nhận hàng: không huỷ
                purchase_api.cancel_request(name, "muộn")

    def test_approval_result_is_propagated_to_purchase_request(self) -> None:
        """Phiếu duyệt APPROVED tự chuyển Vita Purchase Request sang Approved (hook
        vita_approval_handlers), không cần gọi request_service.finalize bằng tay."""
        name = self._create("10", "1000000")
        self._submit(name)
        req = self._approval_of(name)
        self.act(self.mgr.user, req)
        self.assertEqual(self._status(name), "Pending Approval")  # mới xong cấp 1
        self.act(self.ceo.user, req)
        self.assertEqual(self._status(name), "Approved")

    def test_approval_cancel_does_not_break_the_cancelled_request(self) -> None:
        """Huỷ yêu cầu đóng phiếu duyệt (CANCELLED) mà handler không ép trạng thái về Rejected."""
        name = self._create("10", "1000000")
        self._submit(name)
        with tu.as_user(self.staff.user):
            purchase_api.cancel_request(name, "đổi ý")
        self.assertEqual(self._status(name), "Cancelled")

    def test_small_request_skips_approval(self) -> None:
        name = self._create("1", "1000000")  # 1.000.000 < ngưỡng
        self.assertEqual(self._submit(name)["status"], "Approved")
        self.assertEqual(
            frappe.db.count(APPROVAL, {"ref_doctype": "Vita Purchase Request", "ref_name": name}), 0
        )

    def test_threshold_boundary_is_inclusive(self) -> None:
        name = self._create("5", "1000000")  # đúng 5.000.000: phải qua duyệt
        self.assertEqual(self._submit(name)["status"], "Pending Approval")

    def test_approvals_module_off_falls_back_to_direct_approval(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals",)))
        name = self._create("10", "1000000")
        self.assertEqual(self._submit(name)["status"], "Approved")
        self.assertEqual(frappe.db.count(APPROVAL, {"ref_name": name}), 0)

    def test_reject_then_reopen(self) -> None:
        name = self._create()
        self._submit(name)
        self.act(self.mgr.user, self._approval_of(name), approve=False)
        self.assertEqual(self._status(name), "Rejected")  # hook handler đã chuyển trạng thái
        with tu.as_user(self.staff.user):
            self.assertEqual(purchase_api.reopen_request(name)["status"], "Draft")

    def test_cancel_closes_open_approval_and_is_idempotent(self) -> None:
        name = self._create()
        self._submit(name)
        req = self._approval_of(name)
        with tu.as_user(self.staff.user):
            out = purchase_api.cancel_request(name, "không cần nữa")
            self.assertEqual((out["status"], out["approvals_closed"]), ("Cancelled", 1))
            self.assertEqual(self.row(req).status, "REJECTED")
            self.assertTrue(self.audit(req)[-1]["cancelled"])
            again = purchase_api.cancel_request(name, "lần hai")
            self.assertEqual((again["status"], again["approvals_closed"]), ("Cancelled", 0))

    def test_illegal_transitions_are_rejected(self) -> None:
        name = self._create()
        with tu.as_user(self.staff.user):
            with self.assertRaises(PurchaseBadTransition):
                purchase_api.create_po(name)  # Draft -> PO Created không hợp lệ
            self._submit(name)
            with self.assertRaises(PurchaseBadTransition):
                purchase_api.submit_request(name)  # đã gửi


class TestQuotationFlow(FlowBase):
    def _stock(self, qty: int) -> tuple[str, str]:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        batch = tu.create_batch(item, date.today() + timedelta(days=500))
        tu.add_stock(item, wh, batch, qty)
        return item, wh

    def _quote(self, item: str | None = None, wh: str = "", qty: int = 30) -> str:
        row: dict[str, Any] = {"qty": qty, "unit_price": 1000, "tax_rate": 10}
        if item:
            row.update({"item": item, "warehouse": wh})
        with tu.as_user(self.staff.user):
            return str(sales_api.create_quotation("Khách A", [row])["name"])

    def _status(self, name: str) -> str:
        return str(frappe.db.get_value("Vita Sales Quotation", name, "status"))

    def _approved_quote(self, item: str | None = None, wh: str = "", qty: int = 30) -> str:
        name = self._quote(item, wh, qty)
        with tu.as_user(self.staff.user):
            self.assertEqual(sales_api.submit_quotation(name)["status"], "Approved")
        return name

    def test_confirm_reserves_stock_and_cancel_releases_everything(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals",)))  # đi thẳng luồng xác nhận
        item, wh = self._stock(100)
        name = self._approved_quote(item, wh, 30)
        with tu.as_user(self.staff.user):
            self.assertEqual(sales_api.confirm_quotation(name)["status"], "Confirmed")
            self.assertEqual(tu.reserved_total(item), 30)
            rows = tu.reservation_rows(name)
            self.assertEqual([r.status for r in rows], ["RESERVED"])
            out = sales_api.cancel_quotation(name)
            self.assertEqual((out["status"], out["released"]), ("Cancelled", len(rows)))
            self.assertEqual(tu.reserved_total(item), 0)  # trả đủ 100%
            self.assertEqual(tu.reserved_total(item, "RELEASED"), 30)
            again = sales_api.cancel_quotation(name)  # huỷ lặp: không lỗi, không đổi tồn
            self.assertEqual((again["released"], again["approvals_closed"]), (0, 0))
        self.assertEqual(self._status(name), "Cancelled")

    def test_insufficient_stock_blocks_confirmation_without_partial_reservation(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals",)))
        item, wh = self._stock(50)
        first = self._approved_quote(item, wh, 30)
        second = self._approved_quote(item, wh, 30)
        with tu.as_user(self.staff.user):
            sales_api.confirm_quotation(first)
            with self.assertRaises(InsufficientStockError):
                sales_api.confirm_quotation(second)
        self.assertEqual(tu.reserved_total(item), 30)
        self.assertEqual(self._status(second), "Approved")  # trạng thái không đổi
        self.assertEqual(tu.reservation_rows(second), [])

    def test_confirm_stock_lines_with_inventory_off_is_refused_but_service_only_is_ok(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals", "mod_inventory")))
        item, wh = self._stock(10)
        stock_quote = self._approved_quote(item, wh, 5)
        service_quote = self._approved_quote(None, "", 1)
        with tu.as_user(self.staff.user):
            with self.assertRaises(ModuleDisabledError):
                sales_api.confirm_quotation(stock_quote)
            self.assertEqual(sales_api.confirm_quotation(service_quote)["status"], "Confirmed")

    def test_cancel_closes_the_open_approval_request(self) -> None:
        name = self._quote()
        with tu.as_user(self.staff.user):
            self.assertEqual(sales_api.submit_quotation(name)["status"], "Pending Approval")
            req = frappe.get_all(APPROVAL, filters={"ref_name": name}, pluck="name")
            self.assertEqual(len(req), 1)
            self.assertEqual(self.row(req[0]).status, "PENDING")
            out = sales_api.cancel_quotation(name)
            self.assertEqual((out["status"], out["approvals_closed"]), ("Cancelled", 1))
            self.assertEqual(self.row(req[0]).status, "REJECTED")
            self.assertTrue(self.audit(req[0])[-1]["cancelled"])
            self.assertEqual(sales_api.cancel_quotation(name)["approvals_closed"], 0)

    def test_totals_tax_exclusive_and_inclusive_match_decimal_rules(self) -> None:
        line = [{"qty": "3", "unit_price": "1000", "tax_rate": "10"}]
        with tu.as_user(self.staff.user):
            exclusive = sales_api.simulate_quotation(line, 0)
            inclusive = sales_api.simulate_quotation(line, 1)
        self.assertEqual((dec(exclusive["net"]), dec(exclusive["total"])), (3000, 3300))
        self.assertEqual(dec(inclusive["total"]), 3000)
        self.assertEqual(dec(inclusive["net"]) + dec(inclusive["tax"]), 3000)

    def test_below_cost_price_needs_override_price_permission(self) -> None:
        item, wh = self._stock(5)
        frappe.db.set_value("Item", item, "valuation_rate", 100)
        limited = tu.make_actor(
            tu.uid("fl-limited"),
            designation=tu.uid("VT Limited"),
            grants=tu.full_grants(["mod_sales"], actions=("read", "create", "write")),
        )
        row = [{"item": item, "warehouse": wh, "qty": 1, "unit_price": 50}]
        with tu.as_user(limited.user), self.assertRaises(QuotationError):
            sales_api.create_quotation("Khách B", row)
        with tu.as_user(self.staff.user):  # có override_price
            self.assertEqual(sales_api.create_quotation("Khách B", row)["status"], "Draft")


class TestContractFlow(FlowBase):
    def setUp(self) -> None:
        super().setUp()
        self.today = (
            frappe.utils.getdate()
        )  # cùng nguồn "hôm nay" với service (múi giờ site), tránh lệch ngày quanh nửa đêm

    def _create(self, start: int = -10, end: int | None = 30) -> str:
        with tu.as_user(self.staff.user):
            out = contracts_api.create_contract(
                "HĐ thử",
                "Đối tác",
                "1000000",
                (self.today + timedelta(days=start)).isoformat(),
                None if end is None else (self.today + timedelta(days=end)).isoformat(),
            )
        return str(out["name"])

    def _status(self, name: str) -> str:
        return str(frappe.db.get_value("Vita Contract", name, "status"))

    def _activate(self, name: str) -> None:
        with tu.as_user(self.staff.user):
            contracts_api.activate_contract(name)

    def _set_end(self, name: str, offset: int) -> None:
        frappe.db.set_value("Vita Contract", name, "end_date", self.today + timedelta(days=offset))

    def test_lifecycle_draft_active_terminated(self) -> None:
        name = self._create()
        self.assertEqual(self._status(name), "Draft")
        with tu.as_user(self.staff.user):
            self.assertEqual(contracts_api.activate_contract(name)["status"], "Active")
            self.assertEqual(contracts_api.terminate_contract(name)["status"], "Terminated")
            with self.assertRaises(ContractBadTransition):
                contracts_api.terminate_contract(name)
            with self.assertRaises(ContractBadTransition):
                contracts_api.activate_contract(name)

    def test_validation_rules(self) -> None:
        with self.assertRaises(InvalidContractError):
            self._create(start=10, end=5)  # kết thúc trước bắt đầu
        with tu.as_user(self.staff.user), self.assertRaises(InvalidContractError):
            contracts_api.create_contract("t", "p", "-1", self.today.isoformat())
        name = self._create(start=-30, end=-1)
        with tu.as_user(self.staff.user), self.assertRaises(InvalidContractError):
            contracts_api.activate_contract(name)  # đã quá hạn

    def test_scheduler_expires_only_active_contracts_past_end_date(self) -> None:
        past, today_end, future, draft = (self._create() for _ in range(4))
        for name in (past, today_end, future):
            self._activate(name)
        self._set_end(past, -1)
        self._set_end(today_end, 0)  # tính trọn ngày: hôm nay chưa hết hạn
        self._set_end(draft, -5)  # Draft quá hạn: scheduler không đụng
        self.assertGreaterEqual(contract_service.expire_due_contracts(), 1)
        self.assertEqual(self._status(past), "Expired")
        self.assertEqual(self._status(today_end), "Active")
        self.assertEqual(self._status(future), "Active")
        self.assertEqual(self._status(draft), "Draft")
        contract_service.expire_due_contracts()  # chạy lại: vẫn Expired, không lỗi
        self.assertEqual(self._status(past), "Expired")

    def test_scheduler_ignores_contracts_without_end_date(self) -> None:
        name = self._create(end=None)
        self._activate(name)
        contract_service.expire_due_contracts()
        self.assertEqual(self._status(name), "Active")

    def test_manual_expiry_requires_reason_audits_and_is_idempotent(self) -> None:
        name = self._create()
        self._activate(name)
        with tu.as_user(self.staff.user):
            with self.assertRaises(InvalidArgumentError):
                contracts_api.expire_contract_manually(name, "   ")
            out = contracts_api.expire_contract_manually(name, "đối tác đề nghị kết thúc sớm")
            self.assertEqual((out["status"], out["changed"]), ("Expired", True))
            again = contracts_api.expire_contract_manually(name, "lần hai")
            self.assertEqual((again["status"], again["changed"]), ("Expired", False))
        audits = frappe.get_all(
            "Comment",
            filters={"reference_doctype": "Vita Contract", "reference_name": name},
            pluck="content",
        )
        self.assertEqual(sum("expire_contract_manually" in (c or "") for c in audits), 1)

    def test_manual_expiry_of_draft_is_refused(self) -> None:
        name = self._create()
        with tu.as_user(self.staff.user), self.assertRaises(ContractBadTransition):
            contracts_api.expire_contract_manually(name, "sai trạng thái")

    def test_manual_expiry_needs_lock_unlock_permission(self) -> None:
        name = self._create()
        self._activate(name)
        weak = tu.make_actor(
            tu.uid("fl-weak"),
            designation=tu.uid("VT Weak"),
            grants=tu.full_grants(["mod_contracts"], actions=("read", "write")),
        )
        with tu.as_user(weak.user), self.assertRaises(PermissionDeniedError):
            contracts_api.expire_contract_manually(name, "không có quyền")
        self.assertEqual(self._status(name), "Active")


class TestListBootstrapHealthMetrics(FlowBase):
    def _contract(self, tag: str, user: str) -> str:
        with tu.as_user(user):
            out = contracts_api.create_contract(tag, "P", "1", date.today().isoformat())
        return str(out["name"])

    def _list(self, user: str, tag: str) -> list[str]:
        with tu.as_user(user):
            rows = frappe.call(
                "frappe.client.get_list",
                doctype="Vita Contract",
                fields=["name", "title"],
                filters={"title": ["like", f"{tag}%"]},
                limit_page_length=50,
            )
        return sorted(r["name"] for r in rows)

    def test_resource_style_list_respects_data_scope(self) -> None:
        tag = tu.uid("LST")
        own = tu.make_actor(
            tu.uid("ls-own"),
            designation=tu.uid("VT OwnOnly"),
            grants=[
                ("mod_contracts", "read", ("OWN_ONLY",)),
                ("mod_contracts", "create", ("COMPANY_ALL",)),
            ],
        )
        nobody = tu.make_actor(tu.uid("ls-none"), designation=tu.uid("VT Nobody"), grants=[])
        by_staff = self._contract(f"{tag}-staff", self.staff.user)
        by_own = self._contract(f"{tag}-own", own.user)
        self.assertEqual(self._list(self.staff.user, tag), sorted([by_staff, by_own]))
        self.assertEqual(self._list(own.user, tag), [by_own])  # không đọc chéo
        self.assertEqual(self._list(nobody.user, tag), [])  # deny by default
        tu.set_module_flags(tu.modules_on(off=("mod_contracts",)))
        self.assertEqual(self._list(self.staff.user, tag), [])  # tắt module = ẩn danh sách

    def test_resource_style_detail_respects_scope_and_module_flag(self) -> None:
        tag = tu.uid("DET")
        own = tu.make_actor(
            tu.uid("dt-own"),
            designation=tu.uid("VT OwnOnly"),
            grants=[("mod_contracts", "read", ("OWN_ONLY",))],
        )
        foreign = self._contract(f"{tag}-staff", self.staff.user)
        with tu.as_user(own.user), self.assertRaises(frappe.PermissionError):
            frappe.call("frappe.client.get", doctype="Vita Contract", name=foreign)
        with tu.as_user(self.staff.user):
            self.assertEqual(
                frappe.call("frappe.client.get", doctype="Vita Contract", name=foreign)["name"],
                foreign,
            )
        tu.set_module_flags(tu.modules_on(off=("mod_contracts",)))
        with tu.as_user(self.staff.user), self.assertRaises(frappe.PermissionError):
            frappe.call("frappe.client.get", doctype="Vita Contract", name=foreign)

    def test_bootstrap_payload_keys_and_content(self) -> None:
        with tu.as_user(self.staff.user):
            out = frappe_api.bootstrap()
        self.assertEqual(
            set(out),
            {"modules", "permissions", "request_id", "canary", "user", "position", "settings"},
        )
        self.assertEqual(out["user"], self.staff.user)
        self.assertEqual(out["position"], [FULL])
        self.assertTrue(out["modules"]["mod_core"])
        self.assertEqual(set(out["permissions"]), {m for m, on in out["modules"].items() if on})
        for module, actions in out["permissions"].items():
            want = (
                set() if module == "mod_core" else set(rbac.ACTIONS)
            )  # core không có dòng ma trận
            self.assertEqual(set(actions), want, module)
        self.assertEqual(dec(out["settings"]["purchase_approval_threshold"]), 5000000)
        self.assertEqual(set(out["canary"]), {"percent", "in_canary"})
        self.assertTrue(out["canary"]["in_canary"])
        self.assertEqual(len(out["request_id"]), 32)

    def test_bootstrap_hides_disabled_modules_and_grants_nothing_without_position(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_sales",)))
        plain = tu.get_or_create_user(tu.user_email(tu.uid("bs-plain")))
        with tu.as_user(plain):
            out = frappe_api.bootstrap()
        self.assertFalse(out["modules"]["mod_sales"])
        self.assertNotIn("mod_sales", out["permissions"])
        self.assertEqual(out["position"], [])
        self.assertTrue(all(actions == [] for actions in out["permissions"].values()))

    def test_bootstrap_guest_gets_no_config(self) -> None:
        # Khách: 200 {guest: True} để SPA hiện màn đăng nhập, không lộ module/quyền.
        with tu.as_user("Guest"):
            self.assertEqual(frappe_api.bootstrap(), {"guest": True})

    def test_health_authenticated_and_guest(self) -> None:
        out = frappe_api.health()
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["checks"]["db"])
        self.assertTrue(out["checks"]["redis"])
        self.assertTrue(out["checks"]["module_registry"])
        self.assertIn("mod_core", out["active_modules"])
        with tu.as_user("Guest"):
            self.assertEqual(frappe_api.health(), {"status": "ok"})

    def _metrics(self, user: str, header: str | None) -> dict[str, Any]:
        with tu.as_user(user), mock.patch("frappe.get_request_header", return_value=header):
            return frappe_api.metrics()

    def test_metrics_allowed_for_system_manager(self) -> None:
        out = self._metrics("Administrator", None)
        self.assertEqual(out["scope"], "worker")
        self.assertIn("requests", out)
        self.assertIn("mod_core", out["active_modules"])

    def test_metrics_token_rules(self) -> None:
        plain = tu.get_or_create_user(tu.user_email(tu.uid("mt-plain")), roles=())
        with tu.temp_conf(vita_metrics_token="tok-vita-1"):
            self.assertIn("requests", self._metrics(plain, "tok-vita-1"))
            self.assertIn("requests", self._metrics("Guest", "tok-vita-1"))
            for wrong in ("tok-vita-2", "", None):
                frappe.local.response.pop("http_status_code", None)
                with self.assertRaises(frappe.PermissionError):
                    self._metrics(plain, wrong)
                self.assertEqual(frappe.local.response.get("http_status_code"), 403)

    def test_metrics_denied_when_no_token_configured(self) -> None:
        plain = tu.get_or_create_user(tu.user_email(tu.uid("mt-open")), roles=())
        with tu.temp_conf(vita_metrics_token=""):
            for header in (None, "", "anything"):
                with self.assertRaises(frappe.PermissionError):
                    self._metrics(plain, header)
            with self.assertRaises(frappe.PermissionError):
                self._metrics("Guest", "anything")


class TestHrmAccrualScheduler(FlowBase):
    YEAR = 2026
    JUNE = date(2026, 6, 15)  # các tháng đã trọn: 1..5
    MARCH = date(2026, 3, 15)  # các tháng đã trọn: 1..2

    def _emp(self, designation: str = FULL, **kw: Any) -> tu.Actor:
        return tu.make_actor(tu.uid("hr"), designation=designation, **kw)

    def _balance(self, emp: tu.Actor, year: int | None = None) -> Any:
        return frappe.db.get_value(
            "Vita Leave Balance",
            {"employee": emp.employee, "year": year or self.YEAR},
            [
                "accrued_ytd",
                "carryover",
                "approved_used",
                "pending_reserved",
                "exempt_from_checkin",
            ],
            as_dict=True,
        )

    def _count_rows(self, emp: tu.Actor) -> int:
        return frappe.db.count("Vita Leave Balance", {"employee": emp.employee, "year": self.YEAR})

    def test_normal_employee_without_checkins_accrues_nothing(self) -> None:
        emp = self._emp()
        self.assertGreaterEqual(accrual_service.recompute_leave_balances(self.JUNE), 1)
        row = self._balance(emp)
        self.assertEqual(dec(row.accrued_ytd), 0)  # không chấm công: tỷ lệ công < 50% mọi tháng
        self.assertEqual(int(row.exempt_from_checkin), 0)

    def test_exempt_designation_accrues_full_months(self) -> None:
        emp = self._emp(tu.get_or_create_designation("Giám đốc"))
        accrual_service.recompute_leave_balances(self.JUNE)
        row = self._balance(emp)
        # thâm niên 6 năm: 12 + 1*(6//5) = 13 ngày; 5 tháng trọn => 13*5/12 = 5.42
        self.assertAlmostEqual(float(row.accrued_ytd), 5.42, places=2)
        self.assertEqual(int(row.exempt_from_checkin), 1)

    def test_recompute_is_idempotent_with_one_row_per_year(self) -> None:
        emp = self._emp(tu.get_or_create_designation("CEO"))
        accrual_service.recompute_leave_balances(self.JUNE)
        first = self._balance(emp)
        accrual_service.recompute_leave_balances(self.JUNE)
        self.assertEqual(self._count_rows(emp), 1)
        self.assertEqual(dec(self._balance(emp).accrued_ytd), dec(first.accrued_ytd))

    def test_returns_zero_and_writes_nothing_when_hrm_module_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_hrm",)))
        emp = self._emp()
        self.assertEqual(accrual_service.recompute_leave_balances(self.JUNE), 0)
        self.assertIsNone(self._balance(emp))

    def test_probation_months_count_only_after_confirmation(self) -> None:
        exempt = tu.get_or_create_designation("Phó giám đốc")
        unconfirmed = self._emp(exempt, confirmed=date(2026, 12, 1))
        confirmed = self._emp(exempt, confirmed=date(2026, 6, 1))
        accrual_service.recompute_leave_balances(self.JUNE)
        self.assertEqual(dec(self._balance(unconfirmed).accrued_ytd), 0)
        self.assertAlmostEqual(float(self._balance(confirmed).accrued_ytd), 5.42, places=2)

    def test_approved_business_trip_counts_as_worked_days(self) -> None:
        emp = self._emp()
        accrual_service.recompute_leave_balances(self.MARCH)
        self.assertEqual(dec(self._balance(emp).accrued_ytd), 0)
        with tu.as_user(emp.user):
            trip = approvals_api.submit_business_trip("2026-01-01", "2026-02-28")["name"]
        accrual_service.recompute_leave_balances(self.MARCH)
        self.assertEqual(dec(self._balance(emp).accrued_ytd), 0)  # chưa duyệt: chưa tính
        self.act(self.mgr.user, trip)
        accrual_service.recompute_leave_balances(self.MARCH)
        self.assertEqual(dec(self._balance(emp).accrued_ytd), 0)  # mới duyệt cấp 1
        self.assertEqual(self.act(self.ceo.user, trip)["status"], "APPROVED")
        accrual_service.recompute_leave_balances(self.MARCH)
        # 2 tháng đủ công do công tác: 13*2/12 = 2.17
        self.assertAlmostEqual(float(self._balance(emp).accrued_ytd), 2.17, places=2)

    def test_business_trip_ticket_is_typed_and_dated(self) -> None:
        emp = self._emp()
        with tu.as_user(emp.user):
            name = approvals_api.submit_business_trip("2026-01-05", "2026-01-07")["name"]
        row = frappe.db.get_value(
            APPROVAL, name, ["ticket_type", "trip_from", "trip_to", "requester"], as_dict=True
        )
        self.assertEqual(row.ticket_type, "BUSINESS_TRIP")
        self.assertEqual((str(row.trip_from), str(row.trip_to)), ("2026-01-05", "2026-01-07"))
        self.assertEqual(row.requester, emp.user)

    def test_carry_over_is_capped_at_five_and_kept_until_end_of_march(self) -> None:
        emp = self._emp()
        self._previous_year_row(emp, accrued=12, used=3)  # còn 9 -> chuyển tối đa 5
        accrual_service.recompute_leave_balances(self.MARCH)
        self.assertEqual(dec(self._balance(emp).carryover), 5)

    def test_carry_over_expires_after_march_31_when_unused(self) -> None:
        emp = self._emp()
        self._previous_year_row(emp, accrued=12, used=3)
        accrual_service.recompute_leave_balances(self.JUNE)
        self.assertEqual(dec(self._balance(emp).carryover), 0)

    def test_balance_invariant_never_negative(self) -> None:
        emps = [self._emp(), self._emp(tu.get_or_create_designation("CEO"))]
        accrual_service.recompute_leave_balances(self.JUNE)
        for emp in emps:
            b = self._balance(emp)
            total = (
                dec(b.carryover)
                + dec(b.accrued_ytd)
                - dec(b.approved_used)
                - dec(b.pending_reserved)
            )
            self.assertGreaterEqual(total, 0)

    def _previous_year_row(self, emp: tu.Actor, *, accrued: int, used: int) -> None:
        frappe.get_doc(
            {
                "doctype": "Vita Leave Balance",
                "employee": emp.employee,
                "year": self.YEAR - 1,
                "carryover": 0,
                "accrued_ytd": accrued,
                "approved_used": used,
                "pending_reserved": 0,
            }
        ).insert(ignore_permissions=True, ignore_links=True)
