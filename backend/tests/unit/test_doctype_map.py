"""Bảng DocType -> module khớp file DocType thật, module hợp lệ, hook Frappe nối đủ."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vita_erp import hooks
from vita_erp.vita_core import registry
from vita_erp.vita_core.doctype_map import (
    APPROVAL_OPEN_STATUSES,
    CHILD_DOCTYPES,
    DOCTYPE_MODULE,
    SINGLE_DOCTYPES,
)


def _root() -> Path:
    here = Path(__file__).resolve().parents[2]  # .../backend
    return here / "apps" / "vita_erp" / "vita_erp" / "vita_core" / "doctype"


def _doctypes() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in _root().glob("*/*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[d["name"]] = d
    return out


def test_every_mapped_doctype_has_json_and_valid_module():
    dts = _doctypes()
    for name, mod in DOCTYPE_MODULE.items():
        assert name in dts, name
        assert mod in registry.ALL_MODULES and mod != "mod_core"


def test_every_vita_doctype_is_mapped_or_core():
    core = {
        "Vita Module Config",
        "Vita Position Role Matrix",
        "Vita ERP Settings",
        "Vita Seen Record",
        "Vita User Pref",
        "Vita Menu Config",
        "Vita Notification",
        "Vita Push Subscription",
    }
    unmapped = set(_doctypes()) - set(DOCTYPE_MODULE) - core - set(CHILD_DOCTYPES)
    assert not unmapped, unmapped


def test_hooks_wire_all_doctypes():
    assert set(hooks.has_permission) == set(DOCTYPE_MODULE)
    assert set(hooks.permission_query_conditions) == set(DOCTYPE_MODULE)
    assert all(
        v.startswith("vita_erp.vita_core.frappe_api.") for v in hooks.has_permission.values()
    )


def test_scoped_doctypes_have_department_branch_fields():
    for name, d in _doctypes().items():
        if name in DOCTYPE_MODULE and not d.get("issingle") and not d.get("istable"):
            fields = {f["fieldname"] for f in d["fields"]}
            assert {"department", "branch"} <= fields, name


# Vị trí không phải System Manager chỉ qua được kiểm Role của Frappe nếu DocType cấp quyền ĐỌC cho vai
# trò chuẩn "Employee"; hook ma trận (deny by default) mới là lớp quyết định thật. Employee KHÔNG có
# quyền ghi trực tiếp: mọi thay đổi đi qua service (ignore_permissions) để không vòng qua quy tắc
# nghiệp vụ bằng REST /api/resource.
SYSTEM_MANAGER_ONLY = {
    "Vita HRM Settings",
    # Dữ liệu lương/sổ quỹ/hóa đơn: chỉ đi qua service, không mở REST trực tiếp cho Employee.
    "Vita Comp Rule", "Vita Comp Run", "Vita Timesheet Month", "Vita Policy Ack",
    "Vita Cashbook", "Vita Cash Entry", "Vita Cash Import Batch", "Vita Warehouse Cash Shift", "Vita Cash Handover",
    "Vita E-Invoice", "Vita E-Invoice Log",
    # Tích hợp ngoài: token (Password) và lệnh PayOS chỉ đi qua service.
    "Vita Integration Token", "Vita PayOS Link",
    # Phiếu chi, đối chiếu phiếu thu, sự kiện webhook ngân hàng: chỉ qua service treasury.
    "Vita Payment Voucher", "Vita Receipt Allocation", "Vita Bank Webhook Event",
    # Bán lẻ/CTV: hồ sơ (PII, tài khoản ngân hàng), sổ hoa hồng, lô chi, OTP đăng ký.
    "Vita Partner", "Vita Commission Entry", "Vita Payout Batch", "Vita Partner Otp",
}  # fmt: skip
EMPLOYEE_ONLY_READ = {"read", "print", "export", "report"}
WRITE_PTYPES = ("write", "create", "delete", "submit", "cancel", "amend", "import", "share")


def _roles(d: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {p["role"]: p for p in d["permissions"]}


def test_mapped_doctypes_give_employee_read_only_docperm():
    for name, d in _doctypes().items():
        if name not in DOCTYPE_MODULE or name in SYSTEM_MANAGER_ONLY:
            continue
        perms = _roles(d)
        assert "System Manager" in perms, name
        emp = perms.get("Employee")
        assert emp is not None, f"{name} thiếu DocPerm Employee"
        for ptype in EMPLOYEE_ONLY_READ:
            assert emp.get(ptype) == 1, f"{name}/{ptype}"
        for ptype in WRITE_PTYPES:
            assert not emp.get(ptype), f"{name}/{ptype}: Employee không được ghi trực tiếp"


def test_no_role_but_system_manager_and_employee_on_mapped_doctypes():
    for name, d in _doctypes().items():
        if name in DOCTYPE_MODULE:
            assert set(_roles(d)) <= {"System Manager", "Employee"}, name


# Trường do service tính/ghi phải read_only (phòng thủ nhiều lớp; service dùng ignore_permissions,
# db_set/set_value nên không bị ảnh hưởng).
SERVICE_MANAGED = {
    "Vita Approval Request": {
        "requester", "amount", "flow_json", "current_level", "status", "sla_deadline",
        "audit_json", "ticket_type", "trip_from", "trip_to", "pending_approvers",
    },
    "Vita Checkin": {"inside_geofence", "geofence", "distance_m", "lat", "lng", "time"},
    "Vita Leave Balance": {"carryover", "accrued_ytd", "approved_used", "pending_reserved"},
    "Vita Leave Request": {"status", "days"},
    "Vita Purchase Request": {"status", "total", "lines_json"},
    "Vita Sales Quotation": {"status", "total", "lines_json"},
    "Vita Invoice Draft": {"net", "tax", "total", "lines_json"},
    "Vita Stock Reservation": {"status", "qty", "lot_id", "reserved_for"},
    "Vita Tender": {"called_qty", "status"},
    "Vita Tender Call Off": {"status", "qty"},
    "Vita Contract": {"status"},
    "Vita Purchase Pool": {"locked"},
    "Vita Approval Delegation": {"delegator", "delegate"},
}  # fmt: skip


def test_service_managed_fields_are_read_only():
    dts = _doctypes()
    for name, wanted in SERVICE_MANAGED.items():
        fields = {f["fieldname"]: f for f in dts[name]["fields"]}
        for fieldname in wanted:
            assert fields[fieldname].get("read_only") == 1, f"{name}.{fieldname}"


def test_submittable_doctypes_have_amended_from_link_to_self():
    for name, d in _doctypes().items():
        fields = {f["fieldname"]: f for f in d["fields"]}
        if d.get("is_submittable"):
            f = fields["amended_from"]
            assert (f["fieldtype"], f["options"]) == ("Link", name)
            assert (f.get("read_only"), f.get("no_copy"), f.get("print_hide")) == (1, 1, 1)
        else:
            assert "amended_from" not in fields, name


def test_every_doctype_json_has_fixed_modified_timestamp():
    for name, d in _doctypes().items():
        assert d["modified"] == "2026-12-09 00:00:00.000000", name


def test_controller_class_name_matches_doctype_name_without_spaces():
    """Frappe nạp controller bằng `doctype.replace(' ', '')`: tên lớp sai (VitaErpSettings thay vì
    VitaERPSettings) làm bench migrate/khởi tạo DocType lỗi."""
    for f in sorted(_root().glob("*/*.json")):
        name = json.loads(f.read_text(encoding="utf-8"))["name"]
        controller = f.with_suffix(".py")
        assert controller.exists(), name
        # Frappe: doctype.replace(" ", "").replace("-", "")
        cls = name.replace(" ", "").replace("-", "")
        assert f"class {cls}(" in controller.read_text(encoding="utf-8"), name


def test_single_doctypes_constant_matches_json():
    singles = {n for n, d in _doctypes().items() if n in DOCTYPE_MODULE and d.get("issingle")}
    assert singles == set(SINGLE_DOCTYPES)


def test_approval_open_statuses_match_domain():
    from vita_erp.modules.approvals.domain import serialization as ser

    assert tuple(APPROVAL_OPEN_STATUSES) == tuple(ser.OPEN_STATUSES)
    status = {f["fieldname"]: f for f in _doctypes()["Vita Approval Request"]["fields"]}["status"]
    assert set(APPROVAL_OPEN_STATUSES) <= set(status["options"].split(chr(10)))


def test_settings_and_core_doctypes_stay_system_manager_only():
    core = {
        "Vita Module Config",
        "Vita Position Role Matrix",
        "Vita ERP Settings",
        "Vita Seen Record",
        "Vita User Pref",
        "Vita Menu Config",
        "Vita Notification",
        "Vita Push Subscription",
    }
    for name, d in _doctypes().items():
        if name in core or name in SYSTEM_MANAGER_ONLY:
            assert set(_roles(d)) == {"System Manager"}, name


def test_approval_request_has_pending_approvers_column():
    fields = {f["fieldname"]: f for f in _doctypes()["Vita Approval Request"]["fields"]}
    assert fields["pending_approvers"]["fieldtype"] == "Small Text"
    assert fields["pending_approvers"].get("read_only") == 1
