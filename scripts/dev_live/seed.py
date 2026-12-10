"""Dữ liệu mẫu tiếng Việt cho dev-live (idempotent). Đi qua DocType/service/API thật của vita_erp.

Phần này: danh mục nền (ERPNext tối thiểu), người dùng + Employee + ma trận quyền theo Vị trí, cờ
module. Phần nghiệp vụ từng module nằm ở `seed_modules.py`. Lỗi một bước chỉ ghi vào báo cáo
(.local/seed_report.json), không dừng seed.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import secrets
import traceback
from collections.abc import Callable, Iterator
from typing import Any

from . import boot
from .shim import LOCAL, frappe

log = logging.getLogger("vita.dev_live.seed")
REPORT: dict[str, Any] = {"ok": [], "failed": []}
DOMAIN = "vita.local"


def email(tag: str) -> str:
    return f"{tag}@{DOMAIN}"


# ---------------------------------------------------------------- tiện ích dùng chung
def ensure(
    doctype: str, name: str, data: dict[str, Any] | None = None, **kw: Any
) -> str:
    """Tạo bản ghi nếu chưa có (chèn thẳng, bỏ qua DocPerm: đây là dữ liệu nền)."""
    if frappe.db.exists(doctype, name):
        return name
    doc = frappe.get_doc({"doctype": doctype, "name": name, **(data or {}), **kw})
    doc.insert(ignore_permissions=True)
    return str(doc.name)


@contextlib.contextmanager
def as_user(user: str) -> Iterator[None]:
    prev = LOCAL.session.user
    frappe.set_user(user)
    try:
        yield
    finally:
        frappe.set_user(prev)
        LOCAL.response.pop("http_status_code", None)


def step(label: str) -> Callable[[Callable[[], Any]], Callable[[], Any]]:
    """Chạy một bước seed trong giao dịch riêng; lỗi -> ghi báo cáo, hoàn tác bước đó."""

    def deco(fn: Callable[[], Any]) -> Callable[[], Any]:
        def run() -> Any:
            frappe.set_user("Administrator")
            frappe.db.begin()
            try:
                out = fn()
                frappe.db.commit()
                REPORT["ok"].append(label)
                return out
            except Exception as e:  # noqa: BLE001
                frappe.db.rollback()
                REPORT["failed"].append(
                    {"step": label, "error": f"{type(e).__name__}: {e}"}
                )
                log.warning("seed step %s failed: %s", label, e)
                log.debug("%s", traceback.format_exc())
                return None

        return run

    return deco


def api(user: str, path: str, *, quiet: bool = False, **kwargs: Any) -> Any:
    """Gọi hàm whitelisted thật (mã module + guard + RBAC) dưới danh nghĩa `user`; lỗi -> báo cáo."""
    with as_user(user):
        LOCAL.response.clear()
        frappe.db.begin()
        LOCAL.flags.vita_method = True
        try:
            out = frappe.call(path, **kwargs)
            frappe.db.commit()
            return out
        except Exception as e:  # noqa: BLE001
            frappe.db.rollback()
            if not quiet:
                REPORT["failed"].append(
                    {
                        "step": f"{user} {path.rsplit('.', 2)[-2]}.{path.rsplit('.', 1)[-1]}",
                        "error": f"{type(e).__name__}: {e}"[:300],
                    }
                )
                log.warning("seed api %s as %s failed: %s", path, user, e)
            return None


# ---------------------------------------------------------------- dữ liệu nền
DEPARTMENTS = [
    "Ban giám đốc",
    "Kinh doanh",
    "Kế toán",
    "Kho vận",
    "Nhân sự",
    "Đấu thầu",
    "Dự án",
]
BRANCHES = {"HCM": "Trụ sở TP.HCM", "HN": "Chi nhánh Hà Nội"}
DESIGNATIONS = [
    "IT Admin",
    "CEO",
    "Trưởng phòng",
    "Trưởng phòng nhân sự",
    "Nhân viên",
    "Thủ kho",
    "Kế toán",
    "Nhân viên thực tập",
]
ROLES = [
    "System Manager",
    "Employee",
    "HR Manager",
    "Director",
    "Accounts User",
    "Stock User",
    "Sales User",
]

# (tag, họ tên, vị trí, phòng, chi nhánh, vai trò Frappe, quản lý trực tiếp, ngày vào làm, có đăng nhập)
PEOPLE: list[tuple[str, str, str, str, str, list[str], str | None, dt.date, bool]] = [
    (
        "ceo",
        "Nguyễn Minh Quân",
        "CEO",
        "Ban giám đốc",
        "HCM",
        ["Employee", "Director"],
        None,
        dt.date(2018, 3, 1),
        True,
    ),
    (
        "hr",
        "Trần Thu Hà",
        "Trưởng phòng nhân sự",
        "Nhân sự",
        "HCM",
        ["Employee", "HR Manager"],
        "ceo",
        dt.date(2019, 6, 3),
        True,
    ),
    (
        "sales.mgr",
        "Lê Văn Hùng",
        "Trưởng phòng",
        "Kinh doanh",
        "HCM",
        ["Employee", "Sales User"],
        "ceo",
        dt.date(2019, 9, 16),
        True,
    ),
    (
        "sales",
        "Phạm Thị Lan",
        "Nhân viên",
        "Kinh doanh",
        "HCM",
        ["Employee", "Sales User"],
        "sales.mgr",
        dt.date(2022, 2, 14),
        True,
    ),
    (
        "keeper",
        "Vũ Đức Thắng",
        "Thủ kho",
        "Kho vận",
        "HCM",
        ["Employee", "Stock User"],
        "ceo",
        dt.date(2021, 5, 10),
        True,
    ),
    (
        "acc",
        "Đỗ Thị Mai",
        "Kế toán",
        "Kế toán",
        "HCM",
        ["Employee", "Accounts User"],
        "ceo",
        dt.date(2020, 11, 2),
        True,
    ),
    (
        "intern",
        "Hoàng Văn Nam",
        "Nhân viên thực tập",
        "Kinh doanh",
        "HN",
        ["Employee"],
        "sales.mgr",
        dt.date(2026, 9, 1),
        True,
    ),
    (
        "tender",
        "Bùi Thanh Tùng",
        "Nhân viên",
        "Đấu thầu",
        "HN",
        ["Employee"],
        "sales.mgr",
        dt.date(2023, 4, 3),
        True,
    ),
    (
        "keeper.hn",
        "Đặng Quốc Việt",
        "Thủ kho",
        "Kho vận",
        "HN",
        ["Employee", "Stock User"],
        "keeper",
        dt.date(2023, 8, 21),
        False,
    ),
    (
        "pm",
        "Ngô Bảo Châu",
        "Trưởng phòng",
        "Dự án",
        "HCM",
        ["Employee"],
        "ceo",
        dt.date(2020, 1, 6),
        False,
    ),
    (
        "dev",
        "Lý Gia Bảo",
        "Nhân viên",
        "Dự án",
        "HCM",
        ["Employee"],
        "pm",
        dt.date(2024, 2, 19),
        False,
    ),
    (
        "sales2",
        "Trịnh Khánh Linh",
        "Nhân viên",
        "Kinh doanh",
        "HN",
        ["Employee"],
        "sales.mgr",
        dt.date(2025, 7, 7),
        False,
    ),
]

ITEMS = [
    ("NVM-GT-NIT", "Găng tay y tế nitrile hộp 100 cái", "Hộp", 185000, 120000),
    ("NVM-KT-4L", "Khẩu trang y tế 4 lớp hộp 50 cái", "Hộp", 65000, 38000),
    ("NVM-BT-5ML", "Bơm tiêm vô trùng 5ml", "Cái", 1800, 950),
    ("NVM-SK-500", "Dung dịch sát khuẩn tay nhanh 500ml", "Chai", 78000, 46000),
    ("NVM-KL-22G", "Kim luồn tĩnh mạch 22G", "Cái", 14500, 8800),
    ("NVM-QT-GLU", "Que thử đường huyết (hộp 50)", "Hộp", 320000, 215000),
    ("NVM-BG-VT", "Băng gạc vô trùng 10x10", "Túi", 42000, 25500),
    ("NVM-NK-DT", "Nhiệt kế điện tử đo trán", "Cái", 390000, 260000),
]
CUSTOMERS = [
    ("Bệnh viện Đa khoa Tâm Anh", "Bệnh viện", "0312345671"),
    ("Bệnh viện Chợ Rẫy", "Bệnh viện", "0300588569"),
    ("Phòng khám Đa khoa Hoàn Mỹ", "Phòng khám", "0301234567"),
    ("Nhà thuốc Long Châu Q1", "Nhà thuốc", "0316789012"),
    ("Bệnh viện Bạch Mai", "Bệnh viện", "0100110306"),
]
SUPPLIERS = [
    ("Công ty TNHH Thiết bị Y tế Á Châu", "0309876543"),
    ("Medi Supply Co., Ltd", "0311122334"),
]
WAREHOUSES = [("Kho Tổng HCM", "HCM"), ("Kho Hà Nội", "HN")]


@step("masters")
def seed_masters() -> None:
    for r in ROLES:
        ensure("Role", r, {"role_name": r})
    ensure(
        "Company",
        "Công ty CP Novamed",
        {
            "company_name": "Công ty CP Novamed",
            "abbr": "NVM",
            "default_currency": "VND",
            "country": "Vietnam",
        },
    )
    for d in DEPARTMENTS:
        ensure("Department", d, {"department_name": d, "company": "Công ty CP Novamed"})
    for code, label in BRANCHES.items():
        ensure("Branch", code, {"branch": code})
    for d in DESIGNATIONS:
        ensure("Designation", d, {"designation_name": d})
    for u in ("Cái", "Hộp", "Chai", "Túi", "Thùng", "Nos"):
        ensure("UOM", u, {"uom_name": u})
    ensure(
        "Item Group", "Vật tư y tế", {"item_group_name": "Vật tư y tế", "is_group": 0}
    )
    for code, name, uom, price, cost in ITEMS:
        if frappe.db.exists("Item", code):
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": code,
                "item_name": name,
                "item_group": "Vật tư y tế",
                "stock_uom": uom,
                "is_stock_item": 1,
                "has_batch_no": 1,
                "has_expiry_date": 1,
                "valuation_rate": cost,
                "standard_rate": price,
            }
        )
        doc.append("uoms", {"uom": uom, "conversion_factor": 1})
        if uom in ("Hộp", "Túi"):
            doc.append(
                "uoms", {"uom": "Túi", "conversion_factor": 1 if uom == "Túi" else 10}
            )
        doc.insert(ignore_permissions=True)
        ensure(
            "Item Price",
            f"{code}-STD",
            {
                "item_code": code,
                "price_list": "Standard Selling",
                "price_list_rate": price,
                "currency": "VND",
                "selling": 1,
            },
        )
    for name, kind, tax in CUSTOMERS:
        ensure(
            "Customer",
            name,
            {
                "customer_name": name,
                "customer_group": kind,
                "customer_type": "Company",
                "tax_id": tax,
                "territory": "Việt Nam",
                "market_segment": kind,
            },
        )
    for name, tax in SUPPLIERS:
        ensure(
            "Supplier",
            name,
            {"supplier_name": name, "tax_id": tax, "supplier_group": "Thiết bị y tế"},
        )
    for name, branch in WAREHOUSES:
        ensure(
            "Warehouse",
            name,
            {"warehouse_name": name, "company": "Công ty CP Novamed", "branch": branch},
        )
    for acct, root, typ in (
        ("Tiền mặt", "Asset", "Cash"),
        ("Ngân hàng Vietcombank", "Asset", "Bank"),
        ("Doanh thu bán hàng", "Income", ""),
        ("Giá vốn hàng bán", "Expense", ""),
    ):
        ensure(
            "Account",
            acct,
            {
                "account_name": acct,
                "company": "Công ty CP Novamed",
                "root_type": root,
                "account_type": typ,
                "is_group": 0,
            },
        )
    frappe.db.set_single_value(
        "Stock Settings",
        {"valuation_method": "FIFO", "stock_uom": "Nos", "item_naming_by": "Item Code"},
    )
    holidays = [
        ("2026-01-01", "Tết Dương lịch"),
        ("2026-02-16", "Tết Nguyên đán"),
        ("2026-02-17", "Tết Nguyên đán"),
        ("2026-02-18", "Tết Nguyên đán"),
        ("2026-02-19", "Tết Nguyên đán"),
        ("2026-02-20", "Tết Nguyên đán"),
        ("2026-04-27", "Giỗ Tổ Hùng Vương"),
        ("2026-04-30", "Ngày Giải phóng miền Nam"),
        ("2026-05-01", "Quốc tế Lao động"),
        ("2026-09-01", "Quốc khánh"),
        ("2026-09-02", "Quốc khánh"),
        ("2027-01-01", "Tết Dương lịch"),
        ("2027-02-05", "Tết Nguyên đán"),
        ("2027-02-08", "Tết Nguyên đán"),
        ("2027-02-09", "Tết Nguyên đán"),
    ]
    if not frappe.db.exists("Holiday List", "Lịch nghỉ Novamed 2026-2027"):
        hl = frappe.get_doc(
            {
                "doctype": "Holiday List",
                "holiday_list_name": "Lịch nghỉ Novamed 2026-2027",
                "from_date": "2026-01-01",
                "to_date": "2027-12-31",
            }
        )
        for day, label in holidays:
            hl.append("holidays", {"holiday_date": day, "description": label})
        hl.insert(ignore_permissions=True)
    for name, lat, lng, branch in (
        ("Trụ sở TP.HCM", 10.7769, 106.7009, "HCM"),
        ("Chi nhánh Hà Nội", 21.0285, 105.8542, "HN"),
    ):
        if not frappe.db.exists("Vita Geofence", {"geofence_name": name}):
            frappe.get_doc(
                {
                    "doctype": "Vita Geofence",
                    "geofence_name": name,
                    "lat": lat,
                    "lng": lng,
                    "radius_m": 150,
                    "branch": branch,
                }
            ).insert(ignore_permissions=True)


def _load_users_file() -> dict[str, Any]:
    try:
        return json.loads(boot.USERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"users": []}


@step("users+employees")
def seed_people() -> None:
    saved = _load_users_file()
    pw = {u["user"]: u["password"] for u in saved.get("users", [])}
    rows: list[dict[str, Any]] = []
    if not frappe.db.exists("User", "Administrator"):
        frappe.get_doc(
            {
                "doctype": "User",
                "email": "Administrator",
                "name": "Administrator",
                "first_name": "Administrator",
                "full_name": "Quản trị hệ thống",
                "enabled": 1,
                "user_type": "System User",
            }
        ).insert(ignore_permissions=True)
    admin = frappe.get_doc("User", "Administrator")
    admin.add_roles("System Manager", "Employee")
    rows.append(
        {
            "user": "Administrator",
            "password": pw.get("Administrator") or secrets.token_urlsafe(10),
            "full_name": "Quản trị hệ thống",
            "designation": "IT Admin",
            "roles": ["System Manager"],
        }
    )
    emp_by_tag: dict[str, str] = {}
    admin_emp = frappe.db.get_value("Employee", {"user_id": "Administrator"})
    if not admin_emp:
        admin_emp = (
            frappe.get_doc(
                {
                    "doctype": "Employee",
                    "employee_name": "Quản trị hệ thống",
                    "first_name": "Quản trị hệ thống",
                    "status": "Active",
                    "user_id": "Administrator",
                    "designation": "IT Admin",
                    "department": "Ban giám đốc",
                    "branch": "HCM",
                    "company": "Công ty CP Novamed",
                    "date_of_joining": dt.date(2018, 1, 1),
                    "holiday_list": "Lịch nghỉ Novamed 2026-2027",
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
    for tag, full, desig, dept, branch, roles, boss, joined, login in PEOPLE:
        user = email(tag)
        if login and not frappe.db.exists("User", user):
            doc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": user,
                    "first_name": full,
                    "full_name": full,
                    "enabled": 1,
                    "user_type": "System User",
                }
            )
            for r in roles:
                doc.append("roles", {"role": r})
            doc.insert(ignore_permissions=True)
        if login:
            rows.append(
                {
                    "user": user,
                    "password": pw.get(user) or secrets.token_urlsafe(10),
                    "full_name": full,
                    "designation": desig,
                    "roles": roles,
                }
            )
        ename = frappe.db.get_value("Employee", {"employee_name": full})
        if not ename:
            ename = (
                frappe.get_doc(
                    {
                        "doctype": "Employee",
                        "employee_name": full,
                        "first_name": full,
                        "status": "Active",
                        "user_id": user if login else None,
                        "designation": desig,
                        "department": dept,
                        "branch": branch,
                        "company": "Công ty CP Novamed",
                        "date_of_joining": joined,
                        "final_confirmation_date": joined + dt.timedelta(days=60),
                        "holiday_list": "Lịch nghỉ Novamed 2026-2027",
                        "reports_to": emp_by_tag.get(boss) if boss else None,
                        "gender": "Male"
                        if tag not in ("hr", "sales", "acc", "sales2")
                        else "Female",
                    }
                )
                .insert(ignore_permissions=True)
                .name
            )
        emp_by_tag[tag] = str(ename)
    # Ban giám đốc: CEO được miễn chấm công theo cấu hình mặc định (exempt_designations).
    boot.USERS_FILE.write_text(
        json.dumps(
            {
                "note": "Mật khẩu thử cho dev-live; KHÔNG commit (.local/ bị gitignore).",
                "users": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _full(
    modules: list[str], actions: list[str], scopes: list[str]
) -> list[dict[str, Any]]:
    return [
        {"module": m, "action": a, "scopes": scopes} for m in modules for a in actions
    ]


def build_matrix() -> dict[str, list[dict[str, Any]]]:
    from vita_erp.vita_core.registry import ALL_MODULES  # noqa: PLC0415

    allm = [m for m in ALL_MODULES if m != "mod_core"]
    every = [
        "read",
        "create",
        "write",
        "delete",
        "submit",
        "cancel",
        "approve",
        "export",
        "print",
        "view_cost_margin",
        "override_price",
        "lock_unlock",
        "manage_config",
        "edit_profile",
        "comment",
    ]
    own = ["OWN_ONLY"]
    own_dep = ["OWN_ONLY", "DEPARTMENT"]
    mgr_mods = [
        "mod_hrm",
        "mod_purchase",
        "mod_sales",
        "mod_crm",
        "mod_projects",
        "mod_collab",
        "mod_contracts",
        "mod_approvals",
        "mod_tender_kanban",
        "mod_retail",
        "mod_tender_moq",
    ]
    staff_mods = [
        "mod_hrm",
        "mod_purchase",
        "mod_sales",
        "mod_crm",
        "mod_projects",
        "mod_collab",
    ]
    m: dict[str, list[dict[str, Any]]] = {}
    m["IT Admin"] = _full(
        [*allm, "mod_core"], every, ["COMPANY_ALL"]
    )  # mod_core: màn Bật/Tắt module + Phân quyền (guard FE cần lock_unlock)
    m["CEO"] = _full(allm, every, ["COMPANY_ALL", "APPROVER_QUEUE"])
    mgr = _full(
        mgr_mods,
        ["read", "create", "write", "submit", "export", "print", "comment"],
        own_dep,
    )
    mgr += _full(
        ["mod_hrm", "mod_purchase", "mod_sales", "mod_projects", "mod_approvals"],
        ["approve"],
        ["APPROVER_QUEUE", "DEPARTMENT"],
    )
    mgr += _full(
        ["mod_hrm_comp", "mod_inventory", "mod_accounting_reports"],
        ["read"],
        ["DEPARTMENT"],
    )
    mgr += _full(["mod_sales"], ["override_price", "view_cost_margin"], ["DEPARTMENT"])
    m["Trưởng phòng"] = mgr
    hr = _full(
        ["mod_hrm", "mod_approvals", "mod_collab", "mod_projects"],
        ["read", "create", "write", "submit", "export", "print", "comment"],
        ["COMPANY_ALL"],
    )
    hr += _full(
        ["mod_hrm", "mod_approvals"], ["approve"], ["APPROVER_QUEUE", "DEPARTMENT"]
    )
    hr += _full(
        ["mod_hrm_comp"],
        [
            "read",
            "create",
            "write",
            "submit",
            "approve",
            "export",
            "view_cost_margin",
            "lock_unlock",
            "manage_config",
        ],
        ["COMPANY_ALL"],
    )
    m["Trưởng phòng nhân sự"] = hr
    m["Nhân viên"] = (
        _full(
            staff_mods, ["read", "create", "write", "submit", "cancel", "comment"], own
        )
        + _full(["mod_approvals"], ["read", "create"], own)
        + _full(
            [
                "mod_retail",
                "mod_inventory",
                "mod_hrm_comp",
                "mod_contracts",
                "mod_tender_kanban",
            ],
            ["read"],
            own,
        )
    )
    from vita_erp.vita_core import default_matrix  # noqa: PLC0415

    m["Thủ kho"] = default_matrix.warehouse_keeper()
    m["Kế toán"] = (
        _full(
            [
                "mod_accounting",
                "mod_accounting_reports",
                "mod_treasury",
                "mod_einvoice",
            ],
            [
                "read",
                "create",
                "write",
                "submit",
                "cancel",
                "approve",
                "export",
                "print",
            ],
            ["COMPANY_ALL"],
        )
        + _full(
            ["mod_sales", "mod_purchase", "mod_contracts"],
            ["read", "export"],
            ["COMPANY_ALL"],
        )
        + _full(["mod_hrm", "mod_collab"], ["read", "create", "write", "comment"], own)
        + _full(["mod_hrm_comp"], ["read"], own)
        + _full(
            ["mod_approvals"],
            ["read", "create", "approve"],
            ["OWN_ONLY", "APPROVER_QUEUE"],
        )
    )
    m["Nhân viên thực tập"] = _full(["mod_hrm"], ["read", "create"], own) + _full(
        ["mod_collab"], ["read"], own
    )
    for (
        pos,
        grants,
    ) in m.items():  # mọi vị trí cần mod_core:read để mở trang Tổng quan (guard FE); IT Admin đã có đủ
        if pos != "IT Admin" and not any(g["module"] == "mod_core" for g in grants):
            grants += _full(["mod_core"], ["read"], own)
    return m


@step("position-role-matrix")
def seed_matrix() -> None:
    from vita_erp.vita_core import frappe_api  # noqa: PLC0415

    with as_user("Administrator"):
        for pos, grants in build_matrix().items():
            frappe_api.upsert_position_role_matrix(pos, json.dumps(grants))


@step("module-flags")
def seed_flags() -> None:
    from vita_erp.setup.custom_fields import ensure_custom_fields  # noqa: PLC0415
    from vita_erp.setup.install import seed_module_configs  # noqa: PLC0415
    from vita_erp.vita_core import frappe_api  # noqa: PLC0415
    from vita_erp.vita_core.registry import ALL_MODULES  # noqa: PLC0415

    ensure_custom_fields()
    seed_module_configs()
    with as_user("Administrator"):
        flags = frappe_api.requested_modules()
        for m in ALL_MODULES:  # phụ thuộc cứng đứng trước nên bật theo thứ tự xuôi
            if m != "mod_core" and not flags.get(m):
                frappe_api.set_module(m, 1)
    frappe_api.warm_module_cache()


@step("settings")
def seed_settings() -> None:
    frappe.db.set_single_value(
        "Vita ERP Settings",
        {"vita_default_warehouse": "Kho Tổng HCM", "vita_approval_sla_hours": 48},
    )


def run() -> None:
    """Seed toàn bộ (idempotent). Gọi sau boot.init()."""
    frappe.set_user("Administrator")
    seed_masters()
    seed_people()
    seed_matrix()
    seed_flags()
    seed_settings()
    from . import seed_modules  # noqa: PLC0415

    seed_modules.run_all()
    boot.LOCAL_DIR.joinpath("seed_report.json").write_text(
        json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info("seed ok=%d failed=%d", len(REPORT["ok"]), len(REPORT["failed"]))
