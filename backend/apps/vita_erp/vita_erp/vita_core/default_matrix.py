"""Mẫu quyền mặc định theo Vị trí (template) — KHÔNG tự nạp khi cài (deny by default).

Quản trị viên áp mẫu bằng `frappe_api.apply_position_template`; kết quả đi qua cùng đường
`upsert_position_role_matrix` (kiểm hợp lệ + audit). Mẫu chỉ là điểm khởi đầu, có thể chỉnh sau.
"""

from __future__ import annotations

from typing import Any

_WRITE = ("read", "create", "write", "submit", "cancel", "comment")


def _rows(
    modules: tuple[str, ...], actions: tuple[str, ...], scopes: tuple[str, ...]
) -> list[dict[str, Any]]:
    return [{"module": m, "action": a, "scopes": list(scopes)} for m in modules for a in actions]


def warehouse_keeper() -> list[dict[str, Any]]:
    """Thủ kho: kho của chi nhánh mình (BRANCH_WAREHOUSE) + chứng từ do mình lập (OWN_ONLY).

    Không có COMPANY_ALL/DEPARTMENT, không xem giá vốn, không export; duyệt chỉ trong kho mình.
    """
    own_branch = ("BRANCH_WAREHOUSE", "OWN_ONLY")
    return [
        *_rows(
            ("mod_core",), ("read",), ("OWN_ONLY",)
        ),  # trang Tổng quan: guard FE cần mod_core:read
        *_rows(("mod_inventory", "mod_inventory_ops", "mod_tender_moq"), _WRITE, own_branch),
        *_rows(("mod_inventory", "mod_tender_moq"), ("lock_unlock",), ("BRANCH_WAREHOUSE",)),
        *_rows(("mod_inventory_ops",), ("approve",), ("BRANCH_WAREHOUSE",)),
        *_rows(("mod_treasury",), ("read", "create", "write"), ("BRANCH_WAREHOUSE",)),
        *_rows(("mod_hrm", "mod_collab"), ("read", "create", "write", "comment"), ("OWN_ONLY",)),
        *_rows(("mod_approvals",), ("read", "create"), ("OWN_ONLY",)),
    ]


# ---- 10 vai Novamed còn lại (A-001): điểm khởi đầu, quản trị viên áp bằng apply_position_template ----
_OWN = ("OWN_ONLY",)
_DEPT = ("DEPARTMENT", "OWN_ONLY")
_ALL = ("COMPANY_ALL",)
_SELF_SERVICE = (  # mọi nhân viên: Tổng quan, đơn từ/chấm công của mình, trao đổi, gửi duyệt
    *_rows(("mod_core",), ("read",), _OWN),
    *_rows(
        ("mod_hrm", "mod_hrm_comp", "mod_collab", "mod_projects"),
        ("read", "create", "write", "comment"),
        _OWN,
    ),
    *_rows(("mod_approvals",), ("read", "create"), _OWN),
)
_SALES_MODULES = ("mod_crm", "mod_sales", "mod_contracts", "mod_retail", "mod_tender_kanban")


def employee() -> list[dict[str, Any]]:
    """Nhân viên (kể cả thực tập mở rộng sau): chỉ việc của mình."""
    return [dict(r) for r in _SELF_SERVICE]


def sales() -> list[dict[str, Any]]:
    """Kinh doanh: khách/deal/báo giá do mình phụ trách; không xem giá vốn."""
    return [
        *employee(),
        *_rows(_SALES_MODULES, _WRITE, _OWN),
        *_rows(("mod_inventory", "mod_inventory_ops", "mod_tender_moq"), ("read",), _OWN),
    ]


def sales_admin() -> list[dict[str, Any]]:
    """Sale Admin: nhập liệu cho cả phòng KD, in và xuất chứng từ; không duyệt."""
    return [
        *employee(),
        *_rows(_SALES_MODULES, (*_WRITE, "print", "export"), _DEPT),
        *_rows(
            ("mod_inventory", "mod_inventory_ops", "mod_tender_moq", "mod_purchase"),
            ("read",),
            _DEPT,
        ),
    ]


def sales_manager() -> list[dict[str, Any]]:
    """Quản lý KD: cả phòng, duyệt trong phòng, xem giá vốn/biên lợi nhuận, ghi đè giá."""
    return [
        *employee(),
        *_rows(
            _SALES_MODULES,
            (*_WRITE, "approve", "print", "export", "view_cost_margin", "override_price"),
            _DEPT,
        ),
        *_rows(
            ("mod_inventory", "mod_inventory_ops", "mod_tender_moq", "mod_purchase"),
            ("read", "create"),
            _DEPT,
        ),
        *_rows(("mod_approvals",), ("approve",), ("APPROVER_QUEUE",)),
        *_rows(("mod_hrm",), ("read",), _DEPT),
    ]


def technician() -> list[dict[str, Any]]:
    """Kỹ thuật: phiếu kỹ thuật được giao (CRM, chỉ của mình), tồn kho chỉ đọc."""
    return [
        *employee(),
        *_rows(("mod_crm",), ("read", "write", "comment"), _OWN),
        *_rows(("mod_inventory", "mod_inventory_ops"), ("read",), _OWN),
    ]


def hr_admin() -> list[dict[str, Any]]:
    """HC-NS-KT: toàn công ty về nhân sự/chấm công/chính sách; duyệt đơn từ; xuất bảng công."""
    return [
        *employee(),
        *_rows(
            ("mod_hrm", "mod_hrm_comp"),
            (*_WRITE, "approve", "export", "print", "manage_config", "edit_profile", "lock_unlock"),
            _ALL,
        ),
        *_rows(("mod_approvals",), ("approve",), ("APPROVER_QUEUE",)),
        *_rows(("mod_collab",), ("read", "create", "write", "comment"), _ALL),
    ]


def chief_accountant() -> list[dict[str, Any]]:
    """Kế toán trưởng: tài chính toàn công ty, giá vốn, khoá sổ; duyệt mua/thanh toán."""
    fin = (
        "mod_accounting",
        "mod_treasury",
        "mod_accounting_reports",
        "mod_einvoice",
        "mod_purchase",
        "mod_sales",
    )
    return [
        *employee(),
        *_rows(
            fin, (*_WRITE, "approve", "export", "print", "view_cost_margin", "lock_unlock"), _ALL
        ),
        *_rows(("mod_approvals",), ("approve",), ("APPROVER_QUEUE",)),
        *_rows(
            ("mod_inventory", "mod_inventory_ops", "mod_contracts", "mod_hrm_comp"),
            ("read", "export"),
            _ALL,
        ),
    ]


def deputy_ceo() -> list[dict[str, Any]]:
    """Phó TGĐ: xem và duyệt toàn công ty như TGĐ nhưng không khoá kỳ, không ghi đè giá."""
    mods = tuple(m for m in _all_modules() if m != "mod_core")
    return [
        *_rows(("mod_core",), ("read",), _ALL),
        *_rows(
            mods,
            (
                "read",
                "create",
                "write",
                "submit",
                "approve",
                "export",
                "print",
                "comment",
                "view_cost_margin",
            ),
            _ALL,
        ),
    ]


def ceo() -> list[dict[str, Any]]:
    """Tổng giám đốc: toàn quyền nghiệp vụ trên toàn công ty (cấp duyệt T5)."""
    mods = tuple(m for m in _all_modules() if m != "mod_core")
    return [
        *_rows(("mod_core",), ("read",), _ALL),
        *_rows(mods, ("read", "create", "write", "submit", "cancel", "approve", "export", "print", "comment",
                      "view_cost_margin", "override_price", "lock_unlock", "manage_config", "edit_profile"), _ALL),
    ]  # fmt: skip


def _all_modules() -> tuple[str, ...]:
    from .registry import ALL_MODULES

    return ALL_MODULES


TEMPLATES: dict[str, Any] = {
    "warehouse_keeper": warehouse_keeper,
    "employee": employee,
    "sales": sales,
    "sales_admin": sales_admin,
    "sales_manager": sales_manager,
    "technician": technician,
    "hr_admin": hr_admin,
    "chief_accountant": chief_accountant,
    "deputy_ceo": deputy_ceo,
    "ceo": ceo,
}


def template_grants(name: str) -> list[dict[str, Any]]:
    from .errors import InvalidArgumentError

    fn = TEMPLATES.get(name)
    if fn is None:
        raise InvalidArgumentError(f"unknown template: {name}")
    return _merge(fn())


def _merge(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gộp dòng trùng (module, action): hợp các scope (mẫu ghép từ nhiều khối)."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        key = (str(r["module"]), str(r["action"]))
        if key in seen:
            seen[key]["scopes"] = sorted(set(seen[key]["scopes"]) | set(r["scopes"]))
        else:
            seen[key] = {"module": key[0], "action": key[1], "scopes": list(r["scopes"])}
    return list(seen.values())
