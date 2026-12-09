"""Custom Field: tên trường khớp mã đọc chúng; cờ đủ hồ sơ dùng chung quyết định của domain."""

from __future__ import annotations

from vita_erp.modules.tender_moq.domain.shelf_life_fefo import compliance_ready
from vita_erp.setup.custom_fields import CUSTOM_FIELDS


def _names(doctype: str) -> set[str]:
    return {f["fieldname"] for f in CUSTOM_FIELDS[doctype]}


def test_sales_order_fields_for_commission() -> None:
    assert _names("Sales Order") == {
        "vita_commission_json",
        "shipping_fee",
        "voucher_amount",
        "company_promo_addback",
    }


def test_batch_fields_cover_stock_service_columns() -> None:
    assert {"custom_co_status", "custom_cq_status", "custom_registration_number"} <= _names("Batch")
    assert "custom_compliance_ready" in _names("Batch")


def test_compliance_flag_field_is_read_only_no_copy() -> None:
    f = next(x for x in CUSTOM_FIELDS["Batch"] if x["fieldname"] == "custom_compliance_ready")
    assert f["fieldtype"] == "Check"
    assert f["read_only"] == 1
    assert f["no_copy"] == 1


def test_fieldnames_unique_and_status_defaults_pending() -> None:
    for fields in CUSTOM_FIELDS.values():
        names = [f["fieldname"] for f in fields]
        assert len(names) == len(set(names))
    for n in ("custom_co_status", "custom_cq_status"):
        f = next(x for x in CUSTOM_FIELDS["Batch"] if x["fieldname"] == n)
        assert f["default"] == "PENDING"
        assert f["options"].split("\n") == ["PENDING", "VERIFIED", "REJECTED"]


def test_compliance_ready_decision() -> None:
    assert compliance_ready("VERIFIED", "VERIFIED", "REG-1")
    assert not compliance_ready("VERIFIED", "VERIFIED", "  ")
    assert not compliance_ready("PENDING", "VERIFIED", "REG-1")
    assert not compliance_ready("VERIFIED", "REJECTED", "REG-1")


def test_warehouse_branch_field_for_branch_scope() -> None:
    """Phạm vi BRANCH_WAREHOUSE của Thủ kho so chi nhánh theo trường này của Warehouse."""
    f = next(x for x in CUSTOM_FIELDS["Warehouse"] if x["fieldname"] == "branch")
    assert f["fieldtype"] == "Link"
    assert f["options"] == "Branch"
