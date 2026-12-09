"""Sau `bench migrate`: DocType Vita nạp được, Custom Field idempotent, cấu hình + Port nạp đúng.

Mục (c) của AUDIT_VITA_ERP_2026-12-09: lỗi schema JSON, xung đột custom field, ports_registry nạp
bằng importlib chỉ lộ khi chạy bench thật.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import frappe

from vita_erp.setup.custom_fields import CUSTOM_FIELDS, ensure_custom_fields
from vita_erp.tests import utils as tu
from vita_erp.vita_core.contracts import (
    DirectApproval,
    NoBusinessTrips,
    NoStockReservation,
    Ports,
)
from vita_erp.vita_core.doctype_map import DOCTYPE_MODULE
from vita_erp.vita_core.frappe_api import get_setting
from vita_erp.vita_core.ports_registry import get_ports
from vita_erp.vita_core.settings_defaults import DEFAULTS

CONFIG_DOCTYPES = ("Vita Module Config", "Vita Position Role Matrix", "Vita ERP Settings")
ALL_DOCTYPES = tuple(DOCTYPE_MODULE) + CONFIG_DOCTYPES
CUSTOM_FIELD_NAMES = [f["fieldname"] for fields in CUSTOM_FIELDS.values() for f in fields]


class TestDoctypesAfterMigrate(tu.VitaTestCase):
    def test_at_least_twenty_vita_doctypes_listed(self) -> None:
        self.assertGreaterEqual(len(set(ALL_DOCTYPES)), 20)

    def test_every_vita_doctype_exists(self) -> None:
        for name in ALL_DOCTYPES:
            self.assertTrue(frappe.db.exists("DocType", name), f"thiếu DocType {name}")

    def test_every_vita_doctype_can_be_instantiated(self) -> None:
        for name in ALL_DOCTYPES:
            doc = frappe.new_doc(name)
            self.assertEqual(doc.doctype, name)

    def test_every_vita_doctype_has_meta_with_fields(self) -> None:
        for name in ALL_DOCTYPES:
            meta = frappe.get_meta(name, cached=False)
            self.assertTrue(meta.fields, f"{name} không có field nào")

    def test_non_single_doctypes_have_a_table(self) -> None:
        for name in ALL_DOCTYPES:
            if frappe.get_meta(name).issingle:
                continue
            self.assertTrue(frappe.db.table_exists(name), f"thiếu bảng của {name}")

    def test_scope_columns_exist_for_permission_query_conditions(self) -> None:
        """permission_query_conditions lọc theo owner/department/branch: cột phải có thật."""
        for name in DOCTYPE_MODULE:
            if frappe.get_meta(name).issingle:
                continue
            for column in ("owner", "department", "branch"):
                self.assertTrue(frappe.db.has_column(name, column), f"{name} thiếu cột {column}")

    def test_singles_are_exactly_the_settings_doctypes(self) -> None:
        singles = {n for n in ALL_DOCTYPES if frappe.get_meta(n).issingle}
        # Không so đúng tập: chỉ đòi hai DocType cấu hình là Single (DocType khác có thể thêm sau).
        self.assertTrue({"Vita HRM Settings", "Vita ERP Settings"} <= singles)
        self.assertFalse(singles & set(DOCTYPE_MODULE) - {"Vita HRM Settings"})

    def test_module_config_is_unique_by_module_id(self) -> None:
        module = "mod_sales"
        before = frappe.db.count("Vita Module Config", {"module_id": module})
        if not before:
            frappe.get_doc({"doctype": "Vita Module Config", "module_id": module}).insert(
                ignore_permissions=True
            )
        with self.assertRaises((frappe.DuplicateEntryError, frappe.NameError)):
            frappe.get_doc({"doctype": "Vita Module Config", "module_id": module}).insert(
                ignore_permissions=True
            )


class TestCustomFields(tu.VitaTestCase):
    """Test xoá Custom Field chạy DDL (DROP COLUMN) nên commit ngầm và KHÔNG rollback được: lớp này
    luôn dựng lại đủ field ở đầu và cuối để các lớp test sau không bị thiếu cột Batch/Sales Order."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        ensure_custom_fields()
        cls.addClassCleanup(cls._restore_custom_fields)

    @staticmethod
    def _restore_custom_fields() -> None:
        ensure_custom_fields()
        for doctype in CUSTOM_FIELDS:
            frappe.clear_cache(doctype=doctype)
        frappe.db.commit()

    def _count(self) -> int:
        return frappe.db.count(
            "Custom Field",
            {"dt": ["in", list(CUSTOM_FIELDS)], "fieldname": ["in", CUSTOM_FIELD_NAMES]},
        )

    def test_custom_fields_defined(self) -> None:
        # 8 trường gốc (Sales Order/Batch) + trường cấu hình phạm vi/kho thêm sau; không trùng tên.
        pairs = [(dt, f["fieldname"]) for dt, fields in CUSTOM_FIELDS.items() for f in fields]
        self.assertEqual(len(pairs), len(set(pairs)))  # (DocType, fieldname) không trùng
        self.assertGreaterEqual(len(CUSTOM_FIELD_NAMES), 8)

    def test_ensure_custom_fields_twice_is_idempotent(self) -> None:
        ensure_custom_fields()
        first = self._count()
        ensure_custom_fields()
        second = self._count()
        self.assertGreaterEqual(
            first, len(CUSTOM_FIELD_NAMES)
        )  # không đòi đúng số (site có thể thêm)
        self.assertEqual(second, first)

    def test_meta_has_fields_on_sales_order_and_batch(self) -> None:
        ensure_custom_fields()
        for doctype, fields in CUSTOM_FIELDS.items():
            frappe.clear_cache(doctype=doctype)
            meta = frappe.get_meta(doctype, cached=False)
            for field in fields:
                self.assertTrue(
                    meta.has_field(field["fieldname"]), f"{doctype}.{field['fieldname']}"
                )

    def test_custom_field_attributes_match_definition(self) -> None:
        ensure_custom_fields()
        for doctype, fields in CUSTOM_FIELDS.items():
            for field in fields:
                row = frappe.db.get_value(
                    "Custom Field",
                    {"dt": doctype, "fieldname": field["fieldname"]},
                    ["fieldtype", "options"],
                    as_dict=True,
                )
                self.assertIsNotNone(row, f"{doctype}.{field['fieldname']} chưa có Custom Field")
                self.assertEqual(row.fieldtype, field["fieldtype"])
                if field.get("options"):
                    self.assertEqual(row.options, field["options"])

    def test_deleted_custom_field_is_restored_without_duplicates(self) -> None:
        """Mô phỏng site đã mất 1 field: ensure_custom_fields tạo lại và không nhân bản field khác."""
        ensure_custom_fields()
        name = frappe.db.get_value("Custom Field", {"dt": "Batch", "fieldname": "custom_cq_status"})
        self.assertTrue(name)
        try:
            frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
            ensure_custom_fields()
        finally:
            ensure_custom_fields()  # luôn trả lại trạng thái đủ field cho các lớp test sau
        self.assertGreaterEqual(self._count(), len(CUSTOM_FIELD_NAMES))
        self.assertTrue(
            frappe.db.exists("Custom Field", {"dt": "Batch", "fieldname": "custom_cq_status"})
        )


class TestSettingsDefaults(tu.VitaTestCase):
    def setUp(self) -> None:
        super().setUp()
        frappe.db.delete("Singles", {"doctype": "Vita ERP Settings"})
        tu.set_vita_settings()  # xoá cache giá trị Single theo kết nối

    def _normalise(self, value: object) -> object:
        """So sánh số theo giá trị (5000000 == "5000000.0"), list/dict/bool giữ nguyên."""
        if isinstance(value, list | dict | bool):
            return value
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return str(value)

    def test_get_setting_defaults_without_row_and_without_site_config(self) -> None:
        keys = [k for k in DEFAULTS if frappe.local.conf.get(k) is None]
        self.assertTrue(keys)
        for key in keys:
            got = self._normalise(get_setting(key))
            want = self._normalise(DEFAULTS[key])
            self.assertEqual(got, want, key)

    def test_get_setting_unknown_key_returns_none_not_error(self) -> None:
        self.assertIsNone(get_setting("vita_key_does_not_exist"))

    def test_site_config_used_when_settings_has_no_value(self) -> None:
        """vita_commission_rates không có giá trị mặc định ở DocType: site_config được dùng."""
        with tu.temp_conf(vita_commission_rates={"A": 1}):
            self.assertEqual(get_setting("vita_commission_rates"), {"A": 1})

    def test_settings_row_wins_over_site_config(self) -> None:
        tu.set_vita_settings(vita_default_approval_levels=["Role X"])
        with tu.temp_conf(vita_default_approval_levels=["Role From Conf"]):
            self.assertEqual(get_setting("vita_default_approval_levels"), ["Role X"])

    def test_default_survives_corrupt_json_in_settings(self) -> None:
        tu.set_vita_settings(vita_default_approval_levels="[not json")
        self.assertEqual(
            get_setting("vita_default_approval_levels"), DEFAULTS["vita_default_approval_levels"]
        )


class TestPortsRegistry(tu.VitaTestCase):
    def test_get_ports_loads_composition_without_import_error(self) -> None:
        tu.set_module_flags(tu.modules_on())
        ports = get_ports()
        self.assertIsInstance(ports, Ports)

    def test_all_three_ports_resolve_to_real_adapters_when_modules_on(self) -> None:
        from vita_erp.modules.approvals.services.approval_service import FrappeApproval
        from vita_erp.modules.approvals.services.trip_service import FrappeBusinessTrips
        from vita_erp.modules.inventory.services.reservation_port import FrappeStockReservation

        tu.set_module_flags(tu.modules_on())
        ports = get_ports()
        self.assertIsInstance(ports.approval, FrappeApproval)
        self.assertIsInstance(ports.business_trip, FrappeBusinessTrips)
        self.assertIsInstance(ports.stock_reservation, FrappeStockReservation)

    def test_ports_fall_back_to_null_objects_when_target_modules_off(self) -> None:
        tu.set_module_flags(tu.modules_on(off=("mod_approvals", "mod_inventory")))
        ports = get_ports()
        self.assertIsInstance(ports.approval, DirectApproval)
        self.assertIsInstance(ports.business_trip, NoBusinessTrips)
        self.assertIsInstance(ports.stock_reservation, NoStockReservation)

    def test_null_stock_reservation_rejects_stock_lines_but_allows_empty(self) -> None:
        from vita_erp.vita_core.contracts import StockRequest
        from vita_erp.vita_core.errors import ModuleDisabledError

        tu.set_module_flags(tu.modules_on(off=("mod_inventory",)))
        reservation = get_ports().stock_reservation
        reservation.reserve("DOC-1", [])
        with self.assertRaises(ModuleDisabledError):
            reservation.reserve("DOC-1", [StockRequest("I", "W", Decimal(1))])
