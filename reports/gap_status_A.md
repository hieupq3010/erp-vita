# gap_status_A

Nhánh: `worktree-agent-a381f4a45ea7c182b`. Ghi chú: ma trận GAP lệch so với HEAD (Directory, OrgChart, Contracts, Requests, Leave, Timesheet matrix, Comp, Policy đã có trong repo); trạng thái dưới đây dựa trên chạy live thật (dev_live 8101 + Vite 5201, chụp 1440/390).

Định dạng: ID | trạng thái | route + tệp bằng chứng

| ID | Trạng thái | Route / bằng chứng |
|---|---|---|
| G012 My Day / tháng cá nhân | READY_FOR_LIVE_VERIFY (có sẵn) | `/vita/hrm/my-day` MyDayView.vue; chưa thêm lưới tháng cá nhân riêng (dùng bảng công tháng) |
| G014 Bảng công tháng | READY_FOR_LIVE_VERIFY | `/vita/hrm/timesheet` TimesheetMatrixView.vue; sửa dải ký hiệu thẻ mobile (grid 22px) |
| G015 Xuất CSV/Excel | BLOCKED (một phần) | CSV có; XLSX khung ký/khổ ngang chưa làm (không có thư viện xlsx trong frontend, cần endpoint backend) |
| G017 Nhận dữ liệu máy chấm công | READY_FOR_LIVE_VERIFY | `hrm.api.hrm.import_punches`; domain/punch_import.py, services/punch_service.py, tests/unit/test_punch_import.py (5 test); live: chạy lại trả duplicates, không tạo thêm |
| G018 Công thức công ngày | READY_FOR_LIVE_VERIFY | 14 golden test `test_attendance_golden.py` |
| G019-G022 Đơn từ | READY_FOR_LIVE_VERIFY | `/vita/hrm/leave-requests` (+`/:name`): API `list_requests/request_detail/save_draft/delete_draft/leave_options`, form hợp nhất nghỉ phép + công tác, chuỗi 3 cấp, sửa/xóa nháp |
| G024 Danh bạ | READY_FOR_LIVE_VERIFY (có sẵn) | `/vita/hrm/directory` DirectoryView.vue |
| G025 Sơ đồ tổ chức | READY_FOR_LIVE_VERIFY (có sẵn) | `/vita/hrm/org` OrgChartView.vue (chụp live, có cây) |
| G026, G027, G031 Hồ sơ, chuyển vị trí | READY_FOR_LIVE_VERIFY | `/vita/hrm/profile[/:id]`; action `edit_profile` (ACTIONS 13->14), DocType `Vita Employee Position`, `switch_position` chỉ thu hẹp quyền, `assign_position`; z3 29/29 |
| G028 Hợp đồng lao động | READY_FOR_LIVE_VERIFY (có sẵn) | `/vita/hrm/contracts` ContractsView.vue |
| G029, G030 Lương, chính sách | READY_FOR_LIVE_VERIFY (có sẵn) | `/vita/hrm/pay` |
| G032 Việc của tôi (vai trò, đếm, lọc phụ, tìm) | READY_FOR_LIVE_VERIFY | `/vita/projects/list` WorkItemListView.vue + myTasks.ts + __tests__/my_tasks.test.ts |
| G033 Danh sách / Hạn chót / sort / nhớ lựa chọn | READY_FOR_LIVE_VERIFY | cùng màn; Kanban 4 cột giữ ở `/vita/projects/board` |
| G034, G035, G037, G038 Chi tiết việc, giao việc, định kỳ, nhắc 07:00 | READY_FOR_LIVE_VERIFY | `/vita/projects/task/:name`, `/task/new`; `task_service` (spawn_recurring daily, send_morning_reminders cron 07:00) |
| G036 Đổi hạn | READY_FOR_LIVE_VERIFY | UI xin/duyệt đổi mốc ở tab Mốc của chi tiết dự án |
| G039 Danh mục dự án + 4 số | READY_FOR_LIVE_VERIFY | `/vita/projects/portfolio` ProjectListView.vue; API `projects.overview` |
| G040 Wizard tạo dự án 4 bước + mẫu WBS | READY_FOR_LIVE_VERIFY | `/vita/projects/new` ProjectCreateView.vue; `create_from_template`, `wizard_options` |
| G041 Gantt | READY_FOR_LIVE_VERIFY | tab Gantt, GanttChart.vue (CSS, cuộn tới hôm nay, danh sách mốc cho mobile) |
| G042 Bảng việc trong dự án | READY_FOR_LIVE_VERIFY | `/vita/projects/:name` tab Bảng việc, lọc "việc của tôi" |
| G043 WBS | READY_FOR_LIVE_VERIFY | tab WBS; domain/portfolio.py `build_wbs` (Decimal, half-up) + 8 test |
| G044 Rủi ro | READY_FOR_LIVE_VERIFY | DocType `Vita Project Risk`; `add_risk`, `set_risk_status`; tab Rủi ro |
| G045 Đổi mốc dự án | READY_FOR_LIVE_VERIFY | tab Mốc: yêu cầu / duyệt / từ chối (tái dùng request_extension/decide_extension); chưa có gợi ý đổi mốc tự động |
| G046 Chat | READY_FOR_LIVE_VERIFY | tab Threads, `parent_seq`, badge 1-1/Nhóm, "Tạo việc" từ tin qua WorkItemPort, route `/vita/chat/:kenh` |
| G047 Lịch tháng/tuần/ngày | READY_FOR_LIVE_VERIFY | thêm `recurrence`/`recur_until` vào DocType lịch, mở rộng chuỗi ngày (id `name#YYYY-MM-DD`) |
| G048 Tạo cuộc họp | READY_FOR_LIVE_VERIFY | nhắc trước giờ (`my_reminders`), dải bận từng người (`free_busy`) |
| G051 Theo dõi kết luận | READY_FOR_LIVE_VERIFY | `work_item_statuses` thêm vào WorkItemPort; adapter `composition_collab.py` |
| G053 Đặt phòng / mask "Bận" | READY_FOR_LIVE_VERIFY | `list_events` ẩn loại và phòng khi `busy_only` (đã kiểm khi chụp live) |

## Quyết định tự chốt
- Giữ route cũ `/vita/projects` (Kanban); thêm `/vita/projects/board` để menu hai mục không cùng sáng.
- `get_meeting`: người được mời đọc được cuộc họp dù ngoài scope phòng ban (trước đó sales.mgr bị 403 khi mở họp mình tham dự).
- Sửa 2 test parity: route có tham số hoặc `/new` không cần mục menu; `/vita/projects/new` yêu cầu quyền `create`.
- Seed: `scripts/dev_live/seed_A.py`, gọi bằng 1 dòng đầu `seed_more.run_more()`.
- Không chạy mutation, verify_all, e2e Playwright của repo.

- Phase 2: XLSX bảng công bằng OOXML thuần stdlib (repo chưa có thư viện xlsx). `edit_profile` thêm vào `rbac.ACTIONS`; admin gán quyền qua Vita Position Role Matrix. Việc tạo từ tin nhắn idempotent theo `chat:<kênh>:<seq>`; module Dự án tắt thì báo lỗi rõ, không tạo.
- Phase 2 chưa làm: seed grant `edit_profile` cho chức danh HR; `web-design-guidelines` chưa chạy trên UI mới; chưa chụp live.
