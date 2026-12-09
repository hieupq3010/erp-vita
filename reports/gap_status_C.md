# Gap status - Agent C (branch worktree-agent-ac866885c779796f8)

Trạng thái theo từng ID. READY_FOR_LIVE_VERIFY = code + test xong, đã smoke qua dev-live (cổng 8103); chưa chạy CI tích hợp.

## Shell
- G001 READY_FOR_LIVE_VERIFY | /vita/login, bootstrap guest-safe (0 request 401) | vita_core/frappe_api.py, core/api.ts
- G002 BLOCKED | Web Push cần khoá VAPID và thư viện push, không có offline
- G003 READY_FOR_LIVE_VERIFY | Ctrl+K tìm kiếm toàn cục | vita_core/shell_api.py, design-system/CommandPalette.vue
- G004 READY_FOR_LIVE_VERIFY | trang chủ có khối việc cần làm, duyệt 2 bước, lý do từ chối | core/views/HomeView.vue
- G005 READY_FOR_LIVE_VERIFY | chip đã-xem | core/components/SeenChip.vue, Vita Seen Record
- G006 READY_FOR_LIVE_VERIFY | ghim ứng dụng | shell_api.get_pins/set_pins
- G007 READY_FOR_LIVE_VERIFY (một phần) | BaseBottomNav; chưa có PWA/keep-alive
- G008 BLOCKED | bộ component chung mới có BaseKanbanBoard, BaseBottomNav; phần còn lại chưa làm
- G009 READY_FOR_LIVE_VERIFY | /vita/account | core/views/AccountView.vue
- G010 BLOCKED | CRUD chatter chưa làm
- G011 BLOCKED | phụ thuộc Web Push như G002

## CRM
- G054-G064 READY_FOR_LIVE_VERIFY | /vita/crm, /crm/leads, /crm/leads/:id, /crm/deals/:id, /crm/funnel, /crm/customers, /crm/contacts, /crm/customers/:id, /crm/trash | modules/crm/*, crm/services/workspace_service.py, seed_C.py

## Duyệt / Cài đặt / Hệ thống
- G086 READY_FOR_LIVE_VERIFY | lý do từ chối được ghi Audit Log | approvals/api/endpoints.py
- G090 READY_FOR_LIVE_VERIFY | /vita/admin (ma trận quyền theo module x hành động x scope) | admin/RbacMatrix.vue, vita_core/matrix_read_api.py
- G091 BLOCKED | cài đặt HRM thuộc phạm vi Agent A
- G093 BLOCKED | job SLA deal chưa làm
- G094 BLOCKED | importer chưa làm
- G095 BLOCKED | notification hub chưa làm
- Menu theo vị trí: /vita/admin/menu READY_FOR_LIVE_VERIFY | admin/MenuConfigView.vue, Vita Menu Config

## Chưa làm (hết ngân sách)
G085, G087-G089 (nâng lên chuẩn Base: drawer + ApprovalBar + Chatter + Print Preview), Kế toán, Quỹ, Bán lẻ.

## Kết quả kiểm
- pytest backend/tests: pass (0 lỗi)
- ruff check/format: sạch
- lint-imports: 5 kept, 0 broken
- z3_verify: 29/29 proved
- vue-tsc: sạch; eslint: sạch; vitest: 215/215; knip: không báo lỗi
- Live smoke dev-live 8103: guest bootstrap, search, lead/deal/customer, seen, pins, account, trash (quyền), matrix, menu config đều đúng; kiểm quyền phạm vi OK.

## Quyết định
1. Web Push để BLOCKED, không giả lập.
2. Bootstrap cho phép guest và trả `{guest: true}` để /login không sinh lỗi 401 trong console.
3. Danh sách lead/deal lọc theo `action_predicate(read)` ở server (theo scope ma trận); lead/deal mới ghi department/branch của người tạo.
4. Thùng rác CRM dùng action `delete`. Seed cấp `mod_crm.delete` COMPANY_ALL cho vị trí Trưởng phòng qua API ma trận thật (chỉ môi trường dev-live).
5. `/vita/account` không phụ thuộc ma trận module (mọi người dùng đăng nhập).
6. Phễu có chip phạm vi hiển thị cho mọi người; server quyết định dữ liệu trả về.
7. Menu theo vị trí chỉ áp lên mục menu đã có, route kiểm bằng regex `/vita/...`, tối đa số mục cố định.
8. Lý do từ chối ghi vào Audit Log từ endpoint vì service `act` không nhận lý do.
9. `vite.config.ts` đọc `VITE_API_TARGET` để chạy dev-live cổng khác 8000.
10. Chưa chạy `web-design-guidelines` review đầy đủ.
