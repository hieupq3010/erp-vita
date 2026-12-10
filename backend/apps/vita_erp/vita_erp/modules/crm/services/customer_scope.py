"""Data Scope cho Khách hàng (ERPNext `Customer`) trong mod_crm.

`Customer` không có cột phòng ban/chi nhánh và không đi qua hook `permission_query_conditions`, nên
mọi danh sách/chi tiết khách của CRM phải lọc ở đây (5 scope qua `apply_data_scope`):
- phạm vi theo CHỦ bản ghi (`owner`); DEPARTMENT/BRANCH_WAREHOUSE lấy phòng/chi nhánh của chủ từ Employee;
- khách xuất hiện trong một bản ghi chuyển đổi (Vita CRM Conversion) mà người gọi được đọc cũng thấy được
  (người chuyển Lead thành Khách phải mở được khách đó dù khách có sẵn do người khác tạo).
Không dùng quan hệ Deal để cấp quyền xem khách: Deal có thể trỏ tới khách bất kỳ.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import frappe  # type: ignore[import-not-found]

from vita_erp.vita_core.errors import NotFoundError, PermissionDeniedError
from vita_erp.vita_core.frappe_api import apply_data_scope

MODULE = "mod_crm"
CUSTOMER = "Customer"
CONVERSION = "Vita CRM Conversion"
OWNERSHIP = "Vita Customer Ownership"
SCAN_MAX = 5000


def visible_customer_names(rows: Iterable[dict[str, Any]]) -> set[str]:
    """Tên các khách trong `rows` (cần `name`, `owner`) mà người gọi được đọc ở mod_crm."""
    items = list(rows)
    seen = {
        str(r["name"]) for r in apply_data_scope(MODULE, "read", items, infer_org_from_owner=True)
    }
    rest = [str(r["name"]) for r in items if str(r["name"]) not in seen]
    if rest:
        conv = frappe.get_all(
            CONVERSION,
            filters={"customer": ["in", rest]},
            fields=["customer", "owner", "department", "branch"],
            limit_page_length=SCAN_MAX,
        )
        seen |= {str(c["customer"]) for c in apply_data_scope(MODULE, "read", conv)}
    rest = [n for n in rest if n not in seen]
    if rest:  # khách đang được GIAO cho mình (sở hữu còn hạn) thì mình phải mở được
        mine = frappe.get_all(
            OWNERSHIP,
            filters={
                "customer": ["in", rest],
                "status": "ACTIVE",
                "owner_user": frappe.session.user,
            },
            fields=["customer"],
            limit_page_length=SCAN_MAX,
        )
        seen |= {str(m["customer"]) for m in mine}
    return seen


def require_customer_visible(customer: str) -> None:
    """Không có khách -> 404; có nhưng ngoài scope của người gọi -> 403 OUT_OF_SCOPE."""
    row = (
        frappe.db.get_value(CUSTOMER, customer, ["name", "owner"], as_dict=True)
        if customer
        else None
    )
    if not row:
        raise NotFoundError(f"{CUSTOMER} {customer} not found")
    if str(row.name) not in visible_customer_names([{"name": row.name, "owner": row.owner}]):
        frappe.local.response["http_status_code"] = 403
        raise PermissionDeniedError("OUT_OF_SCOPE")
