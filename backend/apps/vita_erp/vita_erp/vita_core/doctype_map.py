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
    "Vita Partner": "mod_retail",
    "Vita Commission Entry": "mod_retail",
    "Vita Payout Batch": "mod_retail",
    "Vita Partner Otp": "mod_retail",
    "Vita Voucher": "mod_retail",
    "Vita Voucher Redemption": "mod_retail",
    "Vita Customer Birthday": "mod_retail",
    "Vita Retail Order": "mod_retail",
    "Vita Subscription Plan": "mod_retail",
    "Vita Price History": "mod_retail",
    "Vita Leave Request": "mod_hrm",
    "Vita Leave Balance": "mod_hrm",
    "Vita Checkin": "mod_hrm",
    "Vita Employee Position": "mod_hrm",
    "Vita Geofence": "mod_hrm",
    "Vita HRM Settings": "mod_hrm",
    "Vita Tender": "mod_tender_moq",
    "Vita Tender Call Off": "mod_tender_moq",
    "Vita Purchase Pool": "mod_tender_moq",
    "Vita Tender Annex": "mod_tender_moq",
    "Vita Replenish Rule": "mod_tender_moq",
    "Vita Pool Line": "mod_tender_moq",
    "Vita Landed Cost Entry": "mod_tender_moq",
    "Vita Tender Item": "mod_tender_moq",
    "Vita Call Off Line": "mod_tender_moq",
    "Vita Tender Document": "mod_tender_moq",
    "Vita Tender Delivery": "mod_tender_moq",
    "Vita Demand Request": "mod_tender_moq",
    "Vita Tender PO": "mod_tender_moq",
    "Vita Recurring Task": "mod_projects",
    "Vita Task Digest": "mod_projects",
    "Vita Work Item Attachment": "mod_projects",
    # --- 12 module parity (Phiên #2) ---
    "Vita Calendar Event": "mod_collab",
    "Vita Chat Channel": "mod_collab",
    "Vita Chat Message": "mod_collab",
    "Vita Meeting": "mod_collab",
    "Vita CRM Contact": "mod_crm",
    "Vita CRM Conversion": "mod_crm",
    "Vita Deal": "mod_crm",
    "Vita Lead": "mod_crm",
    "Vita Sales Target": "mod_crm",
    "Vita Lead Outcome": "mod_crm",
    "Vita Sales Duty": "mod_crm",
    "Vita Customer Segment": "mod_crm",
    "Vita Customer Ownership": "mod_crm",
    "Vita Data Change Request": "mod_crm",
    "Vita Service Ticket": "mod_crm",
    "Vita E-Invoice": "mod_einvoice",
    "Vita E-Invoice Log": "mod_einvoice",
    "Vita Comp Rule": "mod_hrm_comp",
    "Vita Comp Run": "mod_hrm_comp",
    "Vita Policy": "mod_hrm_comp",
    "Vita Announcement": "mod_hrm_comp",
    "Vita Announcement Receipt": "mod_hrm_comp",
    "Vita Exception Request": "mod_approvals",
    "Vita Policy Ack": "mod_hrm_comp",
    "Vita Policy Version": "mod_hrm_comp",
    "Vita Timesheet Month": "mod_hrm_comp",
    "Vita Inventory Op": "mod_inventory_ops",
    "Vita Project": "mod_projects",
    "Vita Project Risk": "mod_projects",
    "Vita Work Item": "mod_projects",
    "Vita Tender Package": "mod_tender_kanban",
    "Vita Tender Package Task": "mod_tender_kanban",
    "Vita Cash Entry": "mod_treasury",
    "Vita Cash Import Batch": "mod_treasury",
    "Vita Cashbook": "mod_treasury",
    "Vita Warehouse Cash Shift": "mod_treasury",
    "Vita Cash Handover": "mod_treasury",
    "Vita Omni Conversation": "mod_omnichannel",
    "Vita Omni Message": "mod_omnichannel",
    "Vita Channel Account": "mod_omnichannel",
    "Vita Ad Spend": "mod_omnichannel",
    "Vita Omni Post": "mod_omnichannel",
    "Vita Integration Token": "mod_omnichannel",
    "Vita PayOS Link": "mod_treasury",
    "Vita Payment Voucher": "mod_treasury",
    "Vita Receipt Allocation": "mod_treasury",
    "Vita Bank Webhook Event": "mod_treasury",
    "Vita AI Usage Log": "mod_ai_copilot",
    "Vita KB Article": "mod_portal_miniapp",
}

# DocType con (istable): không có hook quyền riêng, quyền theo DocType cha.
CHILD_DOCTYPES: frozenset[str] = frozenset({"Vita Deal Line", "Vita Tender Package Watcher"})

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
