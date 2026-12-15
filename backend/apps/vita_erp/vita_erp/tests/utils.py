"""Hàm dùng chung cho test tích hợp Frappe (FrappeTestCase, chạy ở CI bằng bench run-tests).

Nguyên tắc:
- Tự dựng dữ liệu: không phụ thuộc Company/Warehouse/Department của ERPNext (site CI không chạy
  setup wizard). Link tới master ngoài vita_erp (Department, Branch, Company) bỏ qua bằng
  `ignore_links`, chỉ tạo thật những master tối thiểu cần cho Item/Batch (UOM, Item Group).
- Tồn kho ghi thẳng dòng Stock Ledger Entry bằng SQL (các service đọc đúng bảng này), tránh kéo
  theo toàn bộ logic Stock Entry/Serial and Batch Bundle của ERPNext.
- FrappeTestCase rollback cả lớp ở cuối: fixture dựng ở setUpClass. Chỉ test song song (nhiều luồng,
  mỗi luồng một kết nối DB) mới phải commit thật và tự dọn.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import frappe

from vita_erp.setup.custom_fields import ensure_custom_fields
from vita_erp.vita_core import frappe_api, rbac, registry

try:  # Frappe v16: FrappeTestCase đã deprecated, dùng IntegrationTestCase; v15 vẫn dùng FrappeTestCase
    from frappe.tests import IntegrationTestCase as FrappeTestCase
except ImportError:  # pragma: no cover - chỉ chạy trên Frappe v15
    from frappe.tests.utils import FrappeTestCase

MODULE_CONFIG_DT = "Vita Module Config"
MATRIX_DT = "Vita Position Role Matrix"
SETTINGS_DT = "Vita ERP Settings"
RESERVATION_DT = "Vita Stock Reservation"
APPROVAL_DT = "Vita Approval Request"
TEST_DOMAIN = "vita-test.example.com"

NON_CORE_MODULES: tuple[str, ...] = tuple(m for m in registry.ALL_MODULES if m != "mod_core")
COMPANY_ALL = (rbac.Scope.COMPANY_ALL.value,)


# --------------------------------------------------------------------------------------
# Nền tảng
# --------------------------------------------------------------------------------------


def uid(prefix: str = "vt") -> str:
    """Tên duy nhất ngắn (tránh va chạm giữa các test cùng một giao dịch)."""
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def user_email(tag: str) -> str:
    return f"{tag}@{TEST_DOMAIN}"


def reset_caches() -> None:
    """Xoá cache Redis cờ module + ma trận quyền (rollback DB không rollback Redis)."""
    frappe_api._drop_module_cache()
    frappe_api._drop_matrix_cache()


class VitaTestCase(FrappeTestCase):
    """Nền chung: đặt lại người dùng + cache ở đầu/cuối lớp (FrappeTestCase tự rollback DB)."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        frappe.set_user("Administrator")
        reset_caches()
        cls.addClassCleanup(reset_caches)
        cls.addClassCleanup(frappe.set_user, "Administrator")

    def tearDown(self) -> None:
        frappe.set_user("Administrator")
        frappe.local.response.pop("http_status_code", None)
        super().tearDown()


@contextmanager
def as_user(user: str) -> Iterator[None]:
    previous = frappe.session.user
    frappe.set_user(user)
    try:
        yield
    finally:
        frappe.set_user(previous)


@contextmanager
def temp_conf(**values: Any) -> Iterator[None]:
    """Đặt tạm khoá site_config (frappe.conf) trong test, trả lại giá trị cũ khi thoát."""
    missing = object()
    old = {k: frappe.local.conf.get(k, missing) for k in values}
    frappe.local.conf.update(values)
    try:
        yield
    finally:
        for key, value in old.items():
            if value is missing:
                frappe.local.conf.pop(key, None)
            else:
                frappe.local.conf[key] = value


def set_vita_settings(**values: Any) -> None:
    """Ghi giá trị vào Vita ERP Settings (Single). list/dict được lưu dạng chuỗi JSON."""
    for key, value in values.items():
        stored = value if isinstance(value, str | int | float) else json.dumps(value)
        frappe.db.set_single_value(SETTINGS_DT, key, stored)
    cache = getattr(frappe.db, "value_cache", None)
    if isinstance(cache, dict):
        cache.pop(SETTINGS_DT, None)  # get_single_value cache theo kết nối


# --------------------------------------------------------------------------------------
# Người dùng, vị trí, nhân viên
# --------------------------------------------------------------------------------------


def get_or_create_user(email: str, roles: Iterable[str] = ("System Manager",)) -> str:
    if not frappe.db.exists("User", email):
        frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": email.split("@", maxsplit=1)[0],
                "enabled": 1,
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True)
    wanted = list(roles)
    if wanted:
        user = frappe.get_doc("User", email)
        have = {row.role for row in user.roles}
        missing = [r for r in wanted if r not in have]
        if missing:
            user.add_roles(*missing)
    return email


def get_or_create_designation(name: str) -> str:
    if not frappe.db.exists("Designation", name):
        frappe.get_doc({"doctype": "Designation", "designation_name": name}).insert(
            ignore_permissions=True
        )
    return name


def get_or_create_employee(
    user: str,
    designation: str,
    department: str | None = None,
    branch: str | None = None,
    company: str | None = None,
    *,
    joined: date = date(2020, 1, 1),
    confirmed: date | None = None,
    reports_to: str | None = None,
) -> str:
    """Employee gắn với `user`; có rồi thì cập nhật vị trí/phòng/chi nhánh. Trả về tên Employee."""
    existing = frappe.db.get_value("Employee", {"user_id": user})
    if existing:
        frappe.db.set_value(
            "Employee",
            existing,
            {"designation": designation, "department": department, "branch": branch},
        )
        return str(existing)
    if not frappe.db.exists("Gender", "Male"):  # site CI mới chưa có dữ liệu mặc định của wizard
        frappe.get_doc({"doctype": "Gender", "gender": "Male"}).insert(ignore_permissions=True)
    doc = frappe.get_doc(
        {
            "doctype": "Employee",
            "first_name": user.split("@", maxsplit=1)[0],
            "gender": "Male",
            "date_of_birth": date(1990, 1, 1),
            "date_of_joining": joined,
            "final_confirmation_date": confirmed,
            "status": "Active",
            "user_id": user,
            "designation": designation,
            "department": department,
            "branch": branch,
            "company": company,
            "reports_to": reports_to,
            "create_user_permission": 0,  # không sinh User Permission (sẽ thu hẹp quyền đọc)
        }
    )
    if frappe.get_meta("Employee").has_field("naming_series"):
        # Site CI mới chưa chọn series: Employee bắt buộc naming_series ở chế độ "Naming Series".
        doc.naming_series = "HR-EMP-"
    doc.insert(ignore_permissions=True, ignore_links=True, ignore_mandatory=True)
    return str(doc.name)


@dataclass(frozen=True)
class Actor:
    user: str
    employee: str
    designation: str


def full_grants(
    modules: Iterable[str] | None = None,
    scopes: Iterable[str] = COMPANY_ALL,
    actions: Iterable[str] | None = None,
) -> list[tuple[str, str, tuple[str, ...]]]:
    """Danh sách (module, action, scopes) cho set_matrix; mặc định mọi module (trừ core) x mọi action."""
    chosen = tuple(NON_CORE_MODULES if modules is None else modules)
    acts = tuple(rbac.ACTIONS if actions is None else actions)
    sc = tuple(scopes)
    return [(m, a, sc) for m in chosen for a in acts]


def set_matrix(position: str, grants: Iterable[tuple[str, str, Iterable[str]]]) -> None:
    """Thay toàn bộ dòng Vita Position Role Matrix của `position` (ghi thẳng, không qua API)."""
    get_or_create_designation(position)
    for name in frappe.get_all(MATRIX_DT, filters={"position": position}, pluck="name"):
        frappe.delete_doc(MATRIX_DT, name, ignore_permissions=True, force=True)
    for module, action, scopes in grants:
        frappe.get_doc(
            {
                "doctype": MATRIX_DT,
                "position": position,
                "module_id": module,
                "action": action,
                "scopes": ",".join(sorted(scopes)),
            }
        ).insert(ignore_permissions=True)
    frappe_api.invalidate_matrix_cache()


def make_actor(
    tag: str,
    *,
    designation: str | None = None,
    grants: Iterable[tuple[str, str, Iterable[str]]] | None = None,
    roles: Iterable[str] = ("System Manager",),
    department: str | None = None,
    branch: str | None = None,
    reports_to: str | None = None,
    joined: date = date(2020, 1, 1),
    confirmed: date | None = None,
) -> Actor:
    """User + Designation + Employee (+ ma trận nếu có `grants`).

    Vai trò mặc định System Manager vì DocPerm của DocType Vita chỉ cấp cho vai trò này: hook
    has_permission chỉ được từ chối thêm, không cấp thêm quyền cho vai trò khác.
    """
    position = designation or f"VT Pos {tag}"
    get_or_create_designation(position)
    user = get_or_create_user(user_email(tag), roles)
    employee = get_or_create_employee(
        user,
        position,
        department,
        branch,
        joined=joined,
        confirmed=confirmed,
        reports_to=reports_to,
    )
    if grants is not None:
        set_matrix(position, grants)
    return Actor(user, employee, position)


# --------------------------------------------------------------------------------------
# Cờ module
# --------------------------------------------------------------------------------------


def modules_on(off: Iterable[str] = ()) -> dict[str, bool]:
    """Mọi module bật, trừ `off` và các module phụ thuộc cứng vào chúng (inventory -> retail/tender)."""
    dropped = set(off)
    changed = True
    while changed:
        changed = False
        for module, deps in registry.HARD_DEPS.items():
            if module not in dropped and dropped & set(deps):
                dropped.add(module)
                changed = True
    return {m: m not in dropped for m in registry.ALL_MODULES}


def snapshot_module_flags() -> dict[str, int]:
    rows = frappe.get_all(MODULE_CONFIG_DT, fields=["module_id", "enabled"])
    return {r.module_id: int(r.enabled or 0) for r in rows}


def set_module_flags(flags: Mapping[str, bool]) -> None:
    """Ghi Vita Module Config rồi làm mới cache. Tắt theo thứ tự ngược, bật theo thứ tự xuôi để
    hook kiểm phụ thuộc cứng (validate_toggle) không bị vi phạm ở bước trung gian."""
    existing = {
        r.module_id: (r.name, int(r.enabled or 0))
        for r in frappe.get_all(MODULE_CONFIG_DT, fields=["name", "module_id", "enabled"])
    }
    ordered = [m for m in registry.ALL_MODULES if m in flags]
    turn_off = [m for m in reversed(ordered) if not flags[m]]
    turn_on = [m for m in ordered if flags[m]]
    for module in [*turn_off, *turn_on]:
        want = int(bool(flags[module]))
        if module in existing:
            name, have = existing[module]
            if have == want:
                continue
            doc = frappe.get_doc(MODULE_CONFIG_DT, name)
            doc.enabled = want
            doc.save(ignore_permissions=True)
        elif module == "mod_core" and not want:
            continue  # mod_core luôn bật, không có dòng "tắt"
        else:
            frappe.get_doc(
                {"doctype": MODULE_CONFIG_DT, "module_id": module, "enabled": want}
            ).insert(ignore_permissions=True)
    frappe_api.invalidate_module_cache()
    frappe_api.warm_module_cache()


def restore_module_flags(snapshot: Mapping[str, int]) -> None:
    """Trả Vita Module Config về `snapshot` bằng SQL thẳng (dùng sau test có commit thật)."""
    for row in frappe.get_all(MODULE_CONFIG_DT, fields=["name", "module_id"]):
        if row.module_id not in snapshot:
            frappe.db.delete(MODULE_CONFIG_DT, {"name": row.name})
        else:
            frappe.db.set_value(MODULE_CONFIG_DT, row.name, "enabled", snapshot[row.module_id])
    present = {r.module_id for r in frappe.get_all(MODULE_CONFIG_DT, fields=["module_id"])}
    for module, enabled in snapshot.items():
        if module not in present:
            frappe.get_doc(
                {"doctype": MODULE_CONFIG_DT, "module_id": module, "enabled": enabled}
            ).insert(ignore_permissions=True)
    frappe_api._drop_module_cache()


# --------------------------------------------------------------------------------------
# Item / Batch / tồn kho tối thiểu
# --------------------------------------------------------------------------------------


def ensure_masters() -> str:
    """UOM `Nos` và Item Group gốc nếu site chưa có (site CI không chạy setup wizard)."""
    if not frappe.db.exists("UOM", "Nos"):
        frappe.get_doc({"doctype": "UOM", "uom_name": "Nos"}).insert(ignore_permissions=True)
    return _ensure_root_item_group()


def _ensure_root_item_group() -> str:
    """Tên một Item Group dùng được. Ưu tiên "All Item Groups"; site đã đặt tên gốc khác thì dùng nhóm
    cha bất kỳ có sẵn; chưa có nhóm nào mới tạo gốc (NestedSet cần bỏ qua kiểm bắt buộc, và nếu
    việc dựng cây lỗi thì chèn thẳng một hàng gốc hợp lệ)."""
    group = "All Item Groups"
    if frappe.db.exists("Item Group", group):
        return group
    other = frappe.db.get_value("Item Group", {"is_group": 1})
    if other:
        return str(other)
    doc = frappe.get_doc({"doctype": "Item Group", "item_group_name": group, "is_group": 1})
    doc.flags.ignore_mandatory = True
    doc.flags.ignore_permissions = True
    try:
        doc.insert(ignore_permissions=True, ignore_mandatory=True)
    except Exception:  # dựng cây nested set lỗi trên site trống: chèn hàng gốc thẳng
        now = frappe.utils.now()
        frappe.db.sql(
            """insert into `tabItem Group`
               (name, creation, modified, modified_by, owner, docstatus, item_group_name,
                is_group, lft, rgt, parent_item_group)
               values (%s, %s, %s, 'Administrator', 'Administrator', 0, %s, 1, 1, 2, '')""",
            (group, now, now, group),
        )
    return group


def ensure_batch_fields() -> None:
    """Đảm bảo Custom Field CO/CQ trên Batch (after_install đã tạo; chạy lại vô hại)."""
    if not frappe.get_meta("Batch", cached=False).has_field("custom_co_status"):
        ensure_custom_fields()
        frappe.clear_cache(doctype="Batch")


def ensure_stock_settings() -> None:
    """Stock Settings phải có giá trị TRƯỚC khi tạo Item: Item.validate đọc valuation_method và
    stock_uom, còn tên Item phụ thuộc item_naming_by. Site CI chưa chạy setup wizard thì để trống."""
    meta = frappe.get_meta("Stock Settings")
    for field, default in (
        ("valuation_method", "FIFO"),
        ("stock_uom", "Nos"),
        ("item_naming_by", "Item Code"),
        # ERPNext v16: Item.has_batch_no chỉ bật được khi công tắc này bật (v15 không có field này)
        ("enable_serial_and_batch_no_for_item", 1),
    ):
        if meta.has_field(field) and not frappe.db.get_single_value("Stock Settings", field):
            frappe.db.set_single_value("Stock Settings", field, default)


def create_item(item_code: str | None = None) -> str:
    """Item có quản lý lô + hạn dùng. Trả về `name` thật (có thể khác item_code nếu site đặt tên khác)."""
    group = ensure_masters()
    ensure_stock_settings()
    doc = frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": item_code or uid("VT-ITEM"),
            "item_name": item_code or "Vita test item",
            "item_group": group,
            "stock_uom": "Nos",
            "is_stock_item": 1,
            "has_batch_no": 1,
            "has_expiry_date": 1,
            "create_new_batch": 0,
        }
    )
    doc.insert(ignore_permissions=True, ignore_links=True)
    return str(doc.name)


def create_batch(
    item: str,
    expiry: date,
    *,
    batch_id: str | None = None,
    manufacturing: date | None = None,
    co: str = "VERIFIED",
    cq: str = "VERIFIED",
    registration: str = "REG-VT",
) -> str:
    ensure_batch_fields()
    doc = frappe.get_doc(
        {
            "doctype": "Batch",
            "batch_id": batch_id or uid("VT-LOT"),
            "item": item,
            "expiry_date": expiry,
            "manufacturing_date": manufacturing or expiry - timedelta(days=730),
            "custom_co_status": co,
            "custom_cq_status": cq,
            "custom_registration_number": registration,
        }
    )
    doc.insert(ignore_permissions=True)
    return str(doc.name)


def ensure_warehouse(name: str) -> str:
    """Tạo dòng Warehouse tối thiểu (bỏ qua Company/validate của ERPNext) để API giữ chỗ tra được chi nhánh kho."""
    if not frappe.db.exists("Warehouse", name):
        doc = frappe.get_doc({"doctype": "Warehouse", "name": name, "warehouse_name": name})
        doc.flags.ignore_permissions = True
        doc.flags.ignore_links = True
        doc.flags.ignore_mandatory = True
        doc.flags.ignore_validate = True
        doc.db_insert()
    return name


def drop_warehouse(name: str) -> None:
    frappe.db.delete("Warehouse", {"name": name})
    frappe.db.commit()


def add_stock(item: str, warehouse: str, batch: str, qty: int | float | Decimal) -> str:
    """Ghi một dòng Stock Ledger Entry (nhập `qty` vào lô/kho) bằng SQL, đúng cột các service đọc."""
    name = frappe.generate_hash(length=12)
    now = frappe.utils.now()
    frappe.db.sql(
        """insert into `tabStock Ledger Entry`
           (name, creation, modified, modified_by, owner, docstatus, item_code, warehouse,
            batch_no, actual_qty, is_cancelled, posting_date, voucher_type, voucher_no)
           values (%s, %s, %s, 'Administrator', 'Administrator', 1, %s, %s, %s, %s, 0, %s,
                   'Stock Entry', %s)""",
        (name, now, now, item, warehouse, batch, float(qty), frappe.utils.nowdate(), uid("VT-SE")),
    )
    return name


def add_stock_via_bundle(item: str, warehouse: str, batch: str, qty: int | float | Decimal) -> str:
    """Nhập kho kiểu ERPNext v15: SLE KHÔNG có `batch_no`, số lượng lô nằm ở Serial and Batch Entry.

    `qty` mang dấu như v15 (nhập dương, xuất âm) và SLE.actual_qty bằng đúng giá trị đó. Ghi thẳng
    SQL (không dựng Serial and Batch Bundle đầy đủ): đủ cho phép nối parent = serial_and_batch_bundle.
    """
    bundle = uid("VT-SBB")
    now = frappe.utils.now()
    frappe.db.sql(
        """insert into `tabSerial and Batch Entry`
           (name, creation, modified, modified_by, owner, docstatus, idx, parent, parentfield,
            parenttype, batch_no, qty, warehouse)
           values (%s, %s, %s, 'Administrator', 'Administrator', 1, 1, %s, 'entries',
                   'Serial and Batch Bundle', %s, %s, %s)""",
        (frappe.generate_hash(length=12), now, now, bundle, batch, float(qty), warehouse),
    )
    name = frappe.generate_hash(length=12)
    frappe.db.sql(
        """insert into `tabStock Ledger Entry`
           (name, creation, modified, modified_by, owner, docstatus, item_code, warehouse,
            serial_and_batch_bundle, actual_qty, is_cancelled, posting_date, voucher_type,
            voucher_no)
           values (%s, %s, %s, 'Administrator', 'Administrator', 1, %s, %s, %s, %s, 0, %s,
                   'Stock Entry', %s)""",
        (name, now, now, item, warehouse, bundle, float(qty), frappe.utils.nowdate(), uid("VT-SE")),
    )
    return name


def reserved_total(item: str, status: str = "RESERVED") -> Decimal:
    value = frappe.db.sql(
        "select coalesce(sum(qty), 0) from `tabVita Stock Reservation` where item=%s and status=%s",
        (item, status),
    )[0][0]
    return Decimal(str(value))


def reservation_rows(reserved_for: str) -> list[Any]:
    return frappe.get_all(
        RESERVATION_DT,
        filters={"reserved_for": reserved_for},
        fields=["name", "item", "lot_id", "qty", "status", "release_reason"],
        order_by="creation asc, name asc",
    )


def purge_item(item: str) -> None:
    """Xoá item + lô + tồn + giữ chỗ của test đã commit thật (không dựa vào rollback)."""
    frappe.db.sql(
        """delete sbe from `tabSerial and Batch Entry` sbe
           join `tabStock Ledger Entry` sle on sle.serial_and_batch_bundle = sbe.parent
           where sle.item_code = %s""",
        (item,),
    )
    for table, field in (
        (RESERVATION_DT, "item"),
        ("Stock Ledger Entry", "item_code"),
        ("Batch", "item"),
    ):
        frappe.db.delete(table, {field: item})
    try:
        frappe.delete_doc("Item", item, force=True, ignore_permissions=True)
    except Exception:  # dọn rác: lỗi liên kết không được che lỗi test thật
        frappe.db.delete("Item", {"name": item})
    frappe.db.commit()


# --------------------------------------------------------------------------------------
# Chạy song song nhiều kết nối DB thật
# --------------------------------------------------------------------------------------


def run_in_site_threads(
    job: Callable[[int, threading.Barrier], Any],
    count: int,
    *,
    hold_seconds: float = 1.0,
    timeout: float = 120.0,
) -> list[Any]:
    """Chạy `job(index, barrier)` ở `count` luồng, mỗi luồng một frappe.init + kết nối DB riêng.

    Mỗi luồng mở giao dịch bằng một lần đọc, chờ hàng rào để cả nhóm xuất phát cùng lúc, chạy job,
    GIỮ `hold_seconds` (giữ khoá hàng) rồi mới commit: ép luồng sau phải chờ khoá và đọc lại sau
    commit của luồng trước. Kết quả mỗi luồng là giá trị job trả về hoặc đối tượng ngoại lệ.
    """
    frappe.db.commit()  # fixture dựng ở luồng chính phải commit TRƯỚC khi luồng con mở kết nối riêng
    site = frappe.local.site
    sites_path = frappe.local.sites_path
    barrier = threading.Barrier(count)
    results: list[Any] = [None] * count

    def runner(index: int) -> None:
        try:
            frappe.init(site=site, sites_path=sites_path)
            frappe.connect()
            try:
                frappe.db.sql("select count(*) from `tabVita Module Config`")  # mở giao dịch
                results[index] = job(index, barrier)
                time.sleep(hold_seconds)
                frappe.db.commit()
            except Exception as exc:  # trả ngoại lệ cho luồng chính xét
                results[index] = exc
                barrier.abort()
                frappe.db.rollback()
        except Exception as exc:
            results[index] = exc
            barrier.abort()
        finally:
            try:
                frappe.destroy()
            except Exception:
                pass

    threads = [threading.Thread(target=runner, args=(i,), daemon=True) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout)
    return results


def purge_actor(actor: Actor) -> None:
    """Xoá User/Employee/ma trận/vị trí của actor đã commit thật."""
    for dt, name in (("Employee", actor.employee), ("User", actor.user)):
        try:
            frappe.delete_doc(dt, name, force=True, ignore_permissions=True)
        except Exception:
            pass
    frappe.db.delete(MATRIX_DT, {"position": actor.designation})
    try:
        frappe.delete_doc("Designation", actor.designation, force=True, ignore_permissions=True)
    except Exception:
        pass
    frappe_api._drop_matrix_cache()
    frappe.db.commit()


def lines(*rows: Mapping[str, Any]) -> str:
    return json.dumps([dict(r) for r in rows])
