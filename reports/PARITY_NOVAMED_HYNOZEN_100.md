# PARITY_NOVAMED_HYNOZEN_100 (Wave 3.3)

Bảng đối chiếu chức năng của hai hệ thống nguồn với VITA hiện tại. Ngày 2026-12-10. Báo cáo chỉ đọc mã; không sửa mã sản phẩm.

## 0. Phạm vi, nguồn, quy ước

**Nguồn đã đọc.**
- Novamed: mã local `E:\erp-novamed\apps\nvm_web` (router `frontend\src\main.js`, 41 view, 52 component, `nvm_web\*.py`, `api\*.py`, `hooks.py`, `persona.py`) và `E:\erp-novamed\nvm novamed\nvm_setup*.py` (Server Script `NVM - ...`, DocType `NVM *`).
- Hynozen: `E:\erp-hynozen\frontend\src` (router `main.js`, 27 route, 32 view, 22 component), `E:\erp-hynozen\hynozen` (app v0.19: `api\*.py` 27 tệp, `services\*.py`, `hooks.py`, `www\`, DocType, Desk page/report) và `E:\erp-hynozen\miniapp`. Các thư mục `hynozen 0.15...v10`, `releases`, zip là bản cũ/trùng; zip `0.20.0` có cùng bộ `api\*.py` với v0.19, zip `0.22.0` chỉ có 2 mục (không dùng).
- VITA: `frontend/src/{routes.ts,router/*,modules/*}`, `backend/apps/vita_erp/vita_erp/{vita_core,modules}`, `hooks.py`, `frontend/e2e/live-*.spec.ts`, `reports/live_crawl.json`, `reports/gap_status_A..E.md`, `reports/GAP_NOVAMED_100_MATRIX.md`, `PARITY_MANIFEST.md`.

**Chrome (extension).** Không có tab Chrome nào của phiên này đang mở `erp.novamed.vn/nvm/` hoặc `erp.hynozen.vn/sw/` (nhóm tab rỗng), nên em KHÔNG tạo tab mới và KHÔNG quan sát giao diện sống của hai hệ thống. Toàn bộ cột "Nguồn" dựa vào mã local (file:dòng). Rủi ro: bản chạy trên máy chủ có thể lệch bản local (ví dụ cấu hình Server Script chỉnh tay trên site); mục C.3 liệt kê những chỗ cần đối chiếu bằng mắt.

**Viết tắt đường dẫn.**
- Nguồn: `NV` = `E:\erp-novamed\apps\nvm_web\frontend\src`; `NB` = `E:\erp-novamed\apps\nvm_web\nvm_web`; `NS` = `E:\erp-novamed\nvm novamed`; `HY` = `E:\erp-hynozen\frontend\src`; `HB` = `E:\erp-hynozen\hynozen`.
- VITA: `FE` = `frontend/src/modules`; `BE` = `backend/apps/vita_erp/vita_erp/modules`; `VC` = `backend/apps/vita_erp/vita_erp/vita_core`; API viết `module.tệp.hàm` (ví dụ `crm.crm.move_deal`).

**Định nghĩa trạng thái (chặt hơn ma trận GAP_NOVAMED_100).**
- `VERIFIED_LIVE`: có route trong router, có API, và (a) route-level: chuỗi route có trong `frontend/e2e/live-*.spec.ts` (S) hoặc `reports/live_crawl.json` (C); (b) hành vi/nút/tab: hàm API hoặc luồng UI đó được một test live (`live-full-verification` 2.x/3/4, `live-g072`, `live-wave3-ui`, `live-kanban-dnd`) gọi thật. Crawl chỉ chứng minh "màn mở được, 0 lỗi console", không chứng minh từng nút.
- `IMPLEMENTED_NOT_LIVE_COVERED`: có mã + API + route, nhưng hành vi cụ thể chưa có test live nào gọi (chỉ có smoke của agent trong `gap_status_*.md`, test mock Playwright, hoặc test đơn vị).
- `PARTIAL`: có một phần (thiếu nút/tab/trường/luật so với nguồn).
- `MISSING`: không có màn/API tương ứng.
- `NOT_APPLICABLE`: cố ý bỏ (quyết định trong CLAUDE.md, dead code nguồn, hạ tầng nguồn không có nghĩa trong VITA), kèm lý do.

Lưu ý quan trọng: `live_crawl.json` (ghi 2026-12-10 00:16) là danh sách 89 route tĩnh, cũ hơn một số route mới (`/vita/tender/dashboard`, `/vita/treasury/import`, `/vita/hrm/policy-admin`, `/vita/hrm/pay-rules`...). Các route đó chỉ được đánh S nếu chuỗi route có trong spec live. Test `1b` của `live-full-verification.spec.ts` có crawl động toàn bộ `router.getRoutes()` nhưng em không tính nó là bằng chứng theo từng route vì không liệt kê tên route (xem MORNING_REPORT: 111-112 route, 0 lỗi). Em không chạy lại test live trong phiên này.

Quy tắc đọc: dòng bắt đầu bằng "Route ..." đánh `VERIFIED_LIVE` chỉ khẳng định route + API tải dữ liệu chính đã được mở/gọi live; các nút/luồng đi kèm mà chưa có test live được nêu ở cột Ghi chú hoặc tách thành dòng `IMPLEMENTED_NOT_LIVE_COVERED` riêng. Cột Ghi chú dùng "S" = chuỗi route/hàm API có trong spec live, "C" = có trong `live_crawl.json`.

---

## PHẦN A. NOVAMED (`erp.novamed.vn/nvm/` ↔ `E:\erp-novamed`) ↔ VITA

### A1. Vai trò, quyền, điều hướng theo vị trí

| ID | Mô tả (nguồn có gì) | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-001 | 11 vai trò Frappe ↔ persona: NVM CEO, Phó TGĐ, Quản lý KD, Sale Admin, Kinh doanh, Kế toán trưởng, HC-NS-KT, Kỹ thuật, Thủ kho, Nhân viên, Khách | NB/persona.py:11-19 | Vị trí (Designation) + `Vita Position Role Matrix`; `/vita/admin/rbac` (RbacMatrix.vue); VC/matrix_admin.py, VC/default_matrix.py | PARTIAL | Ma trận cấu hình được, nhưng chỉ có mẫu `warehouse_keeper`; 10 vai còn lại phải admin dựng (CLAUDE.md #12 deny by default). RBAC live: S `4.1/4.2/4.3` với 9 tài khoản |
| A-002 | Quyền theo bản ghi (hook `has_permission`: Task, Project, NVM Request, Contact, Recurring, Tender, Opportunity, Lead; chỉ từ chối thêm) | NB/hooks.py:31-44 | 5 data scope OWN_ONLY/DEPARTMENT/APPROVER_QUEUE/BRANCH_WAREHOUSE/COMPANY_ALL; `stamp_scope` (VC/frappe_api.py) | VERIFIED_LIVE | S: `4.2 Data scope` + `4.3` (shim SQLite, không phải DocPerm Frappe thật) |
| A-003 | Chuyển vị trí đang hoạt động (nhiều vị trí) | NV/components/ChonViTri.vue:32; NB/api/vi_tri.py | `hrm.hrm.switch_position`, `assign_position`; FE/hrm/EmployeeProfileView.vue; VC/positions.py (chỉ thu hẹp) | IMPLEMENTED_NOT_LIVE_COVERED | Spec live gọi `employee_profile`, không gọi `switch_position` |
| A-004 | Menu máy tính theo nhóm (Kinh doanh, Kho, Hành chính) + ẩn mục khi thiếu quyền module | NB/persona.py:48-52 | `PARITY_NAV` (router/parity_routes.ts) lọc `can(module, requires)`; AppSwitcher/BaseSubSidebar | VERIFIED_LIVE | S: `4.3` + `live-shell-icons.spec.ts` |
| A-005 | Ba nút chính theo persona trên Hôm nay (NUT_CHINH: Duyệt, Giao việc, Tạo deal, Xuất hàng...) | NB/persona.py:80-100; NV/views/HomNay.vue:109 | — | MISSING | HomeView không có hàng nút chính theo vị trí |
| A-006 | Khối thẻ theo persona (`KHOI`, 27 khối: đơn chờ duyệt, deal sắp chốt, deal quá hạn bước, gói thầu sắp đóng, việc quá hạn công ty, kho cần giao, hàng về, lô cận hạn, dưới tồn tối thiểu, tiền đang giữ...) | NB/persona.py:103-125,127-145; NB/api/hom_nay.py | `vita_core.shell_api.home_blocks` (4 khối: deals_hot, leads_open, work_mine, contracts_expiring); FE core/views/HomeView.vue | PARTIAL | Thiếu khối thầu, kho, đơn từ, tiền, việc quá hạn theo vai; khối hiện chọn theo module chứ không theo persona |

### A2. Shell và tiện ích (route + màn)

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-010 | Route `/` Hôm nay (HomNay) | NV/main.js:57; views/HomNay.vue | `/vita/home` HomeView.vue; vita_core.shell_api.home_blocks | VERIFIED_LIVE | S+C `/vita/home` |
| A-011 | Ô số đầu trang có deep-link (`o_so`, `?loc=`) | NV/views/HomNay.vue:104 | HomeView KPI module + lưới ứng dụng | PARTIAL | Không có deep-link lọc `?loc=` |
| A-012 | Duyệt bấm 2 lần + Từ chối qua bảng trượt có lý do bắt buộc | NV/views/HomNay.vue:132-133,190-198 | HomeView drawer `home-drawer-reject` (lý do >= 3 ký tự), `approvals.endpoints.approve/reject` | IMPLEMENTED_NOT_LIVE_COVERED | S gọi `approve` qua API ở `2.2`, không đi qua UI trang chủ |
| A-013 | Thẻ deal "Cập nhật" / thẻ kho "Xuất hàng" "Nhận hàng" một chạm từ Hôm nay | NV/views/HomNay.vue:152,176 | — | MISSING | Không có thẻ nghiệp vụ tương ứng |
| A-014 | Chuông thông báo (`/chat/notifications`, badge) | NV/views/HomNay.vue:84; NB/thong_bao_day.py | `vita_core.notify` + `notify_api.my_notifications/mark_read`; FE core/notifications.ts, BaseAppShell | IMPLEMENTED_NOT_LIVE_COVERED | gap_status_C G095 (smoke agent), không có spec live |
| A-015 | Route `/tim` tìm chung (việc, deal, lead, khách, thầu, nhân viên, đơn) | NV/main.js:62; views/Tim.vue; components/TimChung.vue; NB/api/tim.py | Ctrl+K `CommandPalette.vue` + `shell_api.global_search` (lọc scope) | IMPLEMENTED_NOT_LIVE_COVERED | Không có route `/vita/search`; kết quả theo scope RBAC; chưa spec live |
| A-016 | Route `/tien-ich` launcher: ô tìm, "Dùng nhiều" (ghim), nhóm theo quyền, badge đơn chờ duyệt | NV/main.js:64; views/TienIch.vue:89,103 | HomeView lưới ứng dụng + AppSwitcher; `shell_api.get_pins/set_pins` | PARTIAL | Có ghim; chưa thấy ô tìm ứng dụng riêng và badge đơn chờ duyệt |
| A-017 | Ghim ứng dụng theo người (lên thanh dưới điện thoại) | NV/views/TienIch.vue:97,111; NB/api/ghim.py, ghim_luat.py | `shell_api.get_pins/set_pins`, BaseBottomNav | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-018 | Route `/quan-tri/menu` (chỉ System Manager) | NV/main.js:66; views/QuanTriMenu.vue | `/vita/admin/menu` MenuConfigView.vue | VERIFIED_LIVE | C `/vita/admin/menu` |
| A-019 | Quản trị menu: hiện/ẩn mục, thứ tự lên/xuống, ghim mặc định tối đa 3, Xem trước, "Lưu cho mọi người", "Đặt lại vị trí này", "Đặt lại tất cả" | NV/views/QuanTriMenu.vue:57-86; NB/menu_luat.py, api/menu.py | `shell_api.get_menu_config/save_menu_config/my_menu_config`; DocType Vita Menu Config | PARTIAL | MenuConfigView chỉ có "Lưu menu" + "Ghim di động"; chưa có Xem trước, Đặt lại; chưa spec action |
| A-020 | Route `/tai-khoan` | NV/main.js:67; views/TaiKhoan.vue | `/vita/account` AccountView.vue | VERIFIED_LIVE | S+C |
| A-021 | Hồ sơ tự sửa: ảnh đại diện (Đổi ảnh / Xóa ảnh), SĐT, giới thiệu | NV/views/TaiKhoan.vue:104-123; NB/ho_so.py | `shell_api.account_profile/update_profile`; AccountView "Lưu hồ sơ" | PARTIAL | Không có tải/xóa ảnh đại diện |
| A-022 | Đổi mật khẩu | NV/views/TaiKhoan.vue:141-147 | `shell_api.change_password` | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-023 | Đăng xuất khỏi thiết bị khác | NV/views/TaiKhoan.vue:154; NB/api/tien_ich.py | `shell_api.logout_other_devices` | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-024 | Web Push: bật/tắt/gửi thử trên thiết bị, mời bật thông báo, nhắc việc 7h bằng push | NV/views/TaiKhoan.vue:128-137; components/MoiThongBao.vue:57-90; NB/day.py, hooks.py (cron 07:00) | `vita_core.push`, `push_api.push_config/push_subscribe/push_unsubscribe`, `public/sw.js`, DocType Vita Push Subscription | PARTIAL | `enabled=false` (chưa khoá VAPID, chưa gửi thật), không có "Gửi thông báo thử"; S `2.1b` chỉ kiểm cấu hình/đăng ký. Agent F đang sửa |
| A-025 | PWA: service worker chỉ lưu tệp tĩnh, manifest cài lên màn hình chính | NV/main.js:129-141; NB/pwa.py | `frontend/public/manifest.webmanifest`, `public/sw.js` | IMPLEMENTED_NOT_LIVE_COVERED | Chưa có spec cài PWA |
| A-026 | Thanh dưới điện thoại + mục ghim + nút Ứng dụng | NB/persona.py:41-47 | `design-system/BaseBottomNav.vue` | IMPLEMENTED_NOT_LIVE_COVERED | Ảnh 390 trong `reports/live_visual_proof` (test `5`), không thử thao tác |
| A-027 | Danh sách giữ sống (keep-alive), khôi phục vị trí cuộn lùi/tiến | NV/main.js:117-121,56; App.vue | — | MISSING | Không có `KeepAlive` hay `scrollBehavior` trong FE |
| A-028 | Bộ thành phần dùng chung: BangTruot, OChon (tìm), ONhapTien, OQuet (quét mã), ONoi (giọng nói), KhungXuong, TrangRong, ThongBaoNoi | NV/components/BangTruot.vue, OChon.vue, ONhapTien.vue, OQuet.vue, ONoi.vue, KhungXuong.vue, TrangRong.vue, ThongBaoNoi.vue | design-system: BaseBottomSheet, BaseComboSelect, BaseMoneyInput, BaseToast, BaseSlideOverDrawer | PARTIAL | Có 5/8; thiếu quét mã (OQuet) và nhập giọng nói (ONoi) |
| A-029 | Dấu "đã xem" trên Task, Đơn từ, Deal, Gói thầu, Lead, Khách, Sự kiện | NV/components/DaXem.vue; NB/da_xem.py, hooks.py:47-50 | `shell_api.mark_seen/seen_state`, `core/components/SeenChip.vue` | PARTIAL | Chỉ gắn trên Deal và Lead |
| A-030 | Luồng trao đổi trên bản ghi: thêm/sửa/xóa, ảnh dán, tệp | NV/components/TraoDoi.vue; NB/trao_doi.py | `shell_api.list_notes/post_note/edit_note/delete_note`, `NotesThread.vue` | PARTIAL | Văn bản thuần <= 2000 ký tự, không ảnh dán/tệp; chỉ trên Deal, Lead, Mua, Bán, Hợp đồng; chưa spec |
| A-031 | Thông báo đẩy theo sự kiện bản ghi (giao việc, bình luận, đổi bước deal, đổi trạng thái lead, họp...) | NB/hooks.py:75-86; day_ban_ghi.py, day_luat.py | `vita_core.notify` (chuông trong ứng dụng) | PARTIAL | Có thông báo trong ứng dụng; chưa có đẩy ra máy (xem A-024) |

### A3. Việc (Task) và Việc định kỳ

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-040 | Route `/viec` Việc của tôi (vai trò Tôi làm / Hỗ trợ / Tôi giao / Theo dõi / Tất cả + số đếm) | NV/main.js:58; views/Viec.vue:181 | `/vita/projects/my` MyTasksView.vue; projects.tasks.my_tasks | VERIFIED_LIVE | S+C `/vita/projects/my`; S gọi `my_tasks` |
| A-041 | Lọc phụ: Đang mở, Quá hạn, Hôm nay, Tuần này, Chờ tôi duyệt, Đã xong; ô tìm | NV/views/Viec.vue:231 | MyTasksView + FE/projects/myTasks.ts (test `my_tasks.test.ts`) | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-042 | 3 cách xem: Danh sách, Hạn chót, Kanban 4 cột; 4 kiểu sắp xếp; nhớ lựa chọn | NV/views/Viec.vue:195,248,255 | MyTasksView (list/theo hạn/kanban) + BaseKanbanBoard | IMPLEMENTED_NOT_LIVE_COVERED | S kéo thả chỉ ở `/vita/projects/board`, không ở `/my` |
| A-043 | Kanban việc: kéo thả + "Chuyển việc tới cột" (bảng trượt) + hoàn tác khi lỗi | NV/views/Viec.vue:223; components/CotViec.vue; NB/kanban.py | `/vita/projects/board` ProjectBoardView; projects.tasks.move_task, projects.projects.move_item | VERIFIED_LIVE | S: `live-kanban-dnd` (Bảng việc kéo thả, hoàn tác khi server từ chối) |
| A-044 | Giao việc (form: tiêu đề, người làm nhiều người, hạn, dự án, tệp, việc con) | NV/views/Viec.vue:262; components/ViecNhieuNguoi.vue; NB/api/viec.py (`tao`, `dinh_kem`) | `/vita/projects/new` TaskCreateView; projects.tasks.create_task | IMPLEMENTED_NOT_LIVE_COVERED | Route C `/vita/projects/new`; S `2.10` gọi `create_item` (không phải `create_task` của form) |
| A-045 | Route `/viec/:ten` chi tiết việc | NV/main.js:59; views/ViecChiTiet.vue | `/vita/projects/task/:name` WorkTaskDetailView; projects.tasks.task_detail | VERIFIED_LIVE | S `/vita/projects/task/:name` |
| A-046 | Chi tiết việc: Danh sách kiểm tra (Thêm mục), Kết quả (Ghi lại) | NV/views/ViecChiTiet.vue:146-163 | tasks.add_checklist_item, tasks.record_result, projects.toggle_check | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-047 | Thao tác khác: Trả lại (lý do bắt buộc), Xin lùi hạn, Không đồng ý lùi, Cần hỗ trợ, Chậm vì… (lý do), Bắt đầu | NV/views/ViecChiTiet.vue:66,175-199; NB/api/viec.py | tasks.return_task, need_support, set_late_reason, request_extension, decide_extension | IMPLEMENTED_NOT_LIVE_COVERED | Có test đơn vị; chưa spec UI |
| A-048 | Người giao/làm/cùng làm/theo dõi (đặt người), trao đổi, đính kèm | NV/components/ViecNguoiTep.vue, ViecDinhKem.vue | tasks.set_people, add_comment/edit_comment/delete_comment, add_attachment (base64, <=5MB, 10 tệp) | IMPLEMENTED_NOT_LIVE_COVERED | gap_status_B quyết định 5: đính kèm lưu base64 vì dev shim không có File |
| A-049 | Đổi hạn: người giao tự đổi; người làm xin lùi hạn rồi đồng ý/không | NV/components/ViecDoiHan.vue:35-43 | projects.set_due, request_extension, decide_extension | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-050 | Duyệt kết quả (`nvm_require_review`): Xong -> Chờ duyệt; trạng thái Chờ duyệt | NV/NB kanban.py; docs VIEC_LICH_HOP.md | state machine 4 cột trong BE/projects/domain/tasks.py | IMPLEMENTED_NOT_LIVE_COVERED | Mâu thuẫn tài liệu nguồn (Xong thẳng vs Chờ duyệt) đã nêu ở manifest_scout_B 2.4; cần Kinh doanh chốt |
| A-051 | Route `/dinh-ky` Việc định kỳ (ngày/tuần chọn thứ/tháng chọn ngày + checklist, Tạm dừng/Chạy lại) | NV/main.js:75; views/DinhKy.vue:43-86; NB/viec_dinh_ky.py | `/vita/projects/recurring` RecurringTasksView; tasks.list_recurring/save_recurring/delete_recurring; scheduler `run_recurring` daily | IMPLEMENTED_NOT_LIVE_COVERED | Route C `/vita/projects/recurring`; tạo/chạy định kỳ chưa có spec |
| A-052 | Nhắc 07:00 một tin gộp (quá hạn, hôm nay, ngày mai) | NB/hooks.py:80; thong_bao_day.nhac_viec_sang | `/vita/projects/digest` DigestView; tasks.my_digest/latest_digest; cron `0 7 * * *` `send_daily_digest` (hooks.py) | IMPLEMENTED_NOT_LIVE_COVERED | Route C `/vita/projects/digest`; job 07:00 chưa chạy live |
| A-053 | Bộ đếm việc: open, overdue, due_today, waiting_my_review, deadline_requests, tasks_with_new_comments | NB/nvm_work.py; api/viec.py `dem_vai_tro` | projects.projects.counters, my_tasks | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-054 | Việc gắn liên kết (deal, cuộc họp) `nvm_link_doctype/name`; việc con thấy/không thấy cha | NB/api/viec.py | WorkItemPort (collab/tender -> projects) qua `vita_core.contracts` | PARTIAL | Có liên kết từ họp/thầu/chat; chưa có liên kết từ Deal |

### A4. Dự án

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-060 | Route `/du-an` danh mục dự án: 4 số đầu trang, tiến độ, mốc kế tiếp, chậm mốc, rủi ro cao | NV/main.js:68; views/DuAn.vue; NB/api/du_an.py `tong_quan` | `/vita/projects/portfolio` ProjectListView; projects.projects.overview | VERIFIED_LIVE | C `/vita/projects/portfolio` |
| A-061 | Route `/du-an/moi` wizard 4 bước: Thông tin, Mẫu cấu trúc việc, Thành viên, Xem lại | NV/main.js:69; views/TaoDuAn.vue:54-91; `du_an.mau_wbs` | `/vita/projects/create` ProjectCreateView; projects.wizard_options/create_from_template | VERIFIED_LIVE | C `/vita/projects/create`; wizard chưa spec (S `2.10` dùng `create_project`) |
| A-062 | Route `/du-an/:ten` chi tiết (tab Gantt, Bảng việc, WBS, Rủi ro) | NV/main.js:70; views/DuAnChiTiet.vue:28 | `/vita/projects/:name` ProjectDetailView | VERIFIED_LIVE | S `/vita/projects/:name` |
| A-063 | Tab Gantt: thanh CSS %, cuộn tới "hôm nay", danh sách mốc cho điện thoại | NV/views/DuAnChiTiet.vue:30-48 | FE/projects/GanttChart.vue | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-064 | Tab Bảng việc trong dự án + "Việc của tôi trong dự án" | NV/views/DuAnChiTiet.vue:168-178; main.js:71 `/du-an/:ten/viec` | ProjectDetailView tab Bảng việc, lọc "việc của tôi" | IMPLEMENTED_NOT_LIVE_COVERED | Không có route `/vita/projects/:name/viec` riêng |
| A-065 | Tab WBS: 1, 1.1, 1.2; tiến độ nhóm = TB con; mốc | NV/views/DuAnChiTiet.vue (TAB wbs); NB/du_an.py | BE/projects/domain/portfolio.py `build_wbs` (Decimal, 8 test) | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-066 | Tab Rủi ro + "Thêm rủi ro" + Đang xử lý + Đóng rủi ro; điểm rủi ro (Server Script tính điểm) | NV/views/DuAnChiTiet.vue:200-220; NS NVM - Rủi ro: tính điểm | projects.add_risk, set_risk_status; DocType Vita Project Risk | IMPLEMENTED_NOT_LIVE_COVERED | Chưa rõ VITA có tính điểm rủi ro tự động (nguồn: Server Script) |
| A-067 | Yêu cầu đổi mốc (gửi, Duyệt/Từ chối có lý do), mốc trong 14 ngày tới, gợi ý đổi mốc khi việc chậm | NV/views/DuAnChiTiet.vue:98-113,145,154-164; NB/api/du_an.py `gui_doi_moc/xu_ly_doi_moc` | tab Mốc: yêu cầu/duyệt/từ chối (tái dùng request_extension/decide_extension) | PARTIAL | gap_status_A: chưa có gợi ý đổi mốc tự động |
| A-068 | Phạm vi theo người tham gia/bảo trợ; kênh Raven mỗi dự án | NB/quyen_chung_tu.du_an; NS NVM - Dự án: kênh Raven | scope + RBAC projects; không có kênh chat tự tạo | PARTIAL | Kênh chat dự án: không có |

### A5. Lịch, họp, chat

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-070 | Route `/lich` lưới Tháng/Tuần/Ngày, lọc loại (Họp, Bận, Việc/nhắc, Khác) + "Chỉ của tôi", Về hôm nay, kỳ trước/sau | NV/main.js:72; views/Lich.vue:78-109; components/LichGio.vue, LichThang.vue | `/vita/calendar` CalendarView.vue (modes month/week/day); collab.list_events | VERIFIED_LIVE | S+C `/vita/calendar`; S `2.11` gọi `create_event/list_events` |
| A-071 | Sự kiện lặp, qua đêm, cột chồng giờ | NV/components/LichGio.vue; docs VIEC_LICH_HOP.md | `recurrence/recur_until` (BE/collab/domain/calendar.py); lặp mở rộng `name#YYYY-MM-DD` | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-072 | Route `/lich/moi` Tạo cuộc họp: người mời + vai trò (Chủ trì, Thư ký, Báo cáo, Tham dự), phòng (cảnh báo sức chứa), link họp, nhắc trước (5/15/30/60 phút, 1 ngày), chương trình | NV/main.js:73; views/TaoHop.vue:78-92; NS NVM - Lịch: ... | CalendarView form + collab.create_meeting/create_event/check_conflicts/free_busy/my_reminders | PARTIAL | S `2.11` gọi `create_meeting`; gap_status_A: vai trò, dải bận, nhắc trước đã có; không có route riêng `/lich/moi` |
| A-073 | Dải bận từng người; người ngoài chỉ thấy "Bận" | NS NVM - API: lịch bận; NB/api | collab.free_busy; list_events `busy_only` ẩn loại/phòng | IMPLEMENTED_NOT_LIVE_COVERED | gap_status_A G053 "đã kiểm khi chụp live" (không phải spec) |
| A-074 | Đặt phòng: chặn trùng giờ nửa mở (không Cancelled), quá sức chứa chỉ cảnh báo | NS NVM - Lịch: kiểm tra phòng; NB `nvm_room` | collab.check_conflicts | IMPLEMENTED_NOT_LIVE_COVERED | Có thể tin `check_conflicts` lộ sự kiện PRIVATE (MORNING_REPORT mục 5, chưa sửa) |
| A-075 | Route `/lich/:ten` chi tiết họp (tab Chương trình / Biên bản / Theo dõi kết luận) | NV/main.js:74; views/Hop.vue:68 | `/vita/meetings` MeetingView.vue (tab agenda/minutes/follow); collab.get_meeting | VERIFIED_LIVE | S+C `/vita/meetings`; S `create_meeting` |
| A-076 | Trả lời lời mời: Tham dự / Có thể / Không tham dự (báo người tổ chức) | NV/views/Hop.vue:62; NS NVM - API: trả lời lời mời họp | collab.rsvp (API) | PARTIAL | API có nhưng không có nút nào trong FE gọi `rsvp` (grep FE = 0) |
| A-077 | Chốt biên bản + "Kết luận giao việc" (mỗi kết luận -> 1 Task, luôn bật duyệt kết quả, link về họp) | NV/views/Hop.vue:85-98; NS NVM - API: chốt biên bản họp, nvm_meeting_close | collab.simulate_finalize/finalize_minutes -> WorkItemPort | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-078 | Tab Theo dõi kết luận: tình trạng, quá hạn tô đỏ | NV/views/Hop.vue:106 | MeetingView tab `follow`; WorkItemPort.work_item_statuses | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-079 | Nhắc họp 1 lần/cuộc; nhắc trước giờ (cron 5 phút) | NS NVM - Định kỳ: nhắc trước giờ họp | collab.my_reminders (kéo từ FE) | PARTIAL | Không thấy job nền đẩy nhắc họp; hooks.py không có cron collab |
| A-080 | Chat: route `/chat/:kenh` (Raven nhúng, tab Kênh/Tin riêng/Threads, badge chưa đọc, tạo việc từ tin nhắn) | NV/main.js:61; views/Chat.vue; chat.js, raven.js | `/vita/chat`, `/vita/chat/:kenh` ChatView.vue; collab.list_channels/create_channel/find_or_create_dm/messages/post_message/list_threads/mark_read/create_task_from_message | VERIFIED_LIVE | S+C `/vita/chat`, `/vita/chat/:kenh`; S `2.11` gọi create_channel, post_message, messages |
| A-081 | Chặn đường dẫn kênh độc hại (`//`, `..`, `:?#`), bọc `<p>` HTML của Trợ lý NVM, ảnh đại diện đồng bộ Raven | NB/raven_tin.py; chat.js; NS NVM - Ảnh đại diện | — | NOT_APPLICABLE | VITA tự dựng chat, không nhúng Raven (quyết định kiến trúc, manifest_scout_B cụm 3) |
| A-082 | Link họp Teams, tự tạo link, Outlook/M365, AI ghi âm họp | docs VIEC_LICH_HOP.md; NS NVM - AI Đọc | — | NOT_APPLICABLE | Nguồn ghi "để sau"/chưa làm; dead scope |

### A6. HRM: chấm công, đơn từ, nhân sự

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-090 | Route `/cham-cong` chấm công của tôi: điều hướng tháng, ô tổng hợp (công làm/tác/lễ/phép, muộn, sớm, vắng, thiếu chấm, giải trình, giờ), danh sách ngày theo tuần, bấm ngày xem các lần chấm | NV/main.js:77; views/ChamCong.vue:77-108; NB/api/cham_cong.py | `/vita/hrm/my-day` MyDayView (hôm nay + quỹ phép) + bảng công tháng `/vita/hrm/timesheet` | PARTIAL | gap_status_A G012: chưa có lưới tháng cá nhân riêng, dùng bảng công; chưa drill-down lần chấm |
| A-091 | Nút Chấm công kèm GPS (bắt buộc tọa độ, giờ server ghi, cờ ngoài văn phòng, chống lặp 1 phút) | NB/api/cham_cong.py `cham`; cham_cong.py | hrm.hrm.checkin; FE/hrm/geofence.ts (Haversine); hrm AttendanceConfig BLOCK/FLAG/ALLOW | VERIFIED_LIVE | S: `2.1`, `2.1b` gọi `hrm.checkin`, `save_geofence`; test geofence.test.ts |
| A-092 | Không gọi Nominatim (dịch ngược địa chỉ) | NB/cham_cong_dia_chi.py | CLAUDE.md #4 `enable_external_geocoding=False` | NOT_APPLICABLE | Cố ý bỏ theo quyết định đã chốt |
| A-093 | Công thức công ngày (ca 08:30-17:30, trừ trưa 12:00-13:30, ân hạn 15 phút, nửa công, 12 trạng thái ưu tiên); tính lại mỗi lần xem | NB/cham_cong.py; docs CHAM_CONG.md; manifest_scout_B 2.6 | BE/hrm/domain/attendance.py; `test_attendance_golden.py` (14 golden) | IMPLEMENTED_NOT_LIVE_COVERED | Test đơn vị, không phải live; VITA thêm phép năm (#5) vượt nguồn |
| A-094 | Route `/cham-cong/bang` Bảng công: mỗi người một dòng, ký hiệu + chú giải, cột tổng, tìm, lọc phòng, sắp xếp cột, nhóm phòng, cảnh báo thiếu mã NV, bấm người mở chi tiết, phạm vi tự xem/cây nhóm/toàn công ty | NV/main.js:78; views/BangCong.vue:111-225 | `/vita/hrm/timesheet` TimesheetMatrixView + `/vita/hrm-comp/timesheet` TimesheetView; hrm_comp.timesheet_list/timesheet_month | VERIFIED_LIVE | S+C; S `2.1` gọi `timesheet_close/state/list`, `live-timesheet.mjs` |
| A-095 | Bảng công: Tải CSV + Tải Excel (STT, Mã NV, ngày, cuối tuần xám, dòng Cộng SUM, khung ký Người lập/KTT/TGĐ, khổ ngang) | NV/views/BangCong.vue:117-118; NB/cham_cong_xlsx.py | hrm_comp.timesheet_export, timesheet_export_xlsx; BE/hrm_comp/domain/xlsx_export.py (OOXML stdlib) | IMPLEMENTED_NOT_LIVE_COVERED | gap_status_A G015 ghi "BLOCKED một phần" sau đó Phase 2 làm XLSX; khung ký/khổ ngang cần đối chiếu mẫu |
| A-096 | Modal Bổ sung lần chấm (người, thời gian không ở tương lai, lý do bắt buộc trừ admin, nguồn "Bổ sung") | NV/views/BangCong.vue:212-220; NB/api/cham_cong.py `bo_sung` | hrm_comp.timesheet_supplement | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-097 | Nhận dữ liệu máy chấm công (<=2000 dòng, idempotent theo người+giờ+nguồn, tạo/trùng/lỗi<=200) | NB/api/cham_cong.py `nhan_tu_may` | hrm.hrm.import_punches; BE/hrm/domain/punch_import.py; `test_punch_import.py` (5) | IMPLEMENTED_NOT_LIVE_COVERED | gap_status_A: chạy live trả duplicates (smoke agent, không trong spec) |
| A-098 | Cấu hình chấm công: ngày áp dụng, ca, văn phòng/geofence, chế độ ngoài VP (Chỉ khi có đơn công tác / Cho phép đánh dấu / Không cho phép) | NB/cham_cong.py `MAC_DINH`; docs CHAM_CONG.md | `/vita/hrm/attendance-config`; hrm.attendance_config/save_attendance_settings/save_geofence/delete_geofence | VERIFIED_LIVE | S `2.1b` |
| A-099 | Ngày lễ (NVM - Ngày lễ) | NS NVM - Ngày lễ | hrm domain/attendance (holiday) | IMPLEMENTED_NOT_LIVE_COVERED | Cần kiểm nguồn dữ liệu lịch lễ VITA |
| A-100 | Route `/don-tu` danh sách đơn: tab Của tôi / Chờ tôi duyệt / Chờ duyệt / Tất cả theo persona; nút Tạo đơn | NV/main.js:76; views/DonTu.vue:52-71 | `/vita/hrm/leave-requests` LeaveRequestsView; hrm.list_requests | VERIFIED_LIVE | S+C; S gọi `list_requests` |
| A-101 | Route `/don-tu/:ten` chi tiết: workflow Gửi duyệt/Duyệt/Từ chối (lý do)/Xác nhận HC-NS/TGĐ duyệt, Sửa, Xóa (hỏi lại) | NV/main.js:79; views/DonChiTiet.vue:121-137 | `/vita/hrm/leave-requests/:name`; hrm.request_detail/save_draft/delete_draft/decide_leave/cancel_leave; chuỗi `vita_leave_chain` | VERIFIED_LIVE | S: `2.1` gọi `request_leave/cancel_leave/decide_leave/request_detail` |
| A-102 | Form đơn từ 2 loại: Nghỉ phép (6 loại, buổi Cả ngày/Sáng/Chiều) và Đi công tác; tính số ngày; xem trước | NV/components/FormDonTu.vue; NB/api/don_tu.py `tinh_ngay`, `loai` | LeaveRequestsView form hợp nhất; hrm.leave_options/simulate_leave_request; approvals.submit_business_trip | VERIFIED_LIVE | S `2.1`/`submit_business_trip` |
| A-103 | Số dư phép + quỹ phép năm (nguồn: nghi_phep.py 439 dòng) | NB/nghi_phep.py | `/vita/hrm/leave` LeaveView; hrm.my_balance; BE/hrm/services/accrual_service.py (cron monthly) | VERIFIED_LIVE | C `/vita/hrm/leave`; vượt nguồn (quyết định #5) |
| A-104 | Bàn giao công việc khi nghỉ phép (Server Script) | NS NVM - Bàn giao công việc nghỉ phép | — | MISSING | Không thấy tính năng bàn giao việc khi nghỉ |
| A-105 | Route `/nhan-vien` Danh bạ: tìm, lọc phòng/nhóm, đếm, thẻ nhân viên | NV/main.js:63; views/NhanVien.vue; NB/api/danh_ba.py | `/vita/hrm/directory` DirectoryView; PersonDrawer | VERIFIED_LIVE | S+C |
| A-106 | Chế độ Cơ cấu tổ chức: cây phòng/nhóm, Mở hết/Thu gọn, mở sẵn khi tìm | NV/views/NhanVien.vue:107-111; api/danh_ba.py `cay` | `/vita/hrm/org` OrgChartView, OrgBranch | VERIFIED_LIVE | C `/vita/hrm/org` |
| A-107 | Admin sửa họ tên, chức danh, SĐT người khác (server kiểm quyền) | NV/views/NhanVien.vue:125-132; api/danh_ba.py `admin_sua` | `/vita/hrm/profile/:id`; hrm.update_employee_profile; action `edit_profile` | VERIFIED_LIVE | S `/vita/hrm/profile/:id`, S gọi `employee_profile`; seed grant `edit_profile` cho HR chưa làm (gap_status_A) |
| A-108 | Hợp đồng lao động, thử việc | (không có ở novamed) | `/vita/hrm/contracts` ContractsView | NOT_APPLICABLE | VITA-native, không phải parity (GAP matrix G028) |

### A7. CRM

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-110 | Route `/lead` danh sách lead: lọc Đang mở / Của tôi / Tất cả, tìm (escape LIKE, cắt 100), "Thêm lead" | NV/main.js:90; views/Lead.vue:22,49,54-65; NB/api/crm.py | `/vita/crm/leads` LeadListView; crm.list_leads/create_lead | VERIFIED_LIVE | S+C; S `2.9` gọi create_lead |
| A-111 | Route `/lead/:ten` chi tiết: sửa, đổi trạng thái, Lịch sử trao đổi, Cập nhật | NV/main.js:91; views/LeadDetailView.vue:116-125 | `/vita/crm/leads/:name` LeadDetailView; crm.get_lead/update_lead/set_lead_status | VERIFIED_LIVE | S `2.9` gọi get_lead, set_lead_status |
| A-112 | Modal Chuyển thành khách hàng: kiểm trùng (tên chuẩn hóa, SĐT 9 số, MST), "Gắn vào khách này" / "Vẫn tạo khách mới", tạo deal kèm | NV/views/LeadChiTiet.vue:86-112; NB/crm.py `doi_chieu`; api/crm.py `lead_chuyen` | LeadDetailView modal; crm.simulate_convert/convert_lead; BE/crm/domain/convert.py, party.py | VERIFIED_LIVE | S `2.9` gọi simulate_convert, convert_lead |
| A-113 | Tạo deal từ lead (luồng bắt buộc, bước đầu, ngành hàng, sale) | NV/components/TaoDealTuLead.vue:43-63; NB/crm.py `deal_tu_lead` | LeadDetailView "Tạo deal" | IMPLEMENTED_NOT_LIVE_COVERED | S tạo deal bằng `create_deal` trực tiếp |
| A-114 | Route `/deal` Kanban deal theo luồng (7 luồng), kéo thả, hoàn tác, tìm/lọc, màu hạn bước (`max_days`) | NV/main.js:80; views/Deal.vue:187,281; deal_keo.js; NB/api/deal.py | `/vita/crm` PipelineView; crm.pipelines/deal_board/move_deal; BE/crm/domain/deal.py `stage_sla` | VERIFIED_LIVE | S: `2.9`, `live-kanban-dnd` (kéo Deal, hoàn tác 409) |
| A-115 | Lý do Thua bắt buộc (modal) | NV/views/Deal.vue:289; Server Script "NVM - Deal: kiểm tra bước" | PipelineView/DealDetailView "Lý do thua"; crm.move_deal(lost_reason) | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-116 | Form Thêm deal: khách mới ngay trong form (gợi ý trùng, chặn tên đúng, tỉnh trong 34), thêm đại lý (Sales Partner), dòng sản phẩm qty*rate server tính, tối đa 100 dòng | NV/views/Deal.vue:193-253; deal_moi.js, khach_moi.js, tinh_thanh.js; NB/khach_moi.py, deal_chung.py | PipelineView "Thêm deal" (chọn khách có sẵn + dòng sản phẩm); crm.create_deal(lines) | PARTIAL | Không tạo khách mới ngay trong form, không danh mục 34 tỉnh, không thêm đại lý |
| A-117 | Route `/deal/:ten` chi tiết: Chuyển bước, Cập nhật khách (ghi chú gõ/nói), Sản phẩm, Gói thầu liên quan | NV/main.js:81; views/DealDetailView.vue:112-153 | `/vita/crm/deals/:name` DealDetailView; crm.get_deal; RelatedTenderPackages | VERIFIED_LIVE | S `/vita/crm/deals/:name`, `get_deal` |
| A-118 | Mở lại deal / đóng deal quá hạn (SLA) | NS dong_deal_qua_han.py, nvm_mo_lai_deal.py | crm.scan_overdue_deals/reopen_deal; scheduler `sla_service.run_daily`; FunnelView nút quét + "Mở lại deal" | IMPLEMENTED_NOT_LIVE_COVERED | Ân hạn 30 ngày là cấu hình VITA; nguồn chưa đọc chi tiết nội dung 2 script |
| A-119 | Route `/pheu` phễu: trọng số theo luồng/sale, mục tiêu quý (Targets/4), tỷ lệ chuyển bước 365 ngày, Tỷ lệ thắng 12 tháng, "Deal đứng yên" (+ deep-link `?xem=dung_yen`), bảng theo từng sale (mục tiêu, đã ký, trọng số, độ phủ, đứng yên) | NV/main.js:82; views/Pheu.vue:46-96; NB/pheu.py | `/vita/crm/funnel` FunnelView; crm.funnel; `weighted_pipeline`, `weighted_by_sales` (BE/crm/domain/deal.py:227,236) | PARTIAL | Có phễu trọng số + theo sale; thiếu mục tiêu quý, tỷ lệ chuyển 365 ngày, tỷ lệ thắng, Deal đứng yên (grep FE/BE: 0) |
| A-120 | Route `/khach-hang` danh sách khách (Công ty) | NV/main.js:87; views/KhachHang.vue | `/vita/crm/customers` CustomerListView; crm.list_customers | VERIFIED_LIVE | C |
| A-121 | Route `/khach-hang/:ten`: tab Liên hệ, Deal, Gói thầu | NV/main.js:88; views/KhachChiTiet.vue:43,53,64 | `/vita/crm/customers/:name` CustomerDetailView; crm.customer_tabs | VERIFIED_LIVE | S `/vita/crm/customers/:name` |
| A-122 | Route `/lien-he` danh sách liên hệ (chỉ đọc) | NV/main.js:89; views/LienHe.vue | `/vita/crm/contacts` ContactListView; crm.list_contacts | VERIFIED_LIVE | C |
| A-123 | Khách 360 (chu kỳ uống, LTV...) | (không có ở novamed; có ở hynozen) | `/vita/crm/customer360` Customer360View; crm.customer_360 | NOT_APPLICABLE | Thuộc Phần B (B-070) |
| A-124 | Route `/crm/thung-rac`: lọc Tất cả/Deal/Lead, Khôi phục, Xóa vĩnh viễn (xác nhận), chỉ quản lý KD; Xóa mềm kèm lý do (NutXoaCrm) | NV/main.js:93; views/ThungRacCrm.vue:13,46; NB/api/thung_rac.py | `/vita/crm/trash` TrashView; crm.soft_delete/trash_list/restore/purge | VERIFIED_LIVE | C `/vita/crm/trash` (route); hành vi: IMPLEMENTED_NOT_LIVE_COVERED |
| A-125 | Nhập dữ liệu Bitrix/Odoo dry-run | NS bitrix_*.py, nvm_import_bitrix.py | `/vita/crm/import` ImportView; crm.import_leads (dry-run bắt buộc, <=2000 dòng) | VERIFIED_LIVE | C (route); chỉ Lead CSV, chưa Deal/Hoạt động/Khách |
| A-126 | Lead mới từ kênh (Server Script) | NS NVM - Lead mới từ kênh | omnichannel -> crm (chưa có UI ingest) | PARTIAL | Webhook omnichannel mặc định tắt (xem B-001...) |

### A8. Thầu

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-130 | Route `/thau` Kanban 6 cột (Thông báo mời thầu -> Thắng/Thua), kéo thả lạc quan + hoàn tác, tìm, nhãn hạn màu (<=3 ngày đỏ, <=10 cam) | NV/main.js:83; views/Thau.vue; components/ThauKanban.vue, TheThau.vue; NB/thau.py | `/vita/tender/kanban` ThauKanbanView; tender_kanban.board/move/simulate_move | VERIFIED_LIVE | S: `2.7`, `live-kanban-dnd` (kéo vào cột rỗng, hoàn tác 403) |
| A-131 | Lọc: Tất cả / Đang theo / Chờ ghi kết quả / Của tôi | NV/views/Thau.vue:24,94 | ThauKanbanView lọc kind/search/hospital/sla/owner | PARTIAL | Bộ lọc khác nguồn; chưa xác nhận 4 thẻ lọc đúng nghĩa |
| A-132 | Modal Tạo gói thầu (tên, khách, mã thông báo, ngày đóng, giá trị, bảo lãnh) | NV/views/Thau.vue:99-114; NB/api/thau.py `tao` | ThauKanbanView "Tạo gói thầu"; tender_kanban.create_package | VERIFIED_LIVE | S `2.7` gọi `create_package` |
| A-133 | Modal Kết quả gói thầu: Thắng {Trúng toàn bộ, Trúng một phần, Đã ký HĐ} / Thua {Trượt, Hủy thầu} | NV/components/ThauChuyen.vue:25-41 | ThauKanbanView modal "Kết quả gói thầu" | IMPLEMENTED_NOT_LIVE_COVERED | Spec kéo thả vào cột Thắng/Thua chưa chắc qua modal |
| A-134 | Đồng bộ 2 chiều `status` (10) <-> `nvm_giai_doan` (6 cột) mọi đường sửa | NB/thau_su_kien.py; hooks.py:56 | BE/tender_kanban/domain/package.py | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-135 | Route `/thau/:ten` hồ sơ thầu: sửa, chuyển giai đoạn; xem đầy đủ/rút gọn (ẩn giá trị, bảo lãnh, giá đối thủ) cho người chỉ làm việc con | NV/main.js:85; views/ThauChiTiet.vue:99-119 | `/vita/tender/kanban/:name` TenderDetailView; tender_kanban.package_detail/update_package | VERIFIED_LIVE | S `/vita/tender/kanban/:name`, `package_detail` |
| A-136 | Modal Người phụ trách và quan sát (<=30) | NV/components/ThauNguoi.vue:57-85 | tender_kanban.set_people; DocType Vita Tender Package Watcher | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-137 | Modal Giao việc cho gói thầu: Theo mẫu theo giai đoạn (<=20 dòng, tiêu đề<=140, tệp<=10MB) | NV/components/ThauTacVu.vue:106-164; NB/thau_mau_viec.py | tender_kanban.task_templates/create_tasks -> WorkItemPort | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-138 | Liên kết Deal/Khách <-> Gói thầu | NV/views/DealChiTiet.vue:152; KhachChiTiet.vue:64 | RelatedTenderPackages.vue; tender_kanban.packages_for_customer | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-139 | Quyền xem 2 mức + kéo thả theo `cho_phep` | NB/luat_quyen.py; quyen_chung_tu.goi_thau | RBAC server + hoàn tác 403 | VERIFIED_LIVE | S: `live-kanban-dnd` (403 thật hoàn tác) |
| A-140 | Đợt gọi hàng <= số còn lại hợp đồng nguyên tắc; đợt gọi hàng -> phiếu giao nháp | NS NVM - Gọi hàng: kiểm tra hợp đồng, Đợt gọi hàng: sinh phiếu giao nháp; hooks.py:58 | `/vita/tender/call-offs`; tender_moq.simulate_call_off/create_call_off/confirm_allocation/cancel_call_off | VERIFIED_LIVE | S `2.6` + `live-g072` (giữ chỗ FEFO, phần thiếu thành nhu cầu mua) |

### A9. Kho (WMS dùng chung)

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-150 | Route `/kho` Việc kho: nhóm theo bước (Chờ gửi đỏ, Cần soạn, Đã soạn, Đang giao, Giao lỗi), lọc chủ hàng + cách giao, Thử lại | NV/main.js:102; views/KhoViec.vue:35-45 | `/vita/inventory-ops/jobs` WmsJobsView; inventory_ops.wms.list_jobs/create_wms_job | VERIFIED_LIVE | C; S gọi `list_jobs` |
| A-151 | Route `/kho/:ten` chi tiết: Hàng cần xuất (lô gợi ý), Người nhận (gọi một chạm), Soạn xong, Giao cho vận chuyển (cách giao, hãng, vận đơn, phí, ai trả), Xác nhận đã giao (ảnh, tiền thu), Báo giao lỗi | NV/main.js:107; views/KhoViecChiTiet.vue:85-170; NS nvm_wms.py | `/vita/inventory-ops/jobs/:name` WmsJobDetailView; wms.job_detail/job_action/set_shipping/finish_job | VERIFIED_LIVE | S `/vita/inventory-ops/jobs/:name`; hành động bước: IMPLEMENTED_NOT_LIVE_COVERED |
| A-152 | State machine việc kho (Cần soạn->Đã soạn->Chờ gửi->Đang giao->Hoàn tất/Giao lỗi/Hủy); idempotency `<job>:<action>`; lỗi 417 nghiệp vụ vs 5xx tạm | manifest_scout_B 2.5; NS nvm_wms.py | BE/inventory_ops/domain/job.py, wms.py; wms_service | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-153 | Đồng bộ chủ hàng Hynozen (SYNC 5 phút, trạng thái từ xa -> job, gửi lại `Chờ gửi`) | docs HYNOZEN_KET_NOI_KHO.md; NS nvm_wms.py | wms_service.apply_remote_sync (service, cần khoá API chủ hàng) | PARTIAL | Không có scheduler đồng bộ; gap_status_B quyết định 3 |
| A-154 | Xóa thông tin người nhận sau 30 ngày | NS NVM - Kho: xóa thông tin người nhận đã cũ | scheduler `wms_service.purge_expired_pii` daily (hooks.py:90) | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-155 | Đơn bán -> việc kho; hủy đơn -> hủy việc | hooks.py:58 (SO on_submit); NS NVM - Kho: đơn bán Novamed thành việc kho, hủy đơn bán | hooks.py:42-49 `on_sales_order_submit/on_sales_order_cancel` | IMPLEMENTED_NOT_LIVE_COVERED | S `2.4` hủy SO nhả giữ chỗ (inventory), không kiểm việc kho |
| A-156 | Route `/kho/xuat` Xuất hàng theo phiếu giao: danh sách cần giao + nhãn hạn, quét lô/serial, lô chỉ định khóa, FEFO, Xem lại -> xác nhận, idempotent | NV/main.js:95; views/KhoXuat.vue:116-124; NB/api/kho.py | `/vita/inventory-ops/issue` IssueView; wms.issue_queue/simulate_issue_lines/post_issue_lines | VERIFIED_LIVE | C (route); luồng: IMPLEMENTED_NOT_LIVE_COVERED. Không có quét camera (OQuet) |
| A-157 | Route `/kho/nhan` Nhận hàng theo đơn mua: số lượng, quét serial (thiếu/thừa/trùng), số lô + hạn, Xem lại, `ma_yc` chống trùng | NV/main.js:97; views/KhoNhan.vue:130-140 | `/vita/inventory-ops/receipt` ReceiptView; wms.inbound_list/create_inbound/check_serials/receive_inbound | VERIFIED_LIVE | C; S gọi `inbound_list`, `post_receipt` |
| A-158 | Route `/kho/kiem-ke` Kiểm kê: chọn kho, tìm mặt hàng (mã/tên/barcode), nạp tồn theo lô/serial, đếm, chỉ dòng chênh lệch, Xem lại, xác nhận | NV/main.js:99; views/KhoKiemKe.vue:109-126 | `/vita/inventory-ops/stocktake` StocktakeView; create_stocktake/start_count/submit_count/decide_stocktake | VERIFIED_LIVE | C; VITA nhiều bước hơn nguồn (nháp/duyệt/chốt) |
| A-159 | Route `/kho/ton` hai tab: Lô cận hạn / Dưới tồn tối thiểu | NV/main.js:100; views/KhoTon.vue:11,20 | `/vita/inventory-ops/alerts` StockAlertsView; wms.expiring_batches/below_reorder | VERIFIED_LIVE | C |
| A-160 | Route `/kho/hang-ton` tồn theo chủ hàng, theo lô + hạn (đỏ <6 tháng, vàng <9 tháng) | NV/main.js:105; views/KhoHangTon.vue:34 | `/vita/inventory-ops/stock` StockByOwnerView; wms.stock_by_owner | VERIFIED_LIVE | S+C; S gọi `stock_by_owner`. Chủ hàng = Item.brand (quyết định an toàn gap_status_B) |
| A-161 | Route `/kho/soan-gop` Phiếu soạn gộp: chọn nhiều việc, tổng tách chủ hàng -> mặt hàng -> lô, "2 thùng + 7 túi", In phiếu | NV/main.js:103; views/KhoSoanGop.vue:43 | `/vita/inventory-ops/wave` PickListView; wms.wave_candidates/create_wave_jobs/wave_detail/list_waves | VERIFIED_LIVE | C; in phiếu: IMPLEMENTED_NOT_LIVE_COVERED |
| A-162 | Route `/kho/chuyen` Chuyến tự giao: tạo chuyến, đưa việc vào, đổi chỗ (`trip_seq`), Đã giao, Giao lỗi, Bỏ ra; trạng thái suy ra | NV/main.js:104; views/KhoChuyen.vue:73-109 | `/vita/inventory-ops/trips` TripsView; wms.list_trips/create_trip/trip_add_job/trip_remove_job/trip_move_job | VERIFIED_LIVE | C |
| A-163 | Route `/kho/tien` Tiền thủ kho đang giữ theo chủ hàng, Lập phiếu bàn giao (bên nhận xác nhận + ảnh), phí ship đã ứng | NV/main.js:106; views/KhoTien.vue:37; NS NVM - Kho: lập phiếu bàn giao tiền | `/vita/inventory-ops/cash` (HandoverView) + `/vita/treasury/handover`; wms.cash_overview/create_handover/decide_handover; treasury.handover_* | VERIFIED_LIVE | C `/vita/inventory-ops/cash`, `/vita/treasury/handover`; luồng: IMPLEMENTED_NOT_LIVE_COVERED. Ảnh phiếu ký chỉ là đường dẫn /files (chưa có tải tệp) |
| A-164 | Route `/kho/xuat/:ten`, `/kho/nhan/:ten` mở thẳng phiếu | NV/main.js:96,98 | không có route tham số | MISSING | VITA dùng danh sách trong màn, không deep-link phiếu |
| A-165 | Điều chuyển kho (Material Transfer) | docs SPEC-kho 3.6 ("chưa cài") | `/vita/inventory-ops/transfer` TransferView; create/dispatch/receive/close_transfer | NOT_APPLICABLE | Nguồn chưa cài; VITA vượt nguồn. S `2.8` gọi create_transfer/dispatch_transfer |
| A-166 | Phiếu giao: hạn giao + lô chỉ định; Phiếu nhận: đối chiếu serial; Đơn mua: serial dự kiến | NS NVM - Phiếu giao: lô chỉ định, hạn dùng; NVM - Phiếu nhận: đối chiếu serial; NVM - Đơn mua: serial dự kiến | wms.check_serials, issue lines (lô chỉ định) | IMPLEMENTED_NOT_LIVE_COVERED | |
| A-167 | Gợi ý mua theo mức tồn (Server Script) | NS NVM - Gợi ý mua theo mức tồn; NVM Stock Policy | `/vita/tender/replenishment` + tender_moq.replenish.* (vượt nguồn) | VERIFIED_LIVE | S: `live-g072` (Bổ sung hàng, Min/Max) |

### A10. Báo giá, mua hàng, phê duyệt (Desk/Server Script của novamed)

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| A-170 | Báo giá: chỉ CEO duyệt, báo giá chờ duyệt/đã duyệt/kết quả duyệt | NS NVM - Báo giá chờ duyệt, Báo giá: chỉ CEO duyệt, Duyệt báo giá, Kết quả duyệt báo giá | `/vita/sales` + sales.create/submit/confirm/cancel_quotation; approvals T5 | VERIFIED_LIVE | S `2.4` quote -> SO -> hủy nhả giữ chỗ |
| A-171 | Đề nghị mua: chỉ CEO duyệt; ngưỡng | NS NVM - Đề nghị mua chờ duyệt/đã duyệt/chỉ CEO duyệt, Duyệt đề nghị mua | `/vita/purchase` + purchase.create_request/submit_request/create_po/mark_received (ngưỡng 5.000.000, quyết định #7) | VERIFIED_LIVE | S `2.3` |
| A-172 | Duyệt ngoại lệ (NVM Exception) + người đề nghị | NS NVM - Duyệt ngoại lệ, Ngoại lệ chờ duyệt | approvals.submit_for_approval (loại phiếu); retail override_price | PARTIAL | Không có DocType "ngoại lệ" riêng; cần map loại phiếu |
| A-173 | Phiếu kỹ thuật (NVM Service Ticket, Kỹ thuật dịch vụ) | NS NVM - Phiếu kỹ thuật mới/kiểm tra/người nhận; NB/persona.py "ky_thuat" | — | MISSING | Không có màn/DocType phiếu kỹ thuật; approvals/ticket_types.py là loại phiếu duyệt, không phải ticket dịch vụ |
| A-174 | Thông báo nội bộ + xác nhận đã đọc (NVM Announcement, Announcement Receipt) | NS NVM - Thông báo nội bộ, Thông báo: xác nhận đã đọc | `/vita/hrm/policy-admin` chính sách + Đã đọc | PARTIAL | Chính sách có phiên bản + đã đọc; không có "đăng thông báo" ad hoc |
| A-175 | Duyệt đơn nhiều cấp T5 + ủy quyền | NB/nghi_phep.py; docs | `/vita/approvals`, `/vita/approvals/delegation`; approvals.approve/reject/my_queue/create_delegation | VERIFIED_LIVE | S `2.2` T5 + ủy quyền; vượt nguồn |
| A-176 | Nhập đơn Bitrix/gán khách/đồng bộ nhân sự | NS nvm_don_bitrix.py, nvm_gan_khach.py, nvm_dong_bo_nhan_su.py | — | MISSING | Công cụ migrate một lần; làm khi cutover (CLAUDE.md #10) |

---

## PHẦN B. HYNOZEN (`erp.hynozen.vn/sw/` ↔ `E:\erp-hynozen`) ↔ VITA

Ghi chú chung: Hynozen là app bán lẻ đa kênh (nước uống đóng chai) với vai trò director/manager/sale/marketing/cskh/ketoan/kho/ctv. VITA đã đưa phần nghiệp vụ lõi vào 12 module parity (PARITY_MANIFEST mục A) nhưng chưa dựng lại app bán lẻ đa kênh: các màn Orders, CTV, Hộp thư đầy đủ, trình soạn khuyến mại, Tiến độ... phần lớn chưa có. Bốn module `omnichannel`, `einvoice`, `ai_copilot`, `portal_miniapp` mặc định TẮT (CLAUDE.md đợt 3 #11), nên chưa live-verify được bằng dữ liệu kênh thật.

### B1. Vai trò, điều hướng, shell

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-001 | Persona + menu theo vai: director, manager, sale, marketing, cskh, ketoan, kho, ctv, onboarding (NAV) | HB/api/me.py:10-27,50-52 | Position Role Matrix + menu theo module (`PARITY_NAV`) | PARTIAL | Không có persona ctv/onboarding/marketing/cskh làm khuôn mặc định |
| B-002 | 9 role Frappe: Ops Manager, Approver, Sales Manager, Sale, Marketing, CSKH, Kho, Accounts, Partner; `role_home_page` | HB/hooks.py:53; api/me.py:50 | Designation + ma trận (admin dựng) | PARTIAL | Cùng ghi chú A-001 |
| B-003 | Trang chủ khác nhau theo persona (Home -> Today/Overview/Marketing/Cskh/Warehouse/Accounting) | HY/views/Home.vue:1-12 | `/vita/home` HomeView (khối theo module, không theo persona) | PARTIAL | S+C `/vita/home` |
| B-004 | Route `/` Hôm nay: feed việc cần làm (lead mới, bình luận, đơn kẹt, khách đến hạn) `today_feed` | HY/main.js:41; views/Today.vue:37; HB/api/sw.py:177 | HomeView `home_blocks` | PARTIAL | Khác loại thẻ |
| B-005 | Overview (director): doanh số theo kênh/sale, "Báo cáo phá giá chờ xử lý", "Lô chi hoa hồng chờ duyệt", "CTV chờ duyệt" | HY/views/Overview.vue:12,37-43; HB/api/ops.py `overview` | — | MISSING | Không có bảng điều hành theo kênh/sale |
| B-006 | Trang chủ Marketing: hiệu quả kênh, CIR, đồng bộ quảng cáo, việc | HY/views/Marketing.vue:18,35,56; HB/api/ops.py `marketing`, `sync_ads_now`, `my_tasks`, `close_task` | — | MISSING | |
| B-007 | Trang chủ CSKH (feed chăm sóc) | HY/views/Cskh.vue; HB/api/ops.py `cskh_feed` | — | MISSING | |
| B-008 | Trang chủ Kho: hàng chờ giao, đã giao cho vận chuyển, giao thành công/không thành công | HY/views/Warehouse.vue:30-59; HB/api/ops.py `warehouse_queue`, `ship`, `delivered`, `failed_delivery` | `/vita/inventory-ops/jobs` + `jobs/:name`; wms.job_action/finish_job | PARTIAL | Tương đương dựa trên Vita Inventory Op, không phải Sales Order stage |
| B-009 | Tìm toàn cục "Tìm khách, SĐT, đơn hàng" | HY/App.vue:88; HB/api/sw.py:639 `search` | Ctrl+K CommandPalette + `shell_api.global_search` | IMPLEMENTED_NOT_LIVE_COVERED | Chưa tìm theo biến thể SĐT |
| B-010 | Công tắc "Đang trực, nhận lead mới" | HY/App.vue:75; HB/api/sw.py:618 `set_duty` | — | MISSING | |
| B-011 | Thanh dưới điện thoại + bảng "Thêm" | HY/App.vue:99-110 | BaseBottomNav | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-012 | Màu thương hiệu Hynozen Settings (`HYZ_BOOT.theme`) | HY/main.js:36-41; HB/services/theme.py | tokens design-system VITA | NOT_APPLICABLE | VITA có hệ thiết kế riêng (rule 04) |
| B-013 | Đăng nhập; người mới Google/Facebook rơi vào `/onboard` | HY/components/Login.vue; HB/api/me.py | `/vita/login` LoginView | PARTIAL | S `1a` đăng nhập thường; không có đăng nhập mạng xã hội/onboarding |

### B2. Hộp thư đa kênh và kênh kết nối

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-020 | Route `/inbox`: tab Tin nhắn/Bình luận; lọc Chưa xử lý/Có SĐT/Đã xử lý; Tất cả/Của tôi; lọc kênh; số đếm | HY/main.js:42; views/Inbox.vue:21,162-165; HB/api/inbox.py `list_conversations`, `channel_counts` | `/vita/omnichannel` InboxView; omnichannel.list_conversations | PARTIAL | C route; thiếu tab Bình luận, lọc Có SĐT/Của tôi |
| B-021 | Xem hội thoại + soạn/gửi tin, gửi ảnh/tệp | HY/views/Inbox.vue:239-241; HB/api/inbox.py `get_conversation`, `send_reply`, `send_file`; services/omni.py:201 | — | MISSING | API omnichannel chỉ có webhook, meta_verify, list_conversations, assign, set_status; không có khung chat |
| B-022 | Nhận về tôi / gán người xử lý | HY/views/Inbox.vue:224; HB/api/inbox.py `assign` | omnichannel.assign | IMPLEMENTED_NOT_LIVE_COVERED | Gõ tên người dùng thay vì chọn |
| B-023 | Đổi trạng thái Mở / Chờ khách / Đã xong | HB/api/inbox.py `set_status` | omnichannel.set_status | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-024 | Cập nhật SĐT / mã CTV của hội thoại; hồ sơ khách/lead từ hội thoại | HY/views/Inbox.vue:207,250,295-296; HB/api/inbox.py `update_contact` | — | MISSING | |
| B-025 | Gửi link đặt hàng / link thanh toán trong hội thoại | HB/api/inbox.py `send_order_link`; api/sw.py:530 | — | MISSING | |
| B-026 | Gắn quảng cáo và bài đăng cho hội thoại (`tag_ad`, `tag_post`) | HY/views/Inbox.vue:265-285; HB/api/inbox.py | — | MISSING | |
| B-027 | Bình luận Fanpage: nhắn riêng, ẩn/hiện, tự ẩn bình luận có SĐT, tạo lead | HY/views/Inbox.vue:212-213; HB/api/inbox.py `list_comments`, `comment_action`; services/social.py | — | MISSING | |
| B-028 | Gợi ý AI/Copilot trong hội thoại (`copilot`, `kb_search`, `suggest_knowledge`) | HY/components/AiPanel.vue, CopilotPanel.vue; HB/services/copilot.py:53 | `/vita/ai` AiCopilotPanel; ai_copilot.suggest/simulate/status; domain copilot.py | PARTIAL | Không nhúng trong InboxView; module TẮT |
| B-029 | Webhook Zalo OA: chữ ký `X-ZEvent-Signature`, fail-closed, refresh token, poll | HB/api/zalo.py:16-76; services/omni.py; zalo_poll.py | omnichannel.webhook; BE/omnichannel/domain/security.py, adapters.py `ZaloAdapter` | PARTIAL | Có chữ ký + adapter; không có job refresh token/poll. Module TẮT |
| B-030 | Webhook Meta: GET verify, POST `X-Hub-Signature-256`, page/instagram/whatsapp, leadgen, feed | HB/api/meta.py:18-82 | omnichannel.meta_verify/webhook; `MetaAdapter` | PARTIAL | Có messaging; không thấy leadgen/feed |
| B-031 | Webchat: start/send/poll/lead_form, token, rate limit, honeypot, captcha, widget `chat.js` | HB/api/webchat.py:24-57; public/widget/chat.js | `WebchatAdapter`; omnichannel/domain/ratelimit.py | PARTIAL | Không có widget JS nhúng website; MORNING_REPORT mục 5: webhook guest chưa chặt (chưa sửa) |
| B-032 | Telephony `call_ended`: Bearer token, Call Log, lead "Hotline", STT | HB/api/telephony.py:17-70 | `TelephonyAdapter` (domain) | PARTIAL | Không có Call Log DocType, không tạo lead, không STT |
| B-033 | Kết nối kênh: bật/tắt Channel Account, kết nối Fanpage | HY/views/Channels.vue:27,35; HB/api/channels.py; setup/channels.py | `parity_settings_api` (cờ module/sub-feature) | MISSING | Không có màn nhập token kênh |
| B-034 | Quảng cáo: Ad Map/Ad Spend, đồng bộ N ngày, CIR% | HB/services/ads.py; doctype ad_map, ad_spend | — | MISSING | grep `ad_spend` trong VITA = 0 |
| B-035 | Attribution đơn: CTV -> Marketing -> Sale tự tìm -> Organic | HB/services/attribution.py; api/sw.py:718 | VC/attribution.py | PARTIAL | Chưa đối chiếu nghĩa |
| B-036 | Meta Conversions API (CAPI) | HB/services/social.py; manifest_scout_A cụm 1 | — | MISSING | |
| B-037 | Bài đăng Facebook `/posts`: theo bài/chủ đề; đồng bộ; gán chủ đề | HY/main.js:65; views/Posts.vue:20; HB/api/ops.py `posts_performance`, `set_post_topic`; services/fb_posts.py | — | MISSING | |
| B-038 | Fail-closed khi thiếu cấu hình kênh | manifest_scout_A mục 2 | omnichannel `ensure_enabled`, `require` | IMPLEMENTED_NOT_LIVE_COVERED | Test đơn vị; module TẮT |

### B3. Lead, đơn hàng, khách hàng

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-040 | Route `/leads/:name?`: tab Đang chăm sóc/Nóng/Tất cả; chip giai đoạn; Cả đội/Của tôi; tạo lead | HY/main.js:43; views/Leads.vue:76-89; HB/api/sw.py:304,731 | `/vita/crm/leads` LeadListView; crm.list_leads/create_lead | PARTIAL | S+C; trạng thái lead khác, không có "Nóng"/chip giai đoạn |
| B-041 | Drawer lead: giai đoạn (lý do mất), tag, gán bài nguồn, ghi chú, log kết quả liên hệ | HY/views/Leads.vue:108-154; components/OutcomeDialog.vue; HB/api/sw.py `lead_stage`, `lead_tag`, `lead_post`, `add_note`, `log_outcome` | `/vita/crm/leads/:name` LeadDetailView | PARTIAL | Thiếu tag, gán bài, log outcome |
| B-042 | Tự gán lead theo "đang trực", nhắc/leo thang lead chưa phản hồi (cron */5) | HB/services/leads.py:8,34,70; hooks.py:42 | — | MISSING | |
| B-043 | Chuyển giao lead/đơn/khách (`reassign`) | HB/api/sw.py:602 | crm.update_lead | PARTIAL | Không có API reassign riêng |
| B-050 | Route `/orders/:name?`: tab giai đoạn đơn (Mới ... Hoàn hàng), phạm vi đội | HY/main.js:44; views/Orders.vue:90-92; HB/api/sw.py:352 | `/vita/sales` DocListView; sales.create/submit/confirm/cancel_quotation | PARTIAL | S+C, S `2.4`; không có state machine giai đoạn đơn |
| B-051 | Drawer đơn: sản phẩm, Zalo/copy SĐT, ghi chú | HY/views/Orders.vue:118-173; HB/api/sw.py:373 | `/vita/sales/:name` DocDetailView | PARTIAL | S `/vita/sales/:name` |
| B-052 | Lên đơn nhanh: tra khách theo SĐT, địa chỉ, CTV, voucher, phí giao, ngoại lệ giá | HY/components/QuickOrder.vue:185-280; HB/api/sw.py:484 | `/vita/sales/new` DocCreateView; retail.price_for_order/simulate_order | PARTIAL | S `2.4`, `2.13`; thiếu tra SĐT, CTV, voucher, phí giao |
| B-053 | Hủy đơn có lý do + "Hủy và lên đơn lại"; auto-hủy đơn chưa thanh toán | HY/views/Orders.vue:115-148; HB/api/sw.py:1204; services/order_cancel.py | sales.cancel_quotation + `on_sales_order_cancel` | PARTIAL | S `2.4` hủy; thiếu danh sách lý do, "lên lại", job auto-hủy |
| B-054 | Sửa đơn qua đề nghị duyệt hoặc trực tiếp | HY/views/Orders.vue:147,186-191; HB/services/order_edit.py | — | MISSING | |
| B-055 | Xác nhận giao: Thu hộ (COD) / Công nợ | HY/views/Orders.vue:157-158; HB/api/sw.py:1141 | wms.finish_job (`cash_collected`) | PARTIAL | Không có Công nợ, không hạch toán |
| B-056 | Link thanh toán PayOS + QR; mã HYZ; trang công khai `/thanh-toan` | HB/api/sw.py:530; services/payos.py:66; paycode.py:11; www/thanh-toan.html | BE/treasury/domain/payos.py, `PayOSAdapter` | PARTIAL | Chỉ domain ký/xác minh; không có API tạo link, mã HYZ, trang công khai |
| B-057 | Giai đoạn đơn tự động theo SO/DN, cờ đơn kẹt (cron */15) | HB/services/stage.py:9,19,29; hooks.py:41 | — | MISSING | |
| B-058 | Duyệt ngoại lệ giá/chiết khấu của đơn | HB/services/exceptions.py:10-37; api/sw.py:1348,1355 | retail `override_price` + approvals | PARTIAL | Không có hàng đợi "ngoại lệ" riêng |
| B-070 | Route `/customers/:name?`: Cần chăm hôm nay, Khách của tôi, Tất cả, Đại lý/NPP, Đề nghị cập nhật | HY/main.js:45; views/Customers.vue:90-95; HB/api/sw.py:399,428 | `/vita/crm/customers` CustomerListView | PARTIAL | C route; thiếu các tab lọc |
| B-071 | Drawer khách: hồ sơ, sửa, Lên đơn | HY/views/Customers.vue:130-222; HB/api/sw.py:457,1290 | `/vita/crm/customers/:name` CustomerDetailView; crm.customer_tabs | PARTIAL | S route |
| B-072 | Khách 360: chu kỳ uống, LTV, AOV, công nợ, timeline | HB/api/c360.py:26; manifest_scout_A cụm 5 | `/vita/crm/customer360` Customer360View; crm.customer_360; BE/crm/domain/c360.py | VERIFIED_LIVE | C route; công thức có unit test |
| B-073 | Đề nghị cập nhật dữ liệu nhạy cảm (Data Change Request) | HY/views/Customers.vue:103-110; HB/api/sw.py:1268,1278 | — | MISSING | |
| B-074 | Quyền sở hữu khách (Customer Ownership, hết hạn hằng ngày) | HB/services/ownership.py:7,24 | — | MISSING | |
| B-075 | Nhóm khách động (Segments) | HY/components/SegmentsPanel.vue; HB/services/segments.py:10-61 | — | MISSING | |
| B-076 | Tạo khách / liên hệ / tra trùng / tra MST | HB/api/sw.py:1036,1392,1365 | crm.simulate_convert; einvoice.lookup | PARTIAL | Không có "tạo khách" độc lập |
| B-077 | Sinh nhật khách + voucher sinh nhật | HB/api/c360.py `set_birthday`; services/vouchers.py:20 | — | MISSING | |
| B-078 | Trích hồ sơ khách từ hội thoại bằng AI | HB/services/profile_extract.py | — | MISSING | |

### B4. Tiến độ, tồn kho, kho vận, mua hàng

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-080 | Route `/progress`: kỳ Hôm nay/Tuần/Tháng; phễu; bảng đội | HY/main.js:46; views/Progress.vue:41-78; HB/api/sw.py:100,146,159 | `/vita/crm/funnel` FunnelView | PARTIAL | Không có theo kỳ, doanh số, bảng đội |
| B-081 | Đặt mục tiêu tháng | HY/views/Progress.vue:47,112; HB/api/sw.py:627 | — | MISSING | |
| B-090 | Route `/stock`: tồn theo kho/lô/NSX/hạn | HY/main.js:47; views/Stock.vue:46-59; HB/api/ops.py `stock` | `/vita/inventory`, `/vita/inventory-ops/stock` | VERIFIED_LIVE | S+C; S gọi `stock_by_owner` |
| B-091 | Gợi ý chuyển kho / đặt nhà máy | HY/views/Stock.vue:40-41; HB/services/stock.py | `/vita/tender/replenishment`; `/vita/inventory-ops/alerts` | VERIFIED_LIVE | S `live-g072` |
| B-092 | Chính sách kho (mức tồn tối thiểu) | HB/services/stock.py:13,31 | tender_moq Replenish Rule | VERIFIED_LIVE | S `live-g072` Min/Max |
| B-093 | Route `/receive` Nhập hàng nhiều lô | HY/main.js:53; views/Receive.vue:47-48 | `/vita/inventory-ops/receipt` | VERIFIED_LIVE | S `post_receipt` |
| B-094 | Route `/transfer` Chuyển kho | HY/main.js:54; views/Transfer.vue:41 | `/vita/inventory-ops/transfer` | VERIFIED_LIVE | S `2.8` |
| B-095 | Route `/purchase` Đặt nhà máy: tạo, Duyệt, Xóa, Đóng | HY/main.js:55; views/Purchase.vue:26-34 | `/vita/purchase` + purchase.* | VERIFIED_LIVE | S `2.3` |
| B-096 | Route `/shipbook` Sổ giao hàng: COD, phí ship ứng, đã hoàn | HY/main.js:58; views/ShipBook.vue:35; HB/api/ops.py `ship_book`, `cod_update`, `mark_reimbursed` | `/vita/inventory-ops/cash` + `/vita/treasury/handover` | PARTIAL | Tương đương một phần (bàn giao tiền kho) |
| B-097 | Route `/internal` Nội bộ: chờ duyệt, đơn nội bộ tháng, theo nhân viên, xuất dùng nội bộ | HY/main.js:56; views/Internal.vue:35-81; HB/services/internal.py; api/sw.py:1223-1255 | — | MISSING | grep `internal_issue` = 0 |

### B5. Cộng tác viên (CTV), Partner, onboarding

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-100 | Route `/ctv` Hôm nay của CTV: mã giới thiệu, tự mua, báo bán phá giá, cấu hình nhận hoa hồng, MST | HY/main.js:48; views/Ctv.vue:58-124; HB/api/partner.py | — | MISSING | Không có DocType Partner/CTV |
| B-101 | `/ctv/customers`, `/ctv/network`, `/ctv/wallet` (ví hoa hồng: kỳ, thuế, thực nhận) | HY/views/Ctv.vue:128-162; HB/api/sw.py:766,802,814 | — | MISSING | |
| B-102 | Route `/onboard` + OTP đăng ký, điều khoản CTV | HY/main.js:49; views/Onboard.vue:35-45; HB/services/otp.py:18,33; setup/ctv_terms.py | — | MISSING | |
| B-103 | Route `/partners/:name?`: danh sách CTV, duyệt, đổi sale phụ trách | HY/main.js:51; views/Partners.vue:35-50; HB/api/sw.py:585,847-939 | — | MISSING | |
| B-104 | Trang công khai `/dang-ky-ctv`, `/ctv/<ref>`, `/portal/hoa-hong`, `/mua`, `/m/<ref>` | HB/hooks.py:64-72; www/*.html | — | MISSING | Chưa có quyết định đưa vào VITA |
| B-105 | Thuế TNCN CTV: cam kết mẫu 08, `pit_summary`, ngưỡng 5.000.000 | HB/services/payout.py:30; api/sw.py:1319,1335 | BE/hrm_comp/domain/compensation.py `pit_for` | PARTIAL | Có hàm tính (unit test); không có hồ sơ cam kết/UI |

### B6. Khuyến mại, bảng giá

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-120 | Route `/promotions/:name?`: tab Đang chạy/Chờ duyệt/Sắp hết hạn/Nháp/Hết hạn | HY/main.js:50; views/Promotions.vue:27,89-92 | `/vita/retail/promotions` (DocList + `/:name`) | VERIFIED_LIVE | S+C; S `2.13` |
| B-121 | Trình soạn khuyến mại: 3 loại, hành động, mã, chia chi phí, bậc, CondBuilder | HY/components/PromoEditor.vue:250; CondBuilder.vue; HB/api/promo.py | `Vita Promotion` + BE/retail/domain/promo_stack.py, accumulation.py | PARTIAL | Không có trình soạn giao diện; luật xếp chồng vượt nguồn |
| B-122 | Duyệt khuyến mại, tạm dừng, `evaluate` mô phỏng | HY/views/Promotions.vue:27; HB/api/promo.py | status field + retail.simulate_order | PARTIAL | S `2.13` đổi trạng thái qua REST |
| B-123 | Voucher: sinh hàng loạt, xuất, tặng; Thẻ quà tặng | HY/components/VouchersPanel.vue; HB/api/promo.py `list_coupons`, `coupon_action`, `gift_coupon`, `export_coupons` | — | MISSING | |
| B-124 | AI soạn khuyến mại (`ai_draft`) | HY/views/Promotions.vue:102; HB/api/promo.py | — | MISSING | |
| B-125 | Tích lũy theo kỳ + bậc "Túi" | HB/services/promo.py; manifest quyết định #3 | retail.my_accumulation; BE/retail/domain/accumulation.py | IMPLEMENTED_NOT_LIVE_COVERED | Vượt nguồn |
| B-130 | Route `/pricing` tab Sản phẩm & giá niêm yết, lịch sử giá | HY/main.js:59; views/Pricing.vue:51,80; HB/api/pricing.py | — | MISSING | VITA dùng Item Price ERPNext, không có màn |
| B-131 | Tab Quy tắc giá (nhóm khách, số thùng, định kỳ) | HY/views/Pricing.vue:88,110-124; HB/services/price_rules.py:32 | `/vita/retail` (`Vita Price Rule`) | VERIFIED_LIVE | C; S `/vita/retail/:name` |
| B-132 | Tab Hoa hồng (Channel Policy theo ngày hiệu lực) | HY/views/Pricing.vue:70; HB/api/policy.py | `/vita/hrm/pay-rules`; retail.simulate_commission | PARTIAL | S `live-wave3`; mô hình kênh khác |
| B-133 | Tab Gói định kỳ: kế hoạch, đơn nháp tự sinh, bỏ qua kỳ | HY/views/Pricing.vue:93-134; HB/services/subscriptions.py:33,42 | — | MISSING | |
| B-134 | Tab Thử giá | HY/views/Pricing.vue:105; HB/api/pricing.py `preview` | `/vita/retail/pricing` PricingView; retail.simulate_order | VERIFIED_LIVE | S+C |

### B7. Tri thức và công khai

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-140 | Route `/knowledge/:name?`: soạn bài, tham khảo, media, Lưu/Gửi duyệt/Ngừng dùng | HY/main.js:52; views/Knowledge.vue:38-77; HB/api/knowledge.py | DocType `Vita KB Article` (không có màn quản trị) | MISSING | Không có CRUD/duyệt bài |
| B-141 | Tìm TF-IDF nội bộ (bỏ dấu, stopword, trọng số) | HB/services/knowledge.py:10-34 | BE/portal_miniapp/domain/kb.py `search_public`, `fold` | PARTIAL | Chưa xác nhận trọng số |
| B-142 | `kb_public.list/get`: bài Đã duyệt + public, rate limit, cache, disclaimer | HB/api/kb_public.py:17,35 | portal_miniapp.kb_public; `/vita/portal/kb` KbPublicView | PARTIAL | C route; không có `get(slug)`; module TẮT |
| B-143 | Mini App Zalo: catalog, checkout, my_orders, thanh toán PayOS | HB/api/miniapp.py:16-46; miniapp/src/pages/*.jsx | `/vita/portal/miniapp`; portal_miniapp.miniapp_token; zalo_auth.py, gateway.py | PARTIAL | Có xác thực Zalo; không có shop/giỏ/checkout/đơn. MORNING_REPORT: `issue_miniapp_token` tin `zalo_id` client (Medium) |
| B-144 | Đồng bộ sản phẩm lên website công khai (`website_sync.push`) | HB/services/website_sync.py:21; api/website.py | — | MISSING | |

### B8. Kế toán, quỹ, hóa đơn điện tử

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-160 | Route `/accounting`: Cần xuất hóa đơn/Chờ thu/Công nợ/Thu hộ COD/Tất cả | HY/main.js:61; views/Accounting.vue:36; HB/api/accounting.py:74-103 | `/vita/accounting`, `/vita/accounting/payments` | PARTIAL | S+C; không có tab theo trạng thái thu/giao |
| B-161 | Ghi thu và Ghi công nợ theo đơn | HY/views/Accounting.vue:76-85; HB/api/accounting.py | `/vita/accounting/payments`; accounting.simulate_payment | PARTIAL | Không có "ghi công nợ" |
| B-162 | Phát hành hóa đơn, PDF, sửa thông tin, tra MST, kiểm tra Vietinvoice | HY/views/Accounting.vue:37-94; HB/services/einvoice.py:188,219,394 | `/vita/einvoice`; einvoice.create_invoice/issue/render/lookup | VERIFIED_LIVE | S `live-wave3`; provider `dryrun`, module TẮT mặc định |
| B-163 | Điều chỉnh, thay thế, hủy, nhật ký truyền nhận CQT | HB/services/einvoice.py:318,331 | einvoice.adjust/replace/cancel/resend_tax | VERIFIED_LIVE | S `live-wave3` |
| B-164 | Payload chuẩn: net_rate, vat, hàng tặng, phí giao, dồn chênh lệch làm tròn, tiền bằng chữ | HB/services/einvoice.py; vn_words.py | BE/einvoice/domain/payload.py | IMPLEMENTED_NOT_LIVE_COVERED | Cần golden test đối chiếu số nguồn |
| B-165 | Thời điểm phát hành (4 chế độ), retry hằng giờ, cảnh báo 21h | HB/services/einvoice.py:284,301; hooks hourly | — | MISSING | Scheduler VITA không có job einvoice |
| B-166 | Adapter Vietinvoice | HB/services/einvoice.py; manifest_scout_A cụm 3 | BE/einvoice/domain/provider.py `VietinvoiceAdapter` | PARTIAL | Chưa gọi nhà cung cấp thật (agent G đang sửa) |
| B-170 | Route `/receipts`: phiếu thu (Tiền mặt/Báo có), tạo phiếu | HY/main.js:62; views/Receipts.vue:103-109; HB/api/cash.py | `/vita/treasury` CashbookView; treasury.record_entry/book_entries | VERIFIED_LIVE | S `2.12` |
| B-171 | Đối chiếu phiếu thu với đơn/hóa đơn (`candidates`, `allocate`) | HB/api/cash.py; services/cashbook.py | `/vita/accounting/payments`; BE/treasury/domain/allocation.py | PARTIAL | C route; chưa có luồng từ phiếu thu |
| B-172 | Xử lý phần dư: Đặt cọc, Thu khác, Tiền chưa xác định, Chi trả lại, Hoàn tác | HY/views/Receipts.vue:90-96; HB/api/cash.py `deposit`, `hold`, `refund`, `undo_rest` | — | MISSING | |
| B-173 | Sửa phiếu thu, bỏ đối chiếu, hủy phiếu, audit lý do | HY/views/Receipts.vue:95-97; HB/api/cash.py | treasury.void_entry | PARTIAL | Không có sửa/bỏ đối chiếu |
| B-174 | Nhập phiếu thu/chi từ Excel (<=2MB, 1000 dòng, xem trước) | HY/views/Receipts.vue:59; HB/services/cash_import.py | `/vita/treasury/import`; treasury.statement_parse/preview/commit | VERIFIED_LIVE | S `live-wave3` |
| B-175 | Webhook ngân hàng: SePay (`Apikey`), Casso, chuẩn riêng HMAC, import CSV | HB/api/bank.py:14-70 | treasury.bank_webhook; domain bank.py | PARTIAL | Chỉ chuẩn riêng; không có normalizer SePay/Casso |
| B-176 | Mã HYZ: trích từ nội dung, khớp SO; tự tạo hóa đơn | HB/services/paycode.py:11,19; receipt.py:11,53 | domain bank.py `extract_pay_code`, `match_amount`, `accept_incoming` | IMPLEMENTED_NOT_LIVE_COVERED | Không sinh mã mới, không tạo hóa đơn tự động |
| B-177 | PayOS webhook: verify chữ ký, idempotent, `code=00` | HB/api/payos.py:12; services/payos.py:38-66 | treasury.payos_webhook; domain payos.py | IMPLEMENTED_NOT_LIVE_COVERED | Unit test; module TẮT |
| B-180 | Route `/payments`: phiếu chi (Nháp -> Chờ duyệt -> Đã chi), ngưỡng, duyệt hủy | HY/main.js:63; views/Payments.vue:56-95; HB/api/cash.py | BE/treasury/domain/voucher.py; không có API/UI | PARTIAL | Chỉ domain |
| B-181 | Route `/acc-reports`: chọn báo cáo + khoảng ngày | HY/main.js:64; views/AccReports.vue; HB/api/cash.py `report` | `/vita/accounting-reports` ReportsView; accounting_reports.run_report | VERIFIED_LIVE | C route |
| B-182 | Báo cáo Sổ quỹ tiền mặt (`cash_book`) | HB/services/acc_reports.py:38 | run_report("cash_book") | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-183 | Sổ tiền gửi ngân hàng (`bank_book`) | acc_reports.py:43 | run_report("bank_book") | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-184 | Công nợ phải thu (`receivable`) | acc_reports.py:47 | run_report("receivable") | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-185 | Công nợ phải trả (`payable`) | acc_reports.py:73 | — | MISSING | VITA chỉ có 5 báo cáo |
| B-186 | Bảng kê hóa đơn bán ra (`sales_invoices`) | acc_reports.py:84 | — | MISSING | |
| B-187 | Doanh thu bán hàng (`sales_summary`) | acc_reports.py:95 | — | MISSING | `revenue_expense` khác nội dung |
| B-188 | Nhập - xuất - tồn (`stock_movement`) | acc_reports.py:113 | — | MISSING | |
| B-189 | Desk report `commission_by_invoice`, `reorder_due`; Desk page `hop_thu`, `khach_hang_360` | HB/hynozen/report, page | `/vita/tender/replenishment` (thay reorder_due) | PARTIAL | Các mục còn lại không có |

### B9. Nhân sự, thu nhập, hoa hồng

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-200 | Route `/staff`: duyệt yêu cầu nhân sự, đổi vai trò, nghỉ việc | HY/main.js:57; views/Staff.vue:26-43; HB/api/staff.py | hrm.assign_position/update_employee_profile | PARTIAL | Không có luồng yêu cầu - duyệt, không có "Nghỉ việc" |
| B-201 | Route `/payroll`: bảng thu nhập tháng (chạy, dòng thủ công, Chốt) | HY/main.js:66; views/Payroll.vue:35-39; HB/api/comp.py; services/compensation.py:185 | `/vita/hrm-comp/comp`; hrm_comp.comp_run/comp_close | VERIFIED_LIVE | S+C route |
| B-202 | Hồ sơ vị trí/lương cứng | HY/views/Payroll.vue:76-104; doctype staff_compensation_profile | `Vita Employee Position`, `Vita Comp Rule` | PARTIAL | Không có màn hồ sơ lương cứng |
| B-203 | Mục tiêu (Monthly/Sales Target) | HY/views/Payroll.vue | — | MISSING | |
| B-204 | Công thức thu nhập chính sách 11/2026 | HB/services/comp_rules.py:15,28; compensation.py | BE/hrm_comp/domain/compensation.py; `/vita/hrm/pay-rules` | PARTIAL | Engine cấu hình được, mô phỏng live; chưa xác nhận seed đủ hằng số |
| B-205 | Cơ sở tính hoa hồng, `company_keep`, Largest Remainder | HB/services/commission.py | BE/retail/domain/commission.py; retail.compute_commission | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-206 | Sổ cái hoa hồng append-only | HB/services/ledger.py | domain `ledger_delta`, `evaluate_hold` | PARTIAL | Chỉ hàm thuần |
| B-207 | Lô chi hoa hồng CTV tuần/tháng, `min_payout`, TNCN | HB/services/payout.py:52; hooks.py:45-46 | — | MISSING | grep `payout` = 0 |
| B-208 | Chính sách nội bộ / xác nhận đọc | HB/api/policy.py | `/vita/hrm/pay`, `/vita/hrm-comp/policy`, `/vita/hrm/policy-admin` | VERIFIED_LIVE | S `live-wave3`; vượt nguồn |

### B10. AI, tự động hóa nền

| ID | Mô tả | Nguồn | Tương ứng trong VITA | Trạng thái | Ghi chú |
|---|---|---|---|---|---|
| B-220 | Phân loại hội thoại: heat, score, intent, summary | HB/services/ai.py:53 | — | MISSING | `ai_copilot` chỉ có Suggestion |
| B-221 | Che PII trước khi gửi LLM | HB/services/ai.py:23 | BE/ai_copilot/domain/pii.py | IMPLEMENTED_NOT_LIVE_COVERED | |
| B-222 | Cổng AI: model, kill-switch, ngân sách | HB/services/ai.py:31,115 | BE/ai_copilot/domain/gateway.py; Vita AI Usage Log | VERIFIED_LIVE | S `live-g072` (bật/tắt, 409 `ERR_AI_UNAVAILABLE`) |
| B-223 | STT ghi âm cuộc gọi -> tóm tắt | HB/services/ai.py:80,92 | — | MISSING | |
| B-224 | Next Best Action theo luật | HB/services/nba.py | — | MISSING | |
| B-225 | Ngữ cảnh Copilot (hội thoại, KB, khuyến mại, giá + tồn, cache 6 giờ) | HB/services/copilot.py:27,53 | domain copilot.py `build_prompt` | PARTIAL | Chưa xác nhận giá/tồn/khuyến mại, cache |
| B-230 | Snapshot cấu hình hằng đêm | HB/hooks.py:44; setup/config_snapshot.py | `deploy/canary/` | NOT_APPLICABLE | Hạ tầng vận hành riêng; VITA dùng seed + canary |
| B-231 | Poll Zalo/Facebook mỗi phút | HB/hooks.py:43; services/fb_poll.py, zalo_poll.py | — | NOT_APPLICABLE | Nguồn ghi tạm thời chờ Meta App Review |
| B-232 | Tiện ích Desk (Customer.js, fixtures) | HB/hooks.py:74-79 | — | NOT_APPLICABLE | Không dùng Desk làm giao diện chính |
| B-233 | Webhook guest chạy `Administrator` | manifest_scout_A mục 2 | service-user tối thiểu + `@module_guard` | NOT_APPLICABLE | Cố ý đổi |
| B-234 | Cổng VNPay/MoMo | manifest_scout_A mục 2 | — | NOT_APPLICABLE | Không có trong nguồn |

---

## C. TỔNG KẾT

### C.1 Số dòng theo trạng thái (đếm tự động bằng script từ cột Trạng thái)

| Trạng thái | Phần A (Novamed) | Phần B (Hynozen) |
|---|---|---|
| VERIFIED_LIVE | 53 | 18 |
| IMPLEMENTED_NOT_LIVE_COVERED | 46 | 14 |
| PARTIAL | 25 | 48 |
| MISSING | 7 | 45 |
| NOT_APPLICABLE | 6 | 6 |
| Tổng dòng | 137 | 131 |

Đọc số: hệ Novamed (đích chính của VITA) phủ tốt về màn hình và API; hệ Hynozen mới phủ phần kế toán/quỹ/HĐĐT/kho/thu nhập, còn phần bán lẻ đa kênh (hộp thư gửi tin, đơn theo giai đoạn, CTV, voucher, gói định kỳ, tri thức, 4 báo cáo kế toán) phần lớn chưa có. `VERIFIED_LIVE` ở dòng "Route ..." chỉ chứng minh route mở được và API tải dữ liệu chính được gọi; các nút kèm theo chưa có test live nằm ở dòng IMPLEMENTED_NOT_LIVE_COVERED riêng. Con số này thấp hơn "93/95" của GAP_NOVAMED_100_MATRIX vì ma trận đó đếm theo phân hệ, không theo từng tab/nút.

### C.2 Hạn chế của báo cáo

- Không quan sát giao diện sống (Chrome không có tab đã đăng nhập; không tạo tab). Mọi nguồn là mã local; bản chạy trên máy chủ có thể lệch (Server Script chỉnh tay, Custom Field, cấu hình Raven).
- Không chạy lại test live trong phiên này; mọi nhãn S/C lấy từ chuỗi route/hàm API có trong `frontend/e2e/live-*.spec.ts` và `reports/live_crawl.json` (bản ghi 2026-12-10 00:16, 89 route tĩnh, cũ hơn vài route mới).
- Nội dung vài Server Script Novamed chỉ nắm tên và mô tả (ví dụ mở lại deal, tính điểm rủi ro, bàn giao công việc nghỉ phép); chưa đọc từng dòng nên có thể còn luật chưa được liệt kê.
- Không tính các cột nhật ký DocType/trường nhỏ của form; bảng liệt kê theo route, tab, drawer, nút chính, báo cáo, vai trò.

### C.3 Chỗ cần đối chiếu bằng mắt khi có phiên Chrome đã đăng nhập

Hôm nay (khối theo persona và 3 nút chính), Phễu (mục tiêu quý, Deal đứng yên), form Thêm deal (khách mới inline), Menu quản trị (Xem trước/Đặt lại), Bảng công (khung ký, khổ in), hộp thư Hynozen (tab Bình luận), Orders (giai đoạn), Pricing (tab Gói định kỳ).

---

## D. GAP LIST (MISSING / PARTIAL) theo mức quan trọng nghiệp vụ

Quy ước ưu tiên: P1 = ảnh hưởng vận hành hằng ngày hoặc tiền; P2 = cần cho cutover đầy đủ; P3 = tiện ích.

| # | Ưu tiên | Gap (ID) | Đề xuất cụ thể |
|---|---|---|---|
| 1 | P1 | Hộp thư không gửi/đọc được hội thoại (B-021, B-024, B-025, B-026) | Thêm `omnichannel.get_conversation`, `send_reply`, `update_contact` trong `BE/omnichannel/api/__init__.py` + `services/__init__.py` (dùng adapter, `ensure_enabled`); FE `FE/omnichannel/InboxView.vue` thêm khung chat, ô SĐT/mã CTV; test live mới với module bật + adapter giả |
| 2 | P1 | 4 báo cáo kế toán thiếu (B-185 payable, B-186 sales_invoices, B-187 sales_summary, B-188 stock_movement) | Thêm hàm vào `BE/accounting_reports/domain/reports.py` + `REPORT_LABEL`; `run_report`/`export_report` đã sẵn; FE `ReportsView.vue` tự liệt kê; test golden theo công thức `HB/services/acc_reports.py:73-113` |
| 3 | P1 | Hôm nay theo persona + 3 nút chính (A-005, A-006, B-003, B-004, B-005) | Mở rộng `VC/shell_api.py home_blocks` theo vị trí (dùng `default_matrix`), thêm khối thầu/kho/đơn từ/tiền/việc quá hạn; `core/views/HomeView.vue` thêm hàng nút chính; test e2e persona |
| 4 | P1 | Phễu: mục tiêu quý, tỷ lệ chuyển bước 365 ngày, tỷ lệ thắng 12 tháng, Deal đứng yên + deep-link (A-119, B-080, B-081) | `BE/crm/domain/deal.py` thêm hàm thuần; `crm.funnel` trả thêm; DocType mục tiêu (Vita Sales Target); `FunnelView.vue` thêm khối; live spec |
| 5 | P1 | Đơn bán lẻ theo giai đoạn, hủy lên lại, sửa đơn, công nợ, job auto-hủy (B-050 đến B-057) | Quyết định có dựng lại không; nếu có: state machine ở `BE/sales` (hoặc retail) + `sales.confirm_delivery`/`edit_order`; hiện VITA chỉ có báo giá -> SO |
| 6 | P1 | CTV/Partner: hồ sơ, duyệt, ví, lô chi hoa hồng, TNCN, onboarding OTP (B-100 đến B-105, B-207) | Module mới hoặc mở rộng `hrm_comp`: DocType Vita Partner/Payout Batch, API `partner.*`, cron tuần/tháng trong `hooks.py`; tái dùng `pit_for`, `ledger_delta`, `evaluate_hold` đã có |
| 7 | P1 | Phiếu chi (B-180), phần dư/đối chiếu từ phiếu thu (B-171, B-172, B-173) | `BE/treasury/api`: `payment_create/submit/decide/cancel` bọc `domain/voucher.py`; `treasury.allocate_from_receipt`, `hold_remainder`; FE `FE/treasury/PaymentsView.vue` |
| 8 | P1 | Webhook ngân hàng SePay/Casso (B-175), PayOS tạo link + mã HYZ + trang công khai (B-056) | `domain/bank.py` thêm normalizer 2 nhà cung cấp; `treasury.create_payos_link`; trang khách `/vita/portal/pay/:so`; lưu ý rule không tin client |
| 9 | P1 | HĐĐT: job phát hành/thử lại/cảnh báo (B-165), adapter thật (B-166) | Thêm job vào `hooks.py scheduler_events` trỏ `einvoice.services`; chờ agent G; test live provider sandbox |
| 10 | P2 | Voucher, thẻ quà tặng, sinh nhật (B-123, B-077) và gói định kỳ (B-133) | DocType Vita Voucher/Subscription Plan + `retail.*`; cron `daily` tạo đơn nháp; FE `FE/retail` tab |
| 11 | P2 | Khuyến mại: trình soạn UI (B-121, B-122, B-124) | `FE/retail/PromotionEditorView.vue` + `retail.save_promotion/promotion_action`; tái dùng `promo_stack` |
| 12 | P2 | Bảng giá/sản phẩm niêm yết + lịch sử giá (B-130) | `FE/retail/ProductPriceView.vue`, API `retail.list_products/save_price/price_history` trên Item Price |
| 13 | P2 | Tri thức nội bộ CRUD/duyệt + `kb_public.get` (B-140 đến B-142) | `portal_miniapp.kb_admin_*`; `FE/portal_miniapp/KbAdminView.vue`; thêm `get(slug)` |
| 14 | P2 | Kênh/quảng cáo/bài đăng/CAPI: Channel Account, Ad Spend, CIR (B-033 đến B-037) | DocType + `omnichannel.save_channel`; job đồng bộ; trang Marketing |
| 15 | P2 | Lead: tự gán theo trực, leo thang, tag, log outcome (B-010, B-041, B-042) | `crm.set_duty`, scheduler `escalate_unanswered`, DocType Lead Outcome; FE `LeadDetailView.vue` |
| 16 | P2 | Khách: tab lọc kiểu chăm sóc, nhóm động, quyền sở hữu, đề nghị cập nhật, tạo khách độc lập (B-070, B-073 đến B-076) | `crm.create_customer`, `crm.segments`, `crm.change_request_*`; DocType Segment/Ownership |
| 17 | P2 | RSVP lời mời họp chưa có nút (A-076) | Gọi `collab.rsvp` từ `FE/collab/MeetingView.vue` (3 nút) + test live |
| 18 | P2 | Nhắc họp bằng job nền (A-079) | Thêm cron `collab.send_meeting_reminders` trong `hooks.py` (5 phút) |
| 19 | P2 | Tài khoản: ảnh đại diện (A-021); Menu quản trị: Xem trước/Đặt lại (A-019) | `shell_api.upload_avatar` (giới hạn kích cỡ), `MenuConfigView.vue` thêm nút; test |
| 20 | P2 | Form Thêm deal: khách mới inline, danh mục 34 tỉnh, đại lý (A-116); tạo deal từ lead qua luồng (A-113) | `PipelineView.vue` thêm khối khách mới; `crm.create_customer_inline`; hằng số tỉnh trong `domain/` |
| 21 | P2 | Phiếu kỹ thuật dịch vụ NVM Service Ticket (A-173), bàn giao việc khi nghỉ phép (A-104), thông báo nội bộ ad hoc (A-174), duyệt ngoại lệ (A-172, B-058) | Xác nhận với Kinh doanh có còn dùng không; nếu có: loại phiếu trong `approvals/ticket_types.py` + DocType |
| 22 | P2 | Chấm công cá nhân: lưới tháng + drill-down lần chấm (A-090); gửi thử Web Push, khoá VAPID (A-024) | `FE/hrm/MyDayView.vue` thêm tab tháng; chờ agent F và khoá VAPID production |
| 23 | P3 | Quét mã camera (OQuet), nhập giọng nói (ONoi) (A-028); keep-alive/khôi phục cuộn (A-027); dấu đã xem, trao đổi có ảnh/tệp (A-029, A-030) | Thêm `BaseScanInput.vue`; `KeepAlive` có điều kiện cho danh sách; gắn `SeenChip` vào Việc, Thầu, Khách |
| 24 | P3 | Deep-link phiếu kho `/kho/xuat/:ten`, `/kho/nhan/:ten` (A-164) | Thêm route `/vita/inventory-ops/issue/:name`, `/receipt/:name` trong `modules/inventory_ops/routes.ts` |
| 25 | P3 | Migrate Bitrix/Odoo ngoài Lead CSV, nhập đơn Bitrix, gán khách, đồng bộ nhân sự (A-125, A-126, A-176) | Mở rộng `crm.import_*` cho Deal/Hoạt động/Khách; làm khi cutover (CLAUDE.md #10) |
| 26 | P3 | Chuyển vị trí (A-003 chưa live), duyệt/kiểm của nhiều chỗ chưa có spec live (46 dòng A + 14 dòng B ở IMPLEMENTED_NOT_LIVE_COVERED) | Viết thêm spec trong `frontend/e2e/live-full-verification.spec.ts`; ưu tiên các luồng ghi tiền/kho: Giao việc kho, Nhận hàng, Bàn giao tiền, Chốt biên bản họp, Lùi hạn việc |
| 27 | P3 | Mini App Zalo: shop/giỏ/checkout/đơn (B-143); `issue_miniapp_token` tin `zalo_id` client | Chỉ làm khi bật module `portal_miniapp`; sửa lỗ bảo mật trước (MORNING_REPORT mục 5) |
