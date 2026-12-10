"""Wave 2 bảo mật trên Frappe + MariaDB + Redis thật (chạy ở CI bằng `bench run-tests`).

Mỗi lỗ hổng một lớp test, đều là ca "không tái khai thác được":
  1. CRM Data Scope: OWN_ONLY chỉ thấy khách của mình; chi tiết khách người khác = 403.
  2. Webhook webchat guest: thiếu origin/token = 403, quá hạn mức = 429 + Retry-After (Redis thật), >64 KB = 413.
  3. Token Mini App: zalo_id trần không đổi được token; chỉ adapter Zalo xác minh mới cấp.
  4. check_conflicts: sự kiện riêng tư của người khác chỉ lộ giờ + BUSY.
  5. post_note: chỉ có `read` thì 403; có `comment` nhưng bản ghi ngoài scope cũng 403.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, ClassVar

import frappe

from vita_erp.modules.omnichannel.domain.errors import (
    PayloadTooLargeError,
    RateLimitedError,
    WebchatForbiddenError,
)
from vita_erp.modules.portal_miniapp.domain import gateway as gw
from vita_erp.modules.portal_miniapp.domain import zalo_auth as za
from vita_erp.modules.portal_miniapp.domain.errors import InvalidTokenError
from vita_erp.tests import utils as tu
from vita_erp.vita_core.errors import PermissionDeniedError

OWN, DEPT, ALL = "OWN_ONLY", "DEPARTMENT", "COMPANY_ALL"
DEPT_X = "VT-W2-DEPT"


def _customer(name: str, owner: str) -> str:
    doc = frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company"})
    doc.insert(ignore_permissions=True, ignore_links=True, ignore_mandatory=True)
    frappe.db.set_value("Customer", doc.name, "owner", owner)
    return str(doc.name)


def _deal(owner: str) -> str:
    doc = frappe.get_doc({"doctype": "Vita Deal", "title": tu.uid("Deal"), "customer": "VT-W2"})
    doc.insert(ignore_permissions=True, ignore_links=True, ignore_mandatory=True)
    frappe.db.set_value("Vita Deal", doc.name, "owner", owner)
    return str(doc.name)


class TestCrmDataScope(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.me = tu.make_actor(
            "w2-me", grants=[("mod_crm", "read", (OWN,))], department=DEPT_X, branch=None
        )
        cls.peer = tu.make_actor("w2-peer", grants=[("mod_crm", "read", (ALL,))], department=DEPT_X)
        cls.mine = _customer(tu.uid("Khach-own"), cls.me.user)
        cls.theirs = _customer(tu.uid("Khach-peer"), cls.peer.user)

    def _svc(self) -> Any:
        from vita_erp.modules.crm.services import crm_service, workspace_service

        return workspace_service, crm_service

    def test_own_only_lists_only_own_customers(self) -> None:
        ws, _ = self._svc()
        with tu.as_user(self.me.user):
            names = {r["name"] for r in ws.list_customers("")}
        self.assertIn(self.mine, names)
        self.assertNotIn(self.theirs, names)

    def test_other_owners_customer_detail_is_403(self) -> None:
        ws, crm = self._svc()
        with tu.as_user(self.me.user):
            with self.assertRaises(PermissionDeniedError):
                crm.customer_360(self.theirs)
            self.assertEqual(frappe.local.response.get("http_status_code"), 403)
            with self.assertRaises(PermissionDeniedError):
                ws.customer_tabs(self.theirs)

    def test_company_all_sees_both(self) -> None:
        ws, _ = self._svc()
        with tu.as_user(self.peer.user):
            names = {r["name"] for r in ws.list_customers("")}
        self.assertLessEqual({self.mine, self.theirs}, names)

    def test_no_grant_is_denied(self) -> None:
        ws, _ = self._svc()
        nobody = tu.make_actor("w2-nobody", grants=[])
        with tu.as_user(nobody.user), self.assertRaises(PermissionDeniedError):
            ws.list_customers("")


class TestWebchatGuest(tu.VitaTestCase):
    HEADERS: ClassVar[dict[str, str]] = {
        "Origin": "https://shop.example.com",
        "X-Vita-Widget-Token": "wt-secret",
    }

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())

    def setUp(self) -> None:
        super().setUp()
        self.ip = f"10.{abs(hash(self._testMethodName)) % 250}.0.1"  # IP riêng mỗi test: bucket Redis không dây chéo
        frappe.local.request_ip = self.ip

    def _handle(self, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        from vita_erp.modules.omnichannel import services

        with tu.temp_conf(
            webchat_widget_token="wt-secret",
            omni_webchat_allowed_origins="https://shop.example.com",
        ):
            return services.handle_webhook("webchat", headers, body)  # type: ignore[no-any-return]

    @staticmethod
    def _msg(mid: str, session: str = "s" * 20, text: str = "hi") -> bytes:
        return json.dumps({"token": session, "message_id": mid, "text": text}).encode()

    def test_missing_origin_or_token_is_403(self) -> None:
        for h in ({}, {"Origin": "https://evil.example.com", "X-Vita-Widget-Token": "wt-secret"},
                  {"Origin": "https://shop.example.com", "X-Vita-Widget-Token": "bad"}):  # fmt: skip
            with self.assertRaises(WebchatForbiddenError):
                self._handle(h, self._msg(tu.uid("m")))

    def test_rate_limit_returns_429_with_retry_after(self) -> None:
        session = tu.uid("sess").ljust(20, "x")
        for i in range(10):
            self._handle(self.HEADERS, self._msg(tu.uid(f"m{i}"), session))
        with self.assertRaises(RateLimitedError) as ctx:
            self._handle(self.HEADERS, self._msg(tu.uid("over"), session))
        self.assertEqual(RateLimitedError.http_status, 429)
        self.assertGreaterEqual(ctx.exception.retry_after, 1)

    def test_oversize_payload_is_413(self) -> None:
        with self.assertRaises(PayloadTooLargeError):
            self._handle(self.HEADERS, self._msg(tu.uid("big"), text="x" * 70_000))


class TestMiniappToken(tu.VitaTestCase):
    SECRET = "w2-portal-secret"

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())

    def setUp(self) -> None:
        super().setUp()
        frappe.local.request_ip = f"10.{abs(hash(self._testMethodName)) % 250}.1.1"

    def _conf(self, adapter: Any) -> Any:
        frappe.local.vita_test_adapter = adapter
        return tu.temp_conf(
            portal_token_secret=self.SECRET,
            vita_zalo_miniapp_auth_adapter="vita_erp.tests.test_wave2_security_frappe.build_adapter",
        )

    def test_bare_zalo_id_never_yields_a_token(self) -> None:
        from vita_erp.modules.portal_miniapp import services

        fake = za.FakeZaloAuthAdapter({"tok": za.ZaloIdentity("8800112233")})
        with self._conf(fake):
            for bad in ("", "8800112233", "tok-forged"):
                with self.assertRaises(InvalidTokenError):
                    services.issue_miniapp_token(bad)

    def test_verified_zalo_token_yields_short_lived_audience_bound_token(self) -> None:
        from vita_erp.modules.portal_miniapp import services

        fake = za.FakeZaloAuthAdapter({"tok": za.ZaloIdentity("8800112233")})
        with self._conf(fake):
            out = services.issue_miniapp_token("tok")
        self.assertEqual(out["audience"], "miniapp_customer")
        self.assertLessEqual(out["expires_in"], 900)
        claims = gw.verify_token(self.SECRET, out["token"], int(datetime.now().timestamp()))
        self.assertEqual(claims.subject, "zalo:8800112233")


def build_adapter(**_kw: Any) -> Any:
    """Factory trỏ tới adapter giả của test (đường dẫn dotted giống cấu hình production)."""
    return frappe.local.vita_test_adapter


class TestCheckConflictsPrivacy(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.boss = tu.make_actor(
            "w2-boss", grants=[("mod_collab", "read", (OWN,)), ("mod_collab", "create", (OWN,))]
        )
        cls.out = tu.make_actor(
            "w2-out", grants=[("mod_collab", "read", (OWN,)), ("mod_collab", "create", (OWN,))]
        )
        with tu.as_user(cls.boss.user):
            from vita_erp.modules.collab.services import collab_service

            cls.room = tu.uid("room")
            res = collab_service.create_event(
                "Sa thải kín", "2030-03-01T09:00:00", "2030-03-01T10:00:00",
                visibility="PRIVATE", room=cls.room,
            )  # fmt: skip
            cls.event_id = res["name"]

    def test_outsider_sees_only_busy_window(self) -> None:
        from vita_erp.modules.collab.services import collab_service

        with tu.as_user(self.out.user):
            found = collab_service.check_conflicts(
                "2030-03-01T09:30:00", "2030-03-01T10:30:00", [], self.room
            )
        self.assertTrue(found)
        for c in found:
            self.assertIsNone(c["event_id"])
            self.assertEqual((c["status"], c["is_private"]), ("BUSY", True))
        dumped = json.dumps(found, ensure_ascii=False)
        for secret in (self.event_id, "Sa thải", self.boss.user):
            self.assertNotIn(secret, dumped)

    def test_organizer_still_sees_own_event_id(self) -> None:
        from vita_erp.modules.collab.services import collab_service

        with tu.as_user(self.boss.user):
            found = collab_service.check_conflicts(
                "2030-03-01T09:30:00", "2030-03-01T10:30:00", [], self.room
            )
        self.assertEqual({c["event_id"] for c in found}, {self.event_id})


class TestPostNoteNeedsCommentAction(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        cls.reader = tu.make_actor("w2-reader", grants=[("mod_crm", "read", (ALL,))])
        cls.writer = tu.make_actor(
            "w2-writer", grants=[("mod_crm", "read", (ALL,)), ("mod_crm", "comment", (OWN,))]
        )
        cls.deal = _deal("Administrator")

    def _post(self, user: str) -> dict[str, Any]:
        from vita_erp.vita_core import shell_api

        with tu.as_user(user):
            return shell_api.post_note("Vita Deal", self.deal, "ghi chú")  # type: ignore[no-any-return]

    def test_read_only_user_cannot_post(self) -> None:
        with self.assertRaises((PermissionDeniedError, frappe.PermissionError)):
            self._post(self.reader.user)
        self.assertEqual(frappe.local.response.get("http_status_code"), 403)
        self.assertFalse(
            frappe.get_all(
                "Comment", filters={"reference_name": self.deal, "comment_type": "Comment"}
            )
        )

    def test_comment_grant_limited_to_own_records(self) -> None:
        with self.assertRaises((PermissionDeniedError, frappe.PermissionError)):
            self._post(self.writer.user)  # bản ghi do Administrator tạo: ngoài scope OWN_ONLY
