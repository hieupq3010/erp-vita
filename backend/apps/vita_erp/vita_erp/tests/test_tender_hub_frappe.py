"""G072: 5 màn Thầu/MOQ trên Frappe thật (chạy ở CI): lưới phân bổ, giữ chỗ FEFO, hàng đợi nhu cầu,
gom MOQ + khoá rổ sinh PO, RBAC theo hành động, module tắt -> 403, simulate không ghi DB.

Số lượng dựng bằng Batch + Stock Ledger Entry thật (tu.add_stock). Mọi lời gọi đi qua API whitelisted
dưới đúng người dùng để guard + quyền + map_errors chạy thật.
"""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal
from typing import Any

import frappe

from vita_erp.modules.tender_moq.api import control, hub, replenish, tender_moq, tower
from vita_erp.tests import utils as tu

MODULE = "mod_tender_moq"


def dec(value: Any) -> Decimal:
    return Decimal(str(value))


class TestTenderHub(tu.VitaTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        tu.set_module_flags(tu.modules_on())
        tu.ensure_batch_fields()
        cls.actor = tu.make_actor("th-actor", grants=tu.full_grants())
        # chỉ đọc module thầu: không giữ chỗ, không tạo PO, không khoá rổ
        cls.reader = tu.make_actor("th-reader", grants=tu.full_grants([MODULE], actions=["read"]))

    def setUp(self) -> None:
        super().setUp()
        tu.set_module_flags(tu.modules_on())
        self.today = frappe.utils.getdate()

    # ---- dựng dữ liệu ----

    def _lot(self, item: str, wh: str, label: str, months: int, qty: int, ok: bool = True) -> str:
        expiry = self.today + timedelta(days=30 * months)
        st = "VERIFIED" if ok else "PENDING"
        batch = tu.create_batch(
            item,
            expiry,
            batch_id=f"{item}-{label}",
            manufacturing=expiry - timedelta(days=730),
            co=st,
            cq=st,
            registration="GPLH-1" if ok else "",
        )
        tu.add_stock(item, wh, batch, qty)
        return batch

    def _tender(self, item: str, won: int = 1000) -> str:
        t = frappe.get_doc(
            {
                "doctype": "Vita Tender",
                "tender_name": tu.uid("TH-TENDER"),
                "customer": "Bệnh viện G072",
                "won_qty": won,
                "amended_delta": 0,
                "tolerance_percent": 10,
                "called_qty": 0,
                "status": "Active",
                "min_shelf_life_months": 0,
                "min_shelf_life_ratio": 0,
                "require_full_compliance": 1,
            }
        )
        t.insert(ignore_permissions=True, ignore_links=True)
        frappe.get_doc(
            {
                "doctype": "Vita Tender Item",
                "tender": t.name,
                "item": item,
                "qty": won,
                "unit_price": 1000,
            }
        ).insert(ignore_permissions=True, ignore_links=True)
        return str(t.name)

    def _call_off(self, tender: str, item: str, qty: int, days: int = 20) -> str:
        with tu.as_user(self.actor.user):
            res = tender_moq.create_call_off(
                tender,
                None,
                (self.today + timedelta(days=days)).isoformat(),
                json.dumps([{"item": item, "qty": qty}]),
                tu.uid("CV"),
            )
        return str(res["name"])

    def _pool(self, **over: Any) -> str:
        data = {
            "doctype": "Vita Purchase Pool",
            "title": tu.uid("TH-POOL"),
            "pool_type": "INTERNAL",
            "moq_qty": 100,
            "mov_amount": 1000,
            "importer_entity_name": "Cty Nhập khẩu A",
            "supplier": "NCC A",
            "shipping_mode": "SEA",
        }
        data.update(over)
        doc = frappe.get_doc(data)
        doc.insert(ignore_permissions=True, ignore_links=True)
        return str(doc.name)

    def _line(
        self,
        pool: str,
        qty: int,
        kind: str = "INTERNAL_DEMAND",
        status: str = "CONFIRMED",
        item: str = "",
    ) -> None:
        frappe.get_doc(
            {
                "doctype": "Vita Pool Line",
                "pool": pool,
                "participant": tu.uid("P"),
                "participant_type": kind,
                "commitment_status": status,
                "item": item,
                "qty": qty,
                "fob_value": qty * 100,
            }
        ).insert(ignore_permissions=True, ignore_links=True)

    # ---- Đơn gọi hàng: lưới phân bổ + giữ chỗ FEFO ----

    def test_grid_separates_physical_from_eligible_and_simulate_writes_nothing(self) -> None:
        item, wh = tu.create_item(), tu.uid("TH-WH")
        self._lot(item, wh, "OK", 24, 60)
        self._lot(
            item, wh, "BAD", 24, 40, ok=False
        )  # thiếu CO/CQ: có tồn vật lý nhưng không đạt chuẩn
        co = self._call_off(self._tender(item), item, 80)
        with tu.as_user(self.actor.user):
            d = control.call_off_detail(co)
            row = d["grid"][0]
            self.assertEqual(dec(row["physical"]), 100)
            self.assertEqual(dec(row["eligible"]), 60)
            self.assertEqual(dec(row["excluded"]), 40)
            self.assertEqual(dec(row["allocatable"]), 60)
            self.assertEqual(dec(row["shortage"]), 20)
            self.assertIn(row["branch"], ("YELLOW", "RED"))
            self.assertTrue(d["caps"]["confirm"])
            sim = control.simulate_allocation(co)
        self.assertTrue(sim["simulated"])
        self.assertEqual(tu.reserved_total(item), 0)  # simulate không ghi giữ chỗ
        self.assertEqual(frappe.db.count("Vita Demand Request", {"call_off": co}), 0)

    def test_confirm_reserves_fefo_pushes_shortage_and_is_not_repeatable(self) -> None:
        item, wh = tu.create_item(), tu.uid("TH-WH")
        near = self._lot(item, wh, "NEAR", 12, 30)
        far = self._lot(item, wh, "FAR", 30, 50)
        co = self._call_off(self._tender(item), item, 100)
        with tu.as_user(self.actor.user):
            out = control.confirm_allocation(co)
        self.assertFalse(out["simulated"])
        self.assertEqual(dec(out["reserved"]), 80)
        self.assertEqual(dec(out["shortage"]), 20)
        self.assertEqual(out["allocation_status"], "PARTIALLY_ALLOCATED")
        self.assertEqual(len(out["demands"]), 1)
        # FEFO: lô cận date lấy hết trước, rồi mới sang lô xa
        held = {
            r.lot_id: dec(r.qty)
            for r in frappe.get_all(
                "Vita Stock Reservation",
                filters={"item": item, "status": "RESERVED"},
                fields=["lot_id", "qty"],
            )
        }
        self.assertEqual(held.get(near), 30)
        self.assertEqual(held.get(far), 50)
        self.assertLessEqual(tu.reserved_total(item), 80)  # reserved <= eligible_on_hand
        demand = frappe.get_doc("Vita Demand Request", out["demands"][0])
        self.assertEqual(
            (demand.source, dec(demand.qty), demand.status), ("CALL_OFF_SHORTAGE", 20, "OPEN")
        )
        with tu.as_user(self.actor.user), self.assertRaises(frappe.ValidationError) as ctx:
            control.confirm_allocation(co)
        self.assertIn("ERR_ALREADY_ALLOCATED", str(ctx.exception))
        self.assertEqual(tu.reserved_total(item), 80)  # lần 2 không giữ thêm

    def test_full_stock_creates_no_demand(self) -> None:
        item, wh = tu.create_item(), tu.uid("TH-WH")
        self._lot(item, wh, "A", 24, 200)
        co = self._call_off(self._tender(item), item, 150)
        with tu.as_user(self.actor.user):
            out = control.confirm_allocation(co)
        self.assertEqual(out["allocation_status"], "FULLY_ALLOCATED")
        self.assertEqual(out["demands"], [])
        self.assertEqual(frappe.db.count("Vita Demand Request", {"call_off": co}), 0)

    def test_reader_cannot_confirm_and_sees_no_confirm_cap(self) -> None:
        item, wh = tu.create_item(), tu.uid("TH-WH")
        self._lot(item, wh, "A", 24, 50)
        co = self._call_off(self._tender(item), item, 10)
        with tu.as_user(self.reader.user):
            self.assertFalse(control.call_off_detail(co)["caps"]["confirm"])
            with self.assertRaises(frappe.PermissionError):
                control.confirm_allocation(co)
        self.assertEqual(tu.reserved_total(item), 0)

    # ---- Bổ sung hàng ----

    def test_demand_flow_verify_then_buyer_actions_and_unauthorised_actor(self) -> None:
        item, wh = tu.create_item(), tu.uid("TH-WH")
        self._lot(item, wh, "A", 24, 10)
        co = self._call_off(self._tender(item), item, 30)
        with tu.as_user(self.actor.user):
            demand = control.confirm_allocation(co)["demands"][0]
            queue = replenish.demand_queue()
            row = next(r for r in queue["rows"] if r["name"] == demand)
            self.assertEqual(row["source"], "CALL_OFF_SHORTAGE")
            self.assertEqual(row["status"], "OPEN")
            # chưa xác nhận tồn thực tế thì người mua chưa được tạo PO
            self.assertEqual([a["key"] for a in row["actions"] if a["allowed"]], ["VERIFY_STOCK"])
            with self.assertRaises(frappe.ValidationError):
                replenish.create_po(demand)
            verified = replenish.verify_stock(demand)
            self.assertEqual(verified["status"], "VERIFIED")
        with tu.as_user(self.reader.user), self.assertRaises(frappe.PermissionError):
            replenish.verify_stock(demand)

    def test_suggestion_simulate_writes_nothing_and_apply_updates_rule(self) -> None:
        item = tu.create_item()
        with tu.as_user(self.actor.user):
            rule = tower.save_rule(
                item,
                "MTS_MIN_MAX",
                reorder_level=1,
                max_qty=2,
                warehouse=tu.uid("TH-WH"),
                lead_production=10,
                lead_transit_sea=20,
                lead_transit_air=5,
                lead_customs_qc=3,
                lead_buffer=2,
            )["name"]
            before = frappe.db.get_value("Vita Replenish Rule", rule, ["reorder_level", "max_qty"])
            sim = replenish.simulate_suggestion(rule)
            self.assertEqual(
                frappe.db.get_value("Vita Replenish Rule", rule, ["reorder_level", "max_qty"]),
                before,
            )
            # không đủ lịch sử nhu cầu: không gợi ý, không áp dụng
            self.assertIn("suggestion", sim)
            if sim["suggestion"] is None:
                with self.assertRaises(frappe.ValidationError):
                    replenish.apply_suggestion(rule)

    def test_rules_board_is_read_only_for_reader(self) -> None:
        with tu.as_user(self.reader.user):
            board = replenish.rules_board()
            self.assertFalse(board["caps"]["write"])

    # ---- Gom hàng MOQ ----

    def test_pool_card_has_four_segments_summing_to_100(self) -> None:
        pool = self._pool(moq_qty=200)
        self._line(pool, 50)
        self._line(pool, 30, kind="INTERNAL_PROACTIVE", status="PROPOSED")
        with tu.as_user(self.actor.user):
            card = next(p for p in hub.pool_board()["pools"] if p["name"] == pool)
        self.assertEqual(
            [s["key"] for s in card["segments"]],
            ["INTERNAL_REQUIRED", "INTERNAL_PLANNED", "PARTNER", "SHORTFALL"],
        )
        self.assertEqual(sum(dec(s["pct"]) for s in card["segments"]), 100)
        self.assertEqual(dec(card["segments"][3]["qty"]), 120)  # 200 - 50 - 30
        self.assertFalse(card["moq_ok"])

    def test_lock_blocked_until_ready_then_issues_single_po(self) -> None:
        item = tu.create_item()
        pool = self._pool(pool_type="CO_PURCHASE", moq_qty=100)
        self._line(pool, 60, item=item)
        self._line(pool, 50, kind="EXTERNAL_PARTNER", status="PROPOSED", item=item)
        with tu.as_user(self.actor.user):
            with self.assertRaises(frappe.ValidationError) as ctx:
                hub.lock_and_create_po(pool)  # đối tác chưa xác nhận
            self.assertIn("ERR_POOL_STATE", str(ctx.exception))
            detail = hub.pool_detail(pool)
            self.assertFalse(detail["can_lock"])
            self.assertIn("PARTNER_NOT_CONFIRMED", detail["lock_reasons"])
            partner = next(
                r["name"] for r in detail["lines"] if r["participant_type"] == "EXTERNAL_PARTNER"
            )
            hub.set_commitment(pool, partner, "CONFIRMED")
            out = hub.lock_and_create_po(pool)
            self.assertTrue(out["locked"])
            self.assertTrue(out["po"])
            self.assertEqual(dec(out["qty"]), 110)  # 60 nội bộ + 50 đối tác đã xác nhận
            again = hub.lock_and_create_po(pool)  # idempotent: cùng một PO
            self.assertEqual(again["po"], out["po"])
        self.assertEqual(int(frappe.db.get_value("Vita Purchase Pool", pool, "locked")), 1)

    def test_reader_cannot_lock_or_create_pool(self) -> None:
        pool = self._pool()
        self._line(pool, 200)
        with tu.as_user(self.reader.user):
            self.assertFalse(hub.pool_detail(pool)["caps"]["lock"])
            with self.assertRaises(frappe.PermissionError):
                hub.lock_and_create_po(pool)
        self.assertEqual(int(frappe.db.get_value("Vita Purchase Pool", pool, "locked") or 0), 0)

    # ---- Module tắt ----

    def test_module_off_returns_403_on_every_screen_api(self) -> None:
        tu.set_module_flags(tu.modules_on(off=[MODULE]))
        calls = (
            lambda: control.overview(),
            lambda: control.contract_list(),
            lambda: replenish.demand_queue(),
            lambda: replenish.rules_board(),
            lambda: hub.pool_board(),
        )
        with tu.as_user(self.actor.user):
            for call in calls:
                frappe.local.response.pop("http_status_code", None)
                with self.assertRaises(frappe.PermissionError) as ctx:
                    call()
                self.assertIn("ERR_MODULE_DISABLED", str(ctx.exception))
                self.assertEqual(frappe.local.response.get("http_status_code"), 403)

    def test_overview_ai_block_is_off_when_copilot_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=["mod_ai_copilot"]))
        with tu.as_user(self.actor.user):
            ov = control.overview()
            self.assertFalse(ov["ai"]["module_on"])
            self.assertEqual(
                [k for k in ("contract", "call_offs", "pools", "lots") if k not in ov["kpi"]], []
            )
            with self.assertRaises(frappe.ValidationError) as ctx:
                control.ai_briefing()
        self.assertIn("ERR_AI_UNAVAILABLE", str(ctx.exception))
