"""14 edge-case của vita_tender_moq.md (TC-A1..D3) chạy trên Batch + Stock Ledger thật.

- TC-A*, B5, C*, D1, D2 đi qua API whitelisted của modules.tender_moq (guard + quyền + map_errors)
  với tồn dựng bằng Batch + dòng Stock Ledger Entry thật.
- TC-B1..B4 và TC-D3 (dự báo min-max, Landed Cost) chưa có lớp Frappe nên chỉ kiểm hàm domain
  trong cùng bench (đúng số liệu của spec).
- Song song (TC-B5, A3): TestTenderMoqConcurrency dùng nhiều luồng, mỗi luồng một kết nối MariaDB
  riêng; commit thật nên tự dọn trong cleanup lớp (FrappeTestCase không rollback được commit).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import frappe

from vita_erp.modules.inventory.api import reservation as inventory_api
from vita_erp.modules.inventory.services import reservation_service
from vita_erp.modules.tender_moq.api import tender_moq as tender_api
from vita_erp.modules.tender_moq.domain.forecast_minmax import (
    MTO,
    MTS,
    forecast_qty,
    reorder_qty,
)
from vita_erp.modules.tender_moq.domain.moq_copurchase import (
    COPURCHASE_OR_EXCEPTION,
    POOL_OR_COPURCHASE,
    SELF_ABSORB,
    CostLine,
    allocate_shared_cost,
    classify_risk,
    expiry_risk_index,
)
from vita_erp.tests import utils as tu

DAYS_PER_MONTH = 30.4375


def months_from_today(months: float) -> date:
    return date.today() + timedelta(days=int(months * DAYS_PER_MONTH))


def dec(value: Any) -> Decimal:
    return Decimal(str(value))


class TestTenderMoqEdgeCases(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        tu.ensure_batch_fields()
        cls.actor = tu.make_actor("tm-actor", grants=tu.full_grants())

    def setUp(self) -> None:
        super().setUp()
        tu.set_module_flags(tu.modules_on())
        self.today = (
            frappe.utils.getdate()
        )  # cùng nguồn "hôm nay" với service (múi giờ site), tránh lệch ngày quanh nửa đêm

    # ---- tiện ích ----

    def _lot(self, item: str, wh: str, label: str, months: float, qty: int, ok: bool = True) -> str:
        expiry = months_from_today(months)
        status = "VERIFIED" if ok else "PENDING"
        batch = tu.create_batch(
            item,
            expiry,
            batch_id=f"{item}-{label}",
            manufacturing=expiry - timedelta(days=730),
            co=status,
            cq=status,
            registration="GPLH-1" if ok else "",
        )
        tu.add_stock(item, wh, batch, qty)
        return batch

    def _reserve(
        self,
        item: str,
        qty: int,
        delivery: date | None = None,
        requirement: dict[str, Any] | None = None,
        *,
        write: bool = True,
    ) -> dict[str, Any]:
        fn = tender_api.reserve_stock if write else tender_api.simulate_reserve_stock
        with tu.as_user(self.actor.user):
            return fn(item, qty, (delivery or self.today).isoformat(), requirement)

    # ---- Nhóm A: hạn dùng + CO/CQ + FEFO ----

    def test_tc_a1_fefo_with_shelf_life(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        l1 = self._lot(item, wh, "L1", 8, 60)
        l2 = self._lot(item, wh, "L2", 18, 40)
        ref = tu.uid("DOC")
        out = self._reserve(item, 50, requirement={"min_months": 12, "reserved_for": ref})
        self.assertEqual(dec(out["reserved_qty"]), 40)
        self.assertEqual(dec(out["shortage"]), 10)
        self.assertEqual(dec(out["material_request_qty"]), 10)
        self.assertEqual([a["batch"] for a in out["allocations"]], [l2])
        self.assertIn("EXPIRY_BELOW_MONTHS", out["rejected"][f"{l1}|{wh}"])
        rows = tu.reservation_rows(ref)
        self.assertEqual(
            [(r.lot_id, dec(r.qty), r.status) for r in rows], [(l2, dec(40), "RESERVED")]
        )
        self.assertEqual(tu.reserved_total(item), 40)

    def test_stock_through_serial_and_batch_bundle_is_visible_to_both_reservers(self) -> None:
        """ERPNext v15: SLE.batch_no rỗng, số lượng lô ở Serial and Batch Entry. Cả hai đường giữ
        chỗ (tender_moq và inventory) phải thấy tồn cộng gộp với dòng SLE ghi batch_no trực tiếp."""
        item, wh = tu.create_item(), tu.uid("VT-WH")
        expiry = months_from_today(18)
        direct = tu.create_batch(item, expiry, batch_id=f"{item}-D")
        bundled = tu.create_batch(item, expiry + timedelta(days=30), batch_id=f"{item}-B")
        tu.add_stock(item, wh, direct, 10)
        tu.add_stock_via_bundle(item, wh, bundled, 25)
        tu.add_stock_via_bundle(item, wh, bundled, -5)  # xuất: qty âm trong bundle
        out = self._reserve(item, 40, requirement={"min_months": 0}, write=False)
        self.assertEqual(dec(out["reserved_qty"]), 30)  # 10 + (25 - 5)
        self.assertEqual({a["batch"] for a in out["allocations"]}, {direct, bundled})
        with tu.as_user(self.actor.user):
            sim = inventory_api.simulate_reserve(item, wh, "30")
        self.assertTrue(sim["full"])
        self.assertEqual(
            {a["lot_id"]: dec(a["qty"]) for a in sim["allocations"]},
            {f"{direct}": dec(10), f"{bundled}": dec(20)},
        )

    def test_tc_a1_simulate_does_not_write(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        self._lot(item, wh, "L2", 18, 40)
        out = self._reserve(item, 30, requirement={"min_months": 12}, write=False)
        self.assertTrue(out["simulated"])
        self.assertEqual(dec(out["reserved_qty"]), 30)
        self.assertEqual(tu.reserved_total(item), 0)

    def test_tc_a2_cq_pending_batch_is_rejected_and_flag_is_zero(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        batch = tu.create_batch(
            item,
            months_from_today(20),
            batch_id=f"{item}-X",
            manufacturing=self.today - timedelta(days=100),
            co="VERIFIED",
            cq="PENDING",
            registration="GPLH",
        )
        tu.add_stock(item, wh, batch, 5)
        self.assertEqual(
            int(frappe.db.get_value("Batch", batch, "custom_compliance_ready") or 0), 0
        )
        out = self._reserve(item, 5, requirement={"min_months": 12})
        self.assertEqual(out["rejected"][f"{batch}|{wh}"], ["MISSING_CQ"])
        self.assertEqual(dec(out["reserved_qty"]), 0)
        self.assertEqual(dec(out["shortage"]), 5)
        self.assertEqual(tu.reserved_total(item), 0)

    def test_tc_a2_compliant_batch_gets_ready_flag(self) -> None:
        item = tu.create_item()
        batch = tu.create_batch(item, months_from_today(20))
        self.assertEqual(int(frappe.db.get_value("Batch", batch, "custom_compliance_ready")), 1)

    def test_tc_a3_boundary_uses_delivery_date_not_today(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        batch = tu.create_batch(
            item,
            self.today + timedelta(days=370),
            batch_id=f"{item}-B",
            manufacturing=self.today - timedelta(days=360),
        )
        tu.add_stock(item, wh, batch, 5)
        today_run = self._reserve(item, 5, self.today, {"min_months": 12}, write=False)
        self.assertEqual([a["batch"] for a in today_run["allocations"]], [batch])
        later = self._reserve(
            item, 5, self.today + timedelta(days=15), {"min_months": 12}, write=False
        )
        self.assertEqual(later["allocations"], [])
        self.assertIn("EXPIRY_BELOW_MONTHS", later["rejected"][f"{batch}|{wh}"])

    def test_tc_a4_fefo_order_and_no_material_request_when_full(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        a = self._lot(item, wh, "A", 6, 100)
        c = self._lot(item, wh, "C", 22, 50)
        b = self._lot(item, wh, "B", 14, 30)
        out = self._reserve(item, 45, requirement={"min_months": 12})
        got = [(x["batch"], dec(x["qty"])) for x in out["allocations"]]
        self.assertEqual(got, [(b, dec(30)), (c, dec(15))])
        self.assertEqual(dec(out["shortage"]), 0)
        self.assertEqual(dec(out["material_request_qty"]), 0)  # đủ 100% -> 0 Material Request
        self.assertIn(f"{a}|{wh}", out["rejected"])
        self.assertEqual(tu.reserved_total(item), 45)

    def test_ratio_and_missing_registration_reasons(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        batch = tu.create_batch(
            item,
            self.today + timedelta(days=100),
            batch_id=f"{item}-R",
            manufacturing=self.today - timedelta(days=200),
            registration=" ",
        )
        tu.add_stock(item, wh, batch, 1)
        out = self._reserve(item, 1, requirement={"min_ratio": "0.6667"}, write=False)
        self.assertEqual(out["rejected"][f"{batch}|{wh}"], ["EXPIRY_BELOW_RATIO", "MISSING_REG_NO"])
        relaxed = self._reserve(
            item, 1, requirement={"require_full_compliance": False}, write=False
        )
        self.assertEqual([a["batch"] for a in relaxed["allocations"]], [batch])

    def test_cancelled_stock_ledger_rows_are_ignored(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        batch = tu.create_batch(item, months_from_today(20))
        sle = tu.add_stock(item, wh, batch, 10)
        frappe.db.set_value("Stock Ledger Entry", sle, "is_cancelled", 1)
        out = self._reserve(item, 5, write=False)
        self.assertEqual(dec(out["shortage"]), 5)

    # ---- Nhóm B ----

    def test_tc_b1_to_b4_forecast_rules_in_same_bench(self) -> None:
        forecast = forecast_qty(dec(30), dec(80), dec(0), dec(20), dec(10))
        self.assertEqual(forecast, 120)
        self.assertEqual(reorder_qty(MTS, forecast, dec(50), dec(150)), 0)  # B1
        pending_call_off = forecast_qty(dec(0), dec(0), dec(20), dec(0), dec(0))
        self.assertEqual(reorder_qty(MTS, pending_call_off, dec(10), dec(150)), 0)  # B2
        open_mr, created = dec(0), []
        for _ in range(3):  # B3: chạy 3 lần chỉ đặt một lần
            qty = reorder_qty(
                MTS, forecast_qty(dec(10), dec(0), open_mr, dec(0), dec(0)), dec(50), dec(150)
            )
            created.append(qty)
            open_mr += qty
        self.assertEqual(created, [dec(140), dec(0), dec(0)])
        self.assertEqual(reorder_qty(MTO, dec(0), dec(50), dec(150)), 0)  # B4

    def test_tc_b5_two_sequential_reservations_never_oversell_and_cancel_releases_all(self) -> None:
        item, wh = tu.create_item(), tu.uid("VT-WH")
        self._lot(item, wh, "LAST", 24, 50)
        first, second = tu.uid("R1"), tu.uid("R2")
        out1 = self._reserve(item, 40, requirement={"reserved_for": first})
        out2 = self._reserve(item, 40, requirement={"reserved_for": second})
        self.assertEqual((dec(out1["reserved_qty"]), dec(out1["shortage"])), (40, 0))
        self.assertEqual((dec(out2["reserved_qty"]), dec(out2["shortage"])), (10, 30))
        self.assertEqual(tu.reserved_total(item), 50)  # không bao giờ vượt tồn lô
        with tu.as_user(self.actor.user):
            self.assertEqual(reservation_service.release_reservation(first, "TEST"), 1)
            self.assertEqual(reservation_service.release_reservation(second, "TEST"), 1)
            self.assertEqual(
                reservation_service.release_reservation(second, "TEST"), 0
            )  # lặp: no-op
        self.assertEqual(tu.reserved_total(item), 0)
        self.assertEqual(tu.reserved_total(item, "RELEASED"), 50)
        again = self._reserve(item, 50, write=False)
        self.assertEqual(dec(again["shortage"]), 0)  # trả đủ 100%

    # ---- Nhóm C ----

    def _tender(self, won: int = 1000, tolerance: int = 20, called: int = 950) -> str:
        doc = frappe.get_doc(
            {
                "doctype": "Vita Tender",
                "tender_name": tu.uid("VT-TENDER"),
                "won_qty": won,
                "amended_delta": 0,
                "tolerance_percent": tolerance,
                "called_qty": called,
            }
        )
        doc.insert(ignore_permissions=True, ignore_links=True)
        return str(doc.name)

    def _called(self, tender: str) -> Decimal:
        return dec(frappe.db.get_value("Vita Tender", tender, "called_qty"))

    def test_tc_c1_quota_tolerance_then_hard_block(self) -> None:
        tender = self._tender()
        delivery = (self.today + timedelta(days=30)).isoformat()
        with tu.as_user(self.actor.user):
            ok = tender_api.create_call_off(tender, 100, delivery)
            self.assertTrue(ok["uses_tolerance"])
            self.assertEqual(dec(ok["max_allowed_qty"]), 1200)
            self.assertEqual(self._called(tender), 1050)
            frappe.local.response.pop("http_status_code", None)
            with self.assertRaises(frappe.ValidationError) as ctx:
                tender_api.create_call_off(tender, 200, delivery)  # 1250 > 1200
        self.assertIn("ERR_TENDER_QUOTA_EXCEEDED", str(ctx.exception))
        self.assertEqual(frappe.local.response.get("http_status_code"), 409)
        self.assertEqual(self._called(tender), 1050)  # hard block: không đổi

    def test_tc_c1_exact_won_qty_does_not_use_tolerance(self) -> None:
        tender = self._tender(called=0)
        with tu.as_user(self.actor.user):
            out = tender_api.create_call_off(tender, 1000, self.today.isoformat())
        self.assertFalse(out["uses_tolerance"])

    def test_tc_c1_simulate_call_off_does_not_write(self) -> None:
        tender = self._tender()
        with tu.as_user(self.actor.user):
            out = tender_api.simulate_call_off(tender, 100)
        self.assertEqual(dec(out["total_after"]), 1050)
        self.assertEqual(self._called(tender), 950)
        self.assertEqual(frappe.db.count("Vita Tender Call Off", {"tender": tender}), 0)

    def test_tc_c2_cancel_call_off_restores_quota(self) -> None:
        tender = self._tender()
        with tu.as_user(self.actor.user):
            created = tender_api.create_call_off(tender, 100, self.today.isoformat())
            self.assertEqual(self._called(tender), 1050)
            out = tender_api.cancel_call_off(created["name"])
            self.assertEqual(out["status"], "Cancelled")
            self.assertEqual(self._called(tender), 950)
            with self.assertRaises(frappe.ValidationError):  # huỷ lần hai bị chặn
                tender_api.cancel_call_off(created["name"])
        self.assertEqual(self._called(tender), 950)

    # ---- Nhóm D ----

    def test_tc_d1_lead_time_red_recommends_air(self) -> None:
        required = (self.today + timedelta(days=20)).isoformat()
        with tu.as_user(self.actor.user):
            out = tender_api.lead_time_status(
                required,
                production=0,
                transit_sea=28,
                transit_air=5,
                customs_qc=5,
                internal_buffer=2,
            )
        self.assertEqual(out["level"], "RED")
        self.assertEqual(out["recommended_mode"], "AIR")
        self.assertTrue(out["needs_exception_approval"])
        self.assertEqual((out["slack_sea"], out["slack_air"]), (-15, 8))

    def _pool(self, importer: str = "") -> str:
        doc = frappe.get_doc(
            {
                "doctype": "Vita Purchase Pool",
                "pool_type": "CO_PURCHASE",
                "importer_entity_name": importer,
                "moq_qty": 10,
                "mov_amount": 5,
            }
        )
        doc.insert(ignore_permissions=True, ignore_links=True)
        return str(doc.name)

    def test_tc_d2_lock_pool_blocked_then_locked(self) -> None:
        pool = self._pool()
        proposed = [
            {"participant_type": "INTERNAL_DEMAND", "commitment_status": "CONFIRMED"},
            {"participant_type": "EXTERNAL_PARTNER", "commitment_status": "PROPOSED"},
        ]
        with tu.as_user(self.actor.user):
            blocked = tender_api.lock_pool(pool, total_qty=10, total_amount=5, lines=proposed)
            self.assertFalse(blocked["locked"])
            self.assertEqual(
                blocked["reasons"], ["MISSING_IMPORTER_ENTITY", "PARTNER_NOT_CONFIRMED"]
            )
            self.assertEqual(int(frappe.db.get_value("Vita Purchase Pool", pool, "locked") or 0), 0)
            frappe.db.set_value("Vita Purchase Pool", pool, "importer_entity_name", "Cty A")
            confirmed = [{"participant_type": "EXTERNAL_PARTNER", "commitment_status": "DEPOSITED"}]
            done = tender_api.lock_pool(pool, total_qty=10, total_amount=5, lines=confirmed)
            self.assertTrue(done["locked"])
            self.assertEqual(int(frappe.db.get_value("Vita Purchase Pool", pool, "locked")), 1)
            self.assertEqual(tender_api.lock_pool(pool)["locked"], True)  # đã khoá: idempotent

    def test_tc_d2_lock_requires_moq(self) -> None:
        pool = self._pool("Cty A")
        with tu.as_user(self.actor.user):
            out = tender_api.lock_pool(pool, total_qty=9, total_amount=5, lines=[])
        self.assertFalse(out["locked"])
        self.assertIn("MOQ_NOT_MET", out["reasons"])

    def test_tc_d3_largest_remainder_and_risk_classes_in_same_bench(self) -> None:
        lines = [CostLine(dec(100), dec(1), dec(1))] * 3
        out = allocate_shared_cost(dec("10000000"), lines, "FOB_VALUE", 0)
        self.assertEqual(out, [dec("3333334"), dec("3333333"), dec("3333333")])
        self.assertEqual(sum(out), dec("10000000"))  # lệch = 0
        self.assertEqual(
            classify_risk(expiry_risk_index(dec(18), dec(12))), COPURCHASE_OR_EXCEPTION
        )
        self.assertEqual(classify_risk(dec("0.6")), SELF_ABSORB)
        self.assertEqual(classify_risk(dec("0.61")), POOL_OR_COPURCHASE)


class TestTenderMoqConcurrency(tu.VitaTestCase):
    """Hai (hoặc nhiều) giao dịch MariaDB thật cùng giữ chỗ lô cuối (TC-B5, rủi ro A3).

    Mỗi luồng giữ khoá `hold_seconds` rồi mới commit, nên luồng sau chắc chắn phải chờ khoá hàng
    FOR UPDATE và đọc lại SAU commit của luồng trước. Dữ liệu commit thật => tự dọn ở cleanup.
    """

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.saved_flags = tu.snapshot_module_flags()
        tu.set_module_flags(tu.modules_on())
        tu.ensure_batch_fields()
        cls.actor = tu.make_actor("tm-conc", designation=tu.uid("VT Conc"), grants=tu.full_grants())
        frappe.db.commit()
        cls.addClassCleanup(cls._cleanup_committed)

    @classmethod
    def _cleanup_committed(cls) -> None:
        tu.purge_actor(cls.actor)
        tu.restore_module_flags(cls.saved_flags)
        frappe.db.commit()

    def _fresh_stock(self, qty: int) -> tuple[str, str]:
        item, wh = tu.create_item(), tu.ensure_warehouse(tu.uid("VT-WH"))
        batch = tu.create_batch(item, date.today() + timedelta(days=800))
        tu.add_stock(item, wh, batch, qty)
        frappe.db.commit()
        self.addCleanup(tu.purge_item, item)
        self.addCleanup(tu.drop_warehouse, wh)
        return item, wh

    def _refresh(self) -> None:
        frappe.db.commit()  # kết thúc giao dịch cũ của luồng chính để thấy commit của luồng con

    def _assert_all_ok(self, results: list[Any]) -> list[dict[str, Any]]:
        errors = [r for r in results if not isinstance(r, dict)]
        self.assertFalse(errors, f"luồng lỗi: {errors!r}")
        return results

    def test_tender_two_threads_last_units_never_oversell(self) -> None:
        item, _wh = self._fresh_stock(50)
        today = frappe.utils.getdate().isoformat()
        user = self.actor.user

        def job(index: int, barrier: Any) -> dict[str, Any]:
            frappe.set_user(user)
            barrier.wait(60)
            return tender_api.reserve_stock(
                item, 40, today, {"require_full_compliance": False, "reserved_for": f"conc-{index}"}
            )

        results = self._assert_all_ok(tu.run_in_site_threads(job, 2))
        self._refresh()
        reserved = sorted(dec(r["reserved_qty"]) for r in results)
        shortage = sorted(dec(r["shortage"]) for r in results)
        self.assertEqual(reserved, [10, 40])  # đúng 1 đơn giữ 40, đơn kia giữ 10
        self.assertEqual(shortage, [0, 30])  # và thiếu 30
        self.assertEqual(tu.reserved_total(item), 50)
        self.assertLessEqual(tu.reserved_total(item), 50)  # không vượt tồn lô

    def test_tender_four_threads_total_reserved_never_exceeds_on_hand(self) -> None:
        item, _wh = self._fresh_stock(50)
        today = frappe.utils.getdate().isoformat()
        user = self.actor.user

        def job(index: int, barrier: Any) -> dict[str, Any]:
            frappe.set_user(user)
            barrier.wait(60)
            return tender_api.reserve_stock(
                item,
                20,
                today,
                {"require_full_compliance": False, "reserved_for": f"conc4-{index}"},
            )

        results = self._assert_all_ok(tu.run_in_site_threads(job, 4, hold_seconds=0.5))
        self._refresh()
        self.assertEqual(sum(dec(r["reserved_qty"]) for r in results), 50)
        self.assertEqual(sum(dec(r["shortage"]) for r in results), 30)
        self.assertEqual(tu.reserved_total(item), 50)
        rows = frappe.get_all(
            "Vita Stock Reservation", filters={"item": item}, fields=["qty", "status"]
        )
        self.assertTrue(all(dec(r.qty) > 0 and r.status == "RESERVED" for r in rows))

    def test_inventory_two_threads_last_units_never_oversell(self) -> None:
        """Rủi ro A3: reservation_service.reserve (FEFO + FOR UPDATE trên Batch) với hai kết nối thật."""
        item, wh = self._fresh_stock(50)
        user = self.actor.user

        def job(index: int, barrier: Any) -> dict[str, Any]:
            frappe.set_user(user)
            barrier.wait(60)
            return inventory_api.reserve(item, wh, "40", f"inv-conc-{index}")

        results = self._assert_all_ok(tu.run_in_site_threads(job, 2))
        self._refresh()
        self.assertEqual(sorted(dec(r["shortage"]) for r in results), [0, 30])
        self.assertEqual(sorted(r["full"] for r in results), [False, True])
        self.assertEqual(tu.reserved_total(item), 50)

    def test_release_after_concurrent_reservations_returns_everything(self) -> None:
        item, wh = self._fresh_stock(50)
        user = self.actor.user

        def job(index: int, barrier: Any) -> dict[str, Any]:
            frappe.set_user(user)
            barrier.wait(60)
            return inventory_api.reserve(item, wh, "30", f"rel-conc-{index}")

        self._assert_all_ok(tu.run_in_site_threads(job, 2))
        self._refresh()
        self.assertEqual(tu.reserved_total(item), 50)
        for index in range(2):
            reservation_service.release_reservation(f"rel-conc-{index}", "TEST")
        frappe.db.commit()
        self.assertEqual(tu.reserved_total(item), 0)
        self.assertEqual(tu.reserved_total(item, "RELEASED"), 50)
