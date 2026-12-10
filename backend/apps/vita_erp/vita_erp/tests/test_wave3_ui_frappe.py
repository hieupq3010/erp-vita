"""Wave 3.2 trên Frappe + MariaDB thật (chạy ở CI bằng `bench run-tests`; môi trường local không có bench).

Ba tính năng, mỗi tính năng một lớp test:
  1. Chính sách nội bộ: nội dung HTML được làm sạch ở server, publish khóa phiên bản, xác nhận đọc idempotent và
     theo vị trí, báo cáo đã đọc, nhân viên thường không gọi được API soạn/báo cáo.
  2. Mô phỏng thu nhập: cần `view_cost_margin`, không ghi bất kỳ bản ghi nào (kể cả khi kèm quy tắc nháp).
  3. Nhập sao kê: Dry-Run không ghi, ghi sổ giữ bất biến số dư, nhập lại cùng tệp không đổi gì, chi vượt quỹ bị
     chặn trước khi ghi dòng nào.
  4. Hóa đơn điện tử: vòng đời lập -> phát hành -> điều chỉnh -> thay thế (liên kết hóa đơn gốc) -> hủy có biên bản,
     nhật ký truyền nhận CQT, PDF/XML offline qua provider dry-run, tắt module = 403.
"""

from __future__ import annotations

import base64
import json
from typing import Any, ClassVar

import frappe

from vita_erp.modules.einvoice.services import einvoice_service as ei
from vita_erp.modules.hrm_comp.services import comp_service, policy_service
from vita_erp.modules.treasury.services import treasury_service as tr
from vita_erp.tests import utils as tu
from vita_erp.vita_core.errors import (
    InvalidArgumentError,
    PermissionDeniedError,
)

ALL = "COMPANY_ALL"
OWN = "OWN_ONLY"
STAFF_ACTIONS = ("read", "create", "write", "submit", "export", "view_cost_margin")


class TestPolicyAuthoring(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.hr = tu.make_actor(
            "w3-hr",
            designation="VT W3 HR",
            grants=[("mod_hrm_comp", a, (ALL,)) for a in STAFF_ACTIONS],
        )
        cls.pos = "VT W3 Staff"
        cls.emp = tu.make_actor(
            "w3-emp", designation=cls.pos, grants=[("mod_hrm_comp", "read", (OWN,))]
        )
        cls.other = tu.make_actor(
            "w3-other", designation="VT W3 Other", grants=[("mod_hrm_comp", "read", (OWN,))]
        )

    def _publish(self, code: str, body: str) -> int:
        with tu.as_user(self.hr.user):
            made = policy_service.create_draft(
                code, f"Chính sách {code}", body, json.dumps([self.pos])
            )
            policy_service.publish(code, int(made["version"]))
        return int(made["version"])

    def test_body_is_sanitized_on_the_server(self) -> None:
        code = tu.uid("POL")
        evil = '<p>an toàn</p><script>alert(1)</script><img src=x onerror="alert(1)"><a href="javascript:alert(1)">x</a>'
        v = self._publish(code, evil)
        with tu.as_user(self.hr.user):
            body = str(policy_service.get_version(code, v)["body_html"])
        self.assertIn("an toàn", body)
        for bad in ("<script", "onerror", "javascript:"):
            self.assertNotIn(bad, body.lower())

    def test_published_version_is_immutable_and_new_version_retires_old(self) -> None:
        code = tu.uid("POL")
        v1 = self._publish(code, "<p>v1</p>")
        with tu.as_user(self.hr.user):
            with self.assertRaises(Exception):
                policy_service.edit_draft(
                    code, v1, "Đổi tiêu đề", "<p>sửa</p>", json.dumps([self.pos])
                )
            v2 = int(
                policy_service.create_draft(code, "Bản mới", "<p>v2</p>", json.dumps([self.pos]))[
                    "version"
                ]
            )
            policy_service.publish(code, v2)
            statuses = {int(r["version"]): r["status"] for r in policy_service.versions(code)}
        self.assertEqual(statuses[v1], "RETIRED")
        self.assertEqual(statuses[v2], "PUBLISHED")

    def test_acknowledge_is_idempotent_and_tracked(self) -> None:
        code = tu.uid("POL")
        v = self._publish(code, "<p>nội dung</p>")
        with tu.as_user(self.emp.user):
            first = policy_service.acknowledge(code, v)
            second = policy_service.acknowledge(code, v)
            mine = {r["policy_code"]: r for r in policy_service.my_list()}
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertTrue(mine[code]["acked"])
        with tu.as_user(self.hr.user):
            rep = policy_service.unread_report(code, v)
        self.assertGreaterEqual(int(rep["read"]), 1)
        self.assertNotIn(self.emp.employee, {p["employee"] for p in rep["people"]})

    def test_wrong_position_cannot_acknowledge(self) -> None:
        code = tu.uid("POL")
        v = self._publish(code, "<p>x</p>")
        with tu.as_user(self.other.user), self.assertRaises(Exception):
            policy_service.acknowledge(code, v)

    def test_plain_employee_cannot_author_or_report(self) -> None:
        with tu.as_user(self.emp.user):
            with self.assertRaises(PermissionDeniedError):
                policy_service.overview()
            with self.assertRaises(PermissionDeniedError):
                policy_service.create_draft(tu.uid("POL"), "x", "<p>x</p>", "[]")


class TestRuleSimulate(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.hr = tu.make_actor(
            "w3-sim-hr", grants=[("mod_hrm_comp", a, (ALL,)) for a in STAFF_ACTIONS]
        )
        cls.plain = tu.make_actor("w3-sim-plain", grants=[("mod_hrm_comp", "read", (OWN,))])

    def _simulate(self, draft: dict[str, Any] | None) -> dict[str, Any]:
        return comp_service.simulate_employee(  # type: ignore[no-any-return]
            "2026-12", "VT W3 HR", "10000000", {"doanh_so": "200000000"}, [], "0", draft
        )

    def test_requires_view_cost_margin(self) -> None:
        with tu.as_user(self.plain.user), self.assertRaises(PermissionDeniedError):
            self._simulate(None)

    def test_simulate_with_draft_writes_nothing(self) -> None:
        before = frappe.db.count("Vita Comp Rule")
        runs = frappe.db.count("Vita Comp Run")
        draft = {
            "code": tu.uid("DRAFT").upper(),
            "kind": "PERCENT",
            "effective_from": "2026-12-01",
            "metric": "doanh_so",
            "rate": "1",
        }
        with tu.as_user(self.hr.user):
            out = self._simulate(draft)
        self.assertTrue(out["draft_applied"])
        self.assertEqual(frappe.db.count("Vita Comp Rule"), before)
        self.assertEqual(frappe.db.count("Vita Comp Run"), runs)

    def test_rule_versions_keep_history(self) -> None:
        code = tu.uid("RULE").upper()
        with tu.as_user(self.hr.user):
            for eff in ("2026-01-01", "2026-07-01"):
                comp_service.save_rule(
                    {"code": code, "kind": "FIXED", "effective_from": eff, "rate": "1000"}
                )
            with self.assertRaises(InvalidArgumentError):  # bản cùng (mã, ngày) không bị ghi đè
                comp_service.save_rule(
                    {"code": code, "kind": "FIXED", "effective_from": "2026-07-01", "rate": "2"}
                )
            versions = [v for v in comp_service.rule_versions() if v["code"] == code]
        self.assertEqual(len(versions), 2)


class TestStatementImport(tu.VitaTestCase):
    MAP: ClassVar[dict[str, int | None]] = {
        "date": 0,
        "description": 1,
        "reference": 2,
        "debit": 3,
        "credit": 4,
        "amount": None,
        "balance": None,
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.acc = tu.make_actor("w3-acc", grants=tu.full_grants(["mod_treasury"]))
        cls.plain = tu.make_actor("w3-acc-plain", grants=[("mod_treasury", "read", (OWN,))])

    def _book(self, opening: str = "1000000") -> str:
        code = tu.uid("BK").upper()
        frappe.get_doc(
            {
                "doctype": "Vita Cashbook",
                "code": code,
                "kind": "BANK",
                "opening_balance": opening,
                "allow_negative": 0,
            }
        ).insert(ignore_permissions=True, ignore_links=True)
        return code

    def _ending(self, code: str) -> str:
        with tu.as_user(self.acc.user):
            return str(tr.book_summary(code)["ending_balance"])

    def _rows(self, tag: str) -> list[list[str]]:
        return [
            ["2026-12-01", f"Thu {tag}", f"R-{tag}-1", "", "500000"],
            ["2026-12-02", f"Chi {tag}", f"R-{tag}-2", "200000", ""],
            ["khong-phai-ngay", "Dòng lỗi", "R-X", "1", ""],
        ]

    def test_dry_run_marks_lines_and_writes_nothing(self) -> None:
        book = self._book()
        with tu.as_user(self.acc.user):
            out = tr.statement_preview(book, self._rows("a"), self.MAP, "SPLIT", "IN")
        self.assertEqual((out["ok"], out["errors"], out["duplicates"]), (2, 1, 0))
        self.assertEqual(out["closing_balance"], "1300000")
        self.assertEqual(self._ending(book), "1000000")
        self.assertEqual(frappe.db.count("Vita Cash Entry", {"book": book}), 0)

    def test_commit_preserves_balance_and_is_idempotent(self) -> None:
        book = self._book()
        rows = self._rows("b")
        with tu.as_user(self.acc.user):
            first = tr.statement_commit(book, rows, self.MAP, "SPLIT", "IN", "b.csv", "h" * 64)
            again = tr.statement_commit(book, rows, self.MAP, "SPLIT", "IN", "b.csv", "h" * 64)
        self.assertEqual(first["written"], 2)
        self.assertEqual(first["ending_balance"], "1300000")
        self.assertEqual(again["written"], 0)
        self.assertEqual(again["skipped_duplicates"], 2)
        self.assertEqual(self._ending(book), "1300000")
        self.assertEqual(frappe.db.count("Vita Cash Entry", {"book": book}), 2)

    def test_overdraft_is_blocked_before_any_row_is_written(self) -> None:
        book = self._book("100000")
        big = [["2026-12-01", "Chi lớn", "R-1", "999999999", ""]]
        with tu.as_user(self.acc.user):
            prev = tr.statement_preview(book, big, self.MAP, "SPLIT", "IN")
            self.assertTrue(prev["insufficient_funds"])
            with self.assertRaises(Exception):
                tr.statement_commit(book, big, self.MAP, "SPLIT", "IN", "big.csv", "")
        self.assertEqual(frappe.db.count("Vita Cash Entry", {"book": book}), 0)
        self.assertEqual(self._ending(book), "100000")

    def test_parse_rejects_bad_files_and_needs_create(self) -> None:
        with tu.as_user(self.acc.user):
            with self.assertRaises(InvalidArgumentError):
                tr.statement_parse("a.csv", "!!!không phải base64!!!")
            csv = "Ngày,Nội dung,Ghi nợ,Ghi có\n2026-12-01,Thu,,100\n".encode()
            out = tr.statement_parse("a.csv", base64.b64encode(csv).decode())
        self.assertEqual(out["suggested_mapping"]["date"], 0)
        with tu.as_user(self.plain.user), self.assertRaises(PermissionDeniedError):
            tr.statement_parse("a.csv", base64.b64encode(csv).decode())

    def test_module_off_is_403(self) -> None:
        from vita_erp.modules.treasury.api import treasury as api

        tu.set_module_flags(tu.modules_on(off=["mod_treasury"]))
        try:
            with tu.as_user(self.acc.user), self.assertRaises(Exception) as ctx:
                api.book_list()
            self.assertIn("ERR_MODULE_DISABLED", str(ctx.exception))
        finally:
            tu.set_module_flags(tu.modules_on())


class TestEInvoiceLifecycle(tu.VitaTestCase):
    CUSTOMER: ClassVar[dict[str, str]] = {
        "name": "Công ty Kiểm thử",
        "tax_code": "0312345678",
        "address": "Q1",
        "email": "a@b.example",
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.acc = tu.make_actor("w3-inv", grants=tu.full_grants(["mod_einvoice"]))
        cls.plain = tu.make_actor("w3-inv-plain", grants=[("mod_einvoice", "read", (OWN,))])

    def _lines(self, qty: str = "2", price: str = "1000000") -> list[dict[str, str]]:
        return [{"name": "Găng tay", "qty": qty, "net_rate": price, "vat_rate": "8"}]

    def _issued(self) -> str:
        made = ei.create_invoice("SO-W3", self.CUSTOMER, self._lines(), tu.uid("idem"), True)
        return str(made["name"])

    def test_issue_logs_cqt_transmission(self) -> None:
        with tu.as_user(self.acc.user):
            detail = ei.get_invoice(self._issued())
        self.assertEqual(detail["status"], "ISSUED")
        self.assertEqual(detail["tax_status"], "ACCEPTED")
        self.assertEqual(detail["document"]["grand_total"], "2160000")
        tax = [x["tax_status"] for x in detail["logs"] if x["channel"] == "TAX_AUTHORITY"]
        self.assertEqual(tax, ["PENDING", "SENT", "ACCEPTED"])
        self.assertEqual(set(detail["allowed_actions"]), {"adjust", "replace", "cancel"})

    def test_adjust_increase_updates_content_and_history(self) -> None:
        with tu.as_user(self.acc.user):
            name = self._issued()
            out = ei.adjust(
                name, "INCREASE", "Bổ sung hàng", self.CUSTOMER, self._lines("3"), tu.uid("idem")
            )
            detail = ei.get_invoice(name)
            with self.assertRaises(InvalidArgumentError):  # loại sai so với thay đổi thực tế
                ei.adjust(
                    name, "DECREASE", "Sai loại", self.CUSTOMER, self._lines("5"), tu.uid("idem")
                )
        self.assertEqual(out["status"], "ADJUSTED")
        self.assertEqual(detail["document"]["grand_total"], "3240000")
        self.assertEqual(detail["adjust_history"][0]["kind"], "INCREASE")

    def test_replace_links_original_and_is_single_use(self) -> None:
        with tu.as_user(self.acc.user):
            name = self._issued()
            out = ei.replace(
                name, "Sai đơn giá", self.CUSTOMER, self._lines(price="1100000"), tu.uid("idem")
            )
            original = ei.get_invoice(name)
            successor = ei.get_invoice(str(out["replacement"]))
            with self.assertRaises(Exception):
                ei.replace(name, "Lần hai", self.CUSTOMER, self._lines(), tu.uid("idem"))
        self.assertEqual(original["status"], "REPLACED")
        self.assertEqual(original["replacement"]["name"], successor["name"])
        self.assertEqual(successor["invoice_kind"], "REPLACEMENT")
        self.assertEqual(successor["original_invoice_id"], name)
        self.assertEqual(successor["status"], "ISSUED")

    def test_cancel_needs_reason_and_minutes(self) -> None:
        with tu.as_user(self.acc.user):
            name = self._issued()
            for reason, minutes in (("", "BB-1"), ("Khách hủy", "")):
                with self.assertRaises(InvalidArgumentError):
                    ei.cancel(name, reason, "2026-12-10", minutes)
            ei.cancel(name, "Khách hủy", "2026-12-10", "BB-2026-01")
            detail = ei.get_invoice(name)
        self.assertEqual(detail["status"], "CANCELLED")
        self.assertEqual(detail["cancel"]["minutes_no"], "BB-2026-01")
        self.assertEqual(detail["allowed_actions"], [])

    def test_invalid_buyer_tax_code_is_rejected_by_cqt_and_can_resend(self) -> None:
        bad = {**self.CUSTOMER, "tax_code": "12345"}
        with tu.as_user(self.acc.user):
            name = str(
                ei.create_invoice("SO-W3-BAD", bad, self._lines(), tu.uid("idem"), True)["name"]
            )
            self.assertEqual(ei.get_invoice(name)["tax_status"], "REJECTED")
            ei.resend_tax(name)

    def test_render_pdf_and_xml_offline(self) -> None:
        with tu.as_user(self.acc.user):
            name = self._issued()
            pdf = ei.render(name, "pdf")
            xml = ei.render(name, "xml")
            with self.assertRaises(InvalidArgumentError):
                ei.render(name, "exe")
        self.assertTrue(base64.b64decode(pdf["content_base64"]).startswith(b"%PDF-"))
        self.assertIn(b"<HDon", base64.b64decode(xml["content_base64"]))

    def test_idempotent_create_returns_same_invoice(self) -> None:
        key = tu.uid("idem")
        with tu.as_user(self.acc.user):
            a = ei.create_invoice("SO-W3-I", self.CUSTOMER, self._lines(), key, False)
            b = ei.create_invoice("SO-W3-I", self.CUSTOMER, self._lines(), key, False)
        self.assertEqual(a["name"], b["name"])
        self.assertTrue(b["duplicate"])

    def test_read_only_user_cannot_write_and_module_off_is_403(self) -> None:
        from vita_erp.modules.einvoice.api import einvoice as api

        with tu.as_user(self.plain.user):
            self.assertIsInstance(ei.list_invoices(), list)
            with self.assertRaises(PermissionDeniedError):
                ei.create_invoice("SO-X", self.CUSTOMER, self._lines(), tu.uid("idem"), False)
        tu.set_module_flags(tu.modules_on(off=["mod_einvoice"]))
        try:
            with tu.as_user(self.acc.user), self.assertRaises(Exception) as ctx:
                api.list_invoices()
            self.assertIn("ERR_MODULE_DISABLED", str(ctx.exception))
        finally:
            tu.set_module_flags(tu.modules_on())
