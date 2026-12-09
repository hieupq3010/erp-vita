# Gap status - Agent C (branch worktree-agent-ac866885c779796f8)

READY_FOR_LIVE_VERIFY = code + test xong, đã smoke qua dev-live (cổng 8103), chưa chạy CI tích hợp (FrappeTestCase).

## Shell
- G001 READY_FOR_LIVE_VERIFY | /vita/login logged out: 0 console.error, bootstrap guest-safe (đếm thật bằng trình duyệt) | vita_core/frappe_api.py, core/api.ts
- G002 BLOCKED | Web Push cần khoá VAPID và thư viện push, không có offline. Chuông trong ứng dụng đã chạy (G095).
- G003 READY_FOR_LIVE_VERIFY | Ctrl+K tìm kiếm toàn cục | vita_core/shell_api.py, design-system/CommandPalette.vue
- G004 READY_FOR_LIVE_VERIFY | trang chủ: khối việc, duyệt 2 bước, lý do từ chối | core/views/HomeView.vue
- G005 READY_FOR_LIVE_VERIFY | chip đã-xem | core/components/SeenChip.vue
- G006 READY_FOR_LIVE_VERIFY | ghim ứng dụng | shell_api.get_pins/set_pins
- G007 READY_FOR_LIVE_VERIFY (một phần) | BaseBottomNav; chưa có PWA/keep-alive
- G008 READY_FOR_LIVE_VERIFY | BaseBottomSheet, BaseComboSelect (tìm không dấu, bàn phím), BaseMoneyInput (chuỗi số, không float), BaseChatterThread | design-system/*, dùng trong /vita/treasury/handover
- G009 READY_FOR_LIVE_VERIFY | /vita/account | core/views/AccountView.vue
- G010 READY_FOR_LIVE_VERIFY | luồng trao đổi thêm/sửa/xoá (chỉ của mình) trên Deal, Lead và mọi chứng từ Mua/Bán/Hợp đồng | shell_api.list_notes/post_note/edit_note/delete_note, core/components/NotesThread.vue. Việc/HRM của Agent A chưa gắn (có thể dùng NotesThread).
- G011 BLOCKED | phụ thuộc Web Push như G002

## CRM
- G054-G064 READY_FOR_LIVE_VERIFY | /vita/crm, /leads, /leads/:id, /deals/:id, /funnel, /customers, /contacts, /customers/:id, /trash | modules/crm/*

## Duyệt / Mua / Bán / Hợp đồng
- G085, G087, G088, G089 READY_FOR_LIVE_VERIFY | danh sách mở chi tiết trong BaseSlideOverDrawer (ApprovalActionBar, nút In -> PrintPreviewModal, tab, NotesThread), nút "Mở toàn trang", Ctrl/Cmd+click vẫn điều hướng | core/views/DocListView.vue, DocDetailView.vue (cờ `peek` trong config 4 module)
- G086 READY_FOR_LIVE_VERIFY | lý do từ chối ghi Audit Log | approvals/api/endpoints.py

## Cài đặt / Hệ thống
- G090 READY_FOR_LIVE_VERIFY | /vita/admin ma trận quyền + /vita/admin/menu | admin/RbacMatrix.vue, vita_core/matrix_read_api.py
- G091 BLOCKED | thuộc phạm vi Agent A (HRM)
- G093 READY_FOR_LIVE_VERIFY | job daily đóng deal quá hạn SLA (ân hạn `vita_crm_deal_grace_days`=30), quét dry-run + đóng ở /vita/crm/funnel (quyền approve), nút "Mở lại deal" | crm/domain/deal_sla.py, services/sla_service.py, hooks.py
- G094 READY_FOR_LIVE_VERIFY | nhập lead CSV Bitrix/Odoo, dry-run bắt buộc trước commit, báo trùng SĐT | /vita/crm/import, crm/domain/lead_import.py, services/import_service.py
- G095 READY_FOR_LIVE_VERIFY | vita_core.notify + Vita Notification, chuông gộp phiếu duyệt + thông báo | vita_core/notify.py, notify_api.py, core/notifications.ts

## Kế toán / Quỹ / Bán lẻ
- G082 (Quỹ, KhoTien) READY_FOR_LIVE_VERIFY | /vita/treasury/handover: lập phiếu, người nhận xác nhận kèm ảnh phiếu ký, trừ phí ship ứng, tổng theo chủ hàng | treasury/domain/handover.py, services/handover_service.py, api/handover.py, Vita Cash Handover
- Sổ quỹ, Hóa đơn/Công nợ, báo cáo kế toán, khuyến mại compounding, tích lũy túi, hoa hồng: matrix không còn dòng thiếu (COMPLETE sẵn), không đổi.

## Kết quả kiểm (lần cuối)
- pytest backend/tests: pass; ruff check/format: sạch; lint-imports: 5 kept, 0 broken; z3_verify: 29/29 proved
- vue-tsc sạch; eslint sạch; knip sạch; vitest 220/220
- web-design-guidelines đã rà các file mới: bổ sung aria-autocomplete, spellcheck=false, overscroll-behavior, touch-action
- Live dev-live 8103 + Vite 5203: /vita/login chưa đăng nhập 0 console.error; drawer Mua hàng (ApprovalBar, In, trao đổi đăng được); handover; SLA quét/đóng/mở lại; import; thông báo; quyền từ chối đúng (403)

## Quyết định
1. Web Push BLOCKED, không giả lập.
2. Bootstrap cho guest trả `{guest: true}`.
3. Danh sách lead/deal lọc theo scope ma trận ở server; bản ghi mới ghi department/branch người tạo.
4. Thùng rác CRM dùng action `delete`; seed cấp `mod_crm.delete` cho Trưởng phòng (chỉ dev-live).
5. Quét SLA cần `mod_crm.approve` (CEO có, Trưởng phòng không); job daily chạy bằng hệ thống, bỏ qua khi module tắt.
6. Ghi chú trao đổi cần quyền đọc bản ghi; chỉ sửa/xoá của chính mình; văn bản thuần (gỡ thẻ HTML), tối đa 2000 ký tự.
7. Vita Cash Handover chỉ System Manager qua REST (quyết định 12), mọi thao tác đi qua service; người giao không tự xác nhận; ảnh phiếu ký là đường dẫn /files hoặc /private/files (chưa có tải tệp trong dev-live).
8. Nhập lead không bao giờ ghi khi dry-run; tối đa 2000 dòng.
9. `vite.config.ts` đọc `VITE_API_TARGET` để chạy dev-live cổng khác 8000.
10. E2E Playwright mock không chạy được ở đây: các spec click dòng danh sách vẫn giữ nguyên test-id, nhưng URL sau click ở Mua/Bán/Hợp đồng/Duyệt nay là danh sách + ngăn trượt.
