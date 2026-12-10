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


TEMPLATES: dict[str, Any] = {"warehouse_keeper": warehouse_keeper}


def template_grants(name: str) -> list[dict[str, Any]]:
    from .errors import InvalidArgumentError

    fn = TEMPLATES.get(name)
    if fn is None:
        raise InvalidArgumentError(f"unknown template: {name}")
    out: list[dict[str, Any]] = fn()
    return out
