from vita_erp.vita_core.doctype_map import DOCTYPE_MODULE, HOOK_PERMISSION, HOOK_QUERY

app_name = "vita_erp"
app_title = "Vita ERP"
app_publisher = "Novamed IT"
app_description = "Vita ERP v2 - modular monolith tren Frappe"
app_email = "it@novamed.vn"
app_license = "Proprietary"

required_apps = ["frappe", "erpnext"]

# SPA /vita/... do trang www/vita phuc vu (giong cach nvm_web lam voi /nvm). /api/vita/health va
# /api/vita/metrics khong co route website: Frappe xu ly moi /api/* truoc website router, nen dung
# truc tiep /api/method/vita_erp.vita_core.frappe_api.health|metrics (hoac rewrite o nginx, xem
# deploy/).
website_route_rules = [
    {"from_route": "/vita/<path:app_path>", "to_route": "vita"},
]

# X-Request-ID + số đo độ trễ/mã trạng thái (frappe.call truyền response/request theo tên tham số)
before_request = ["vita_erp.vita_core.request_context.before_request"]
after_request = ["vita_erp.vita_core.request_context.after_request"]

# Module Registry nap cau hinh bat/tat vao cache sau migrate
doc_events = {
    # Đóng dấu phòng ban/chi nhánh người tạo lên mọi chứng từ Vita (scope DEPARTMENT/BRANCH)
    "*": {"before_insert": "vita_erp.vita_core.frappe_api.stamp_scope"},
    "Vita Module Config": {
        "on_update": "vita_erp.vita_core.frappe_api.on_module_config_change",
        "on_trash": "vita_erp.vita_core.frappe_api.on_module_config_trash",
    },
    # Sửa ma trận quyền trên Desk cũng làm mới cache ma trận
    "Vita Position Role Matrix": {
        "on_update": "vita_erp.vita_core.frappe_api.on_matrix_change",
        "on_trash": "vita_erp.vita_core.frappe_api.on_matrix_change",
    },
    # Cờ đủ hồ sơ CO/CQ/số đăng ký của lô (hook tự kiểm cờ mod_tender_moq)
    "Batch": {
        "validate": "vita_erp.modules.tender_moq.services.batch_hooks.set_compliance_ready",
    },
    # Huỷ chứng từ thì trả 100% hàng đã giữ (hook tự kiểm cờ mod_inventory)
    "Sales Order": {
        "on_cancel": [
            "vita_erp.modules.inventory.services.reservation_hooks.on_document_cancel",
            "vita_erp.modules.inventory_ops.services.wms_service.on_sales_order_cancel",
        ],
        # Đơn bán đã duyệt -> việc kho (hook tự kiểm cờ mod_inventory_ops)
        "on_submit": "vita_erp.modules.inventory_ops.services.wms_service.on_sales_order_submit",
    },
    # status <-> giai_doan gói thầu luôn khớp ở mọi đường sửa (hook tự kiểm cờ mod_tender_kanban)
    "Vita Tender Package": {
        "validate": "vita_erp.modules.tender_kanban.services.package_hooks.reconcile_stage",
    },
    "Vita Sales Quotation": {
        "on_cancel": "vita_erp.modules.inventory.services.reservation_hooks.on_document_cancel",
        # Đơn bán VITA = báo giá đã xác nhận -> việc kho; huỷ đơn -> huỷ việc (hook tự kiểm cờ mod_inventory_ops)
        "on_update": "vita_erp.modules.inventory_ops.services.wms_service.on_quotation_update",
    },
}

# Hook riêng của Vita: nhận kết quả phiếu duyệt (APPROVED/REJECTED/CANCELLED). Module sở hữu chứng
# từ đăng ký handler(ref_doctype, ref_name, status, request_name); approvals không import chéo.
vita_approval_handlers = [
    "vita_erp.modules.purchase.services.approval_handler.on_approval_result",
    "vita_erp.modules.sales.services.approval_handler.on_approval_result",
    "vita_erp.modules.hrm.services.approval_handler.on_approval_result",
    "vita_erp.modules.approvals.services.exception_service.on_approval_result",
]

# Custom Field trên Sales Order/Batch (idempotent); sau cài: hàng cấu hình module + cache cờ module.
# Ma trận quyền KHÔNG được nạp sẵn (deny by default): xem docstring vita_erp.setup.install.
after_install = [
    "vita_erp.setup.custom_fields.ensure_custom_fields",
    "vita_erp.setup.install.seed_module_configs",
]
after_migrate = [
    "vita_erp.setup.custom_fields.ensure_custom_fields",
    # idempotent: thêm hàng cho module mới (parity), không ghi đè
    "vita_erp.setup.install.seed_module_configs",
    "vita_erp.vita_core.frappe_api.warm_module_cache",
]

# Phan quyen theo vi tri + bat/tat module cho moi DocType Vita (deny by default)
has_permission = dict.fromkeys(DOCTYPE_MODULE, HOOK_PERMISSION)
permission_query_conditions = dict.fromkeys(DOCTYPE_MODULE, HOOK_QUERY)

# Tac vu nen: nhac SLA T5 (khong bao gio tu duyet), het han hop dong
scheduler_events = {
    "hourly": [
        "vita_erp.modules.approvals.services.approval_service.send_sla_reminders",
        "vita_erp.modules.retail.services.jobs.hourly",
    ],
    "monthly": ["vita_erp.modules.hrm.services.accrual_service.recompute_leave_balances"],
    "cron": {
        "*/5 * * * *": [
            "vita_erp.modules.collab.services.reminder_service.send_event_reminders",
            "vita_erp.modules.crm.services.lead_ops_service.escalate_run",
        ],
        "0 7 * * *": ["vita_erp.modules.projects.services.task_service.send_daily_digest"],
        "0 6 * * 5": ["vita_erp.modules.retail.services.jobs.weekly_payout"],
        "0 6 5 * *": ["vita_erp.modules.retail.services.jobs.monthly_payout"],
    },
    "daily": [
        "vita_erp.modules.projects.services.task_service.run_recurring",
        "vita_erp.modules.contracts.services.contract_service.expire_due_contracts",
        "vita_erp.modules.inventory_ops.services.wms_service.purge_expired_pii",
        "vita_erp.modules.crm.services.sla_service.run_daily",
        "vita_erp.modules.crm.services.customer_ops_service.expire_daily",
        "vita_erp.modules.hrm.services.leave_service.return_handover_daily",
        "vita_erp.modules.tender_moq.services.demand_service.tender_auto_reorder",
        "vita_erp.modules.retail.services.jobs.daily",
    ],
}
