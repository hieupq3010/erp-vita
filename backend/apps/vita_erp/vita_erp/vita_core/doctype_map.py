"""Bảng DocType -> module (chuỗi thuần, vita_core không import modules.*).

Nguồn duy nhất cho hook has_permission / permission_query_conditions. Mỗi DocType mới phải
được thêm ở đây, nếu không test `test_doctype_map` sẽ fail.
"""

from __future__ import annotations

DOCTYPE_MODULE: dict[str, str] = {
    "Vita Approval Request": "mod_approvals",
    "Vita Approval Delegation": "mod_approvals",
    "Vita Purchase Request": "mod_purchase",
    "Vita Sales Quotation": "mod_sales",
    "Vita Contract": "mod_contracts",
    "Vita Stock Reservation": "mod_inventory",
    "Vita Invoice Draft": "mod_accounting",
    "Vita Price Rule": "mod_retail",
    "Vita Promotion": "mod_retail",
    "Vita Leave Request": "mod_hrm",
    "Vita Leave Balance": "mod_hrm",
    "Vita Checkin": "mod_hrm",
    "Vita Geofence": "mod_hrm",
    "Vita HRM Settings": "mod_hrm",
    "Vita Tender": "mod_tender_moq",
    "Vita Tender Call Off": "mod_tender_moq",
    "Vita Purchase Pool": "mod_tender_moq",
}

# DocType Single (không có hàng riêng để đọc owner/department/branch từ DB).
SINGLE_DOCTYPES: frozenset[str] = frozenset({"Vita HRM Settings"})

# Trạng thái phiếu duyệt còn mở (khớp approvals.domain.serialization.OPEN_STATUSES; chuỗi thuần để
# vita_core kiểm "phiếu duyệt của chứng từ" mà không import module).
APPROVAL_OPEN_STATUSES: tuple[str, ...] = ("PENDING", "PENDING_CEO_T5")

# DocType phiếu duyệt: cột `pending_approvers` phục vụ phạm vi APPROVER_QUEUE (chuỗi thuần).
APPROVAL_REQUEST_DOCTYPE = "Vita Approval Request"

# Hook Frappe: cùng một hàm cho mọi DocType trong bảng.
HOOK_PERMISSION = "vita_erp.vita_core.frappe_api.has_permission"
HOOK_QUERY = "vita_erp.vita_core.frappe_api.permission_query_conditions"
