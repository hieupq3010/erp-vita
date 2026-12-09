# Gap status B (Thầu, Kho, Việc)

Định dạng: ID | trạng thái | route + file bằng chứng. Tất cả READY_FOR_LIVE_VERIFY: đã qua test/seed/API trên dev-live (8102), chưa xem bằng trình duyệt (xem quyết định 8).

Đường dẫn rút gọn: BE = backend/apps/vita_erp/vita_erp/modules, FE = frontend/src/modules.

## Việc
G032 | READY_FOR_LIVE_VERIFY | /vita/projects/my | BE/projects/{domain/tasks.py,services/task_service.py,api/tasks.py}, FE/projects/MyTasksView.vue
G033 | READY_FOR_LIVE_VERIFY | /vita/projects/my (list, theo hạn, kanban 4 cột) | MyTasksView.vue, design-system/BaseKanbanBoard.vue
G034 | READY_FOR_LIVE_VERIFY | /vita/projects/task/:name | task_service.py (return/extension/result/support/late/checklist/comment/attachment), WorkTaskDetailView.vue
G035 | READY_FOR_LIVE_VERIFY | /vita/projects/new | task_service.create_task, TaskCreateView.vue
G037 | READY_FOR_LIVE_VERIFY | /vita/projects/recurring | DocType Vita Recurring Task, task_service.run_recurring (hooks daily), RecurringTasksView.vue
G038 | READY_FOR_LIVE_VERIFY | /vita/projects/digest | DocType Vita Task Digest, send_daily_digest (cron 07:00), DigestView.vue, DigestPanel.vue

## Thầu
G066 | READY_FOR_LIVE_VERIFY | /vita/tender/kanban (Tạo gói thầu) | BE/tender_kanban/{domain/package.py,services/package_service.py,api/package.py}, FE/tender_kanban/ThauKanbanView.vue
G067 | READY_FOR_LIVE_VERIFY | /vita/tender/kanban/:name (đổi giai đoạn, 2 mức xem) | package_service.package_detail, TenderDetailView.vue
G068 | READY_FOR_LIVE_VERIFY | /vita/tender/kanban/:name (modal người phụ trách + quan sát <= 30) | package_service.set_people
G069 | READY_FOR_LIVE_VERIFY | /vita/tender/kanban/:name (giao việc theo mẫu <= 20, tạo Việc qua WorkItemPort) | package_service.create_tasks, composition_tender.py
G071 | READY_FOR_LIVE_VERIFY (phía Thầu) | RelatedTenderPackages.vue (props customer), TenderLinkPort | package_service.packages_for_customer. Nhúng vào Deal/Khách thuộc Agent C.
G072 | READY_FOR_LIVE_VERIFY | /vita/tender/control-tower, /vita/tender/:name (4 tab + phụ lục), /vita/tender/workspace (split-pane + Lot Inspector), /vita/tender/minmax, /vita/tender/baskets, /vita/tender/pools/:name | BE/tender_moq/{domain/tower.py,services/tower_service.py,api/tower.py}, FE/tender/*

## Kho
G073-G076, G078-G084 | READY_FOR_LIVE_VERIFY | /vita/inventory/{jobs,jobs/:name,issue,receipt,transfer,alerts,stock,wave,trips,cash} | BE/inventory_ops/{domain/wms.py,services/wms_service.py,api/wms.py}, composition_inventory_ops.py (FrappeStockPort), FE/inventory_ops/*

## Quyết định an toàn
1. Chủ hàng = Item.brand; mức đặt lại = Item.safety_stock.
2. Nhập kho, chuyến, bàn giao tiền là op_type mới của Vita Inventory Op (không thêm DocType).
3. FrappeStockPort ghi SLE trực tiếp (như adapter dev cũ), chưa cập nhật Bin. Đồng bộ định kỳ với chủ hàng chỉ có service apply_remote_sync (cần khóa API chủ hàng).
4. "Việc" nằm trong modules/projects (thư mục Agent A): chỉ thêm file mới + dòng route/menu/hook; không sửa project_service.py. Quyền OWN_ONLY cho người được giao xử lý bằng _record riêng trong task_service.
5. Đính kèm Việc lưu base64 trong DocType Vita Work Item Attachment (tối đa 5 MB, 10 tệp, whitelist MIME) vì dev shim không có File.
6. Seed ghi quyền thầu bằng user sales.mgr (ma trận mẫu của seed gốc không cấp tender cho "Nhân viên"); không sửa seed khác.
7. Cổng 5200 đã bị tiến trình khác chiếm; kiểm Vite bằng cổng 5201 (config tạm, đã xoá).
8. Trình duyệt trong khung Browser bị từ chối quyền vào 127.0.0.1:5201, nên chưa xem bố cục 1440/390; đã kiểm biên dịch Vite 14 view = 200, vue-tsc, eslint, knip, vitest. web-design-guidelines: quét tự động không thấy transition: all, outline: none, div/span @click, input thô không nhãn; chưa rà tay từng file.
9. Landed cost làm tròn nguyên VND bằng Largest Remainder, tổng phân bổ == tổng gốc (assert_invariant).
