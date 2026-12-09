"""Khởi tạo sau khi cài app (idempotent): hàng cấu hình module + làm ấm cache cờ module.

Quyết định phân quyền ban đầu (đã chốt): KHÔNG nạp sẵn quyền nào vào `Vita Position Role Matrix`.
Mô hình là deny-by-default theo Vị trí (Designation): ma trận phải do System Manager cấu hình qua
`vita_core.frappe_api.upsert_position_role_matrix` (có kiểm hợp lệ + audit) hoặc form Desk, vì
không có
bộ quyền mặc định nào đủ an toàn cho mọi công ty. Sau cài: mod_core luôn bật, các module còn lại bật
nhưng chưa ai có quyền cho tới khi ma trận được cấu hình. Administrator vượt hook quyền như Frappe
quy định; System Manager khác không có dữ liệu nghiệp vụ nếu không có Vị trí được cấp quyền.
"""

from __future__ import annotations

from vita_erp.vita_core.parity_registry import PARITY_MODULES
from vita_erp.vita_core.registry import ALL_MODULES, ALWAYS_ON

CONFIG_DOCTYPE = "Vita Module Config"
# Module parity có cờ mặc định riêng (4 module cần khoá/webhook production mặc định TẮT).
PARITY_DEFAULT: dict[str, bool] = {m.module_key: m.default_enabled for m in PARITY_MODULES}


def modules_to_seed(existing: set[str]) -> list[str]:
    """Module cần có hàng cấu hình: mọi module trừ `mod_core` (luôn bật, không cấu hình), chưa có
    hàng.

    Thứ tự theo ALL_MODULES (phụ thuộc cứng luôn đứng trước nên hook kiểm phụ thuộc khi chèn không
    bị chặn).
    """
    return [m for m in ALL_MODULES if m not in ALWAYS_ON and m not in existing]


def seed_module_configs() -> int:
    """Chèn hàng `Vita Module Config` (enabled=1) cho module còn thiếu; KHÔNG ghi đè hàng đã có
    (quản
    trị viên có thể đã tắt module). Làm ấm cache cờ module. Trả số hàng vừa tạo."""
    import frappe  # type: ignore[import-not-found]

    from vita_erp.vita_core.frappe_api import warm_module_cache

    existing = {str(m) for m in frappe.get_all(CONFIG_DOCTYPE, pluck="module_id")}
    created = 0
    for module in modules_to_seed(existing):
        frappe.get_doc(
            {
                "doctype": CONFIG_DOCTYPE,
                "module_id": module,
                "enabled": int(PARITY_DEFAULT.get(module, True)),
            }
        ).insert(ignore_permissions=True)
        created += 1
    warm_module_cache()
    return created
