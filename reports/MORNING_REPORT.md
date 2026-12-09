# MORNING_REPORT — VITA ERP v2 (phiên xuyên đêm 2026-12-09 → 12-10)

## 1. Git và CI
- Commit đã kiểm CI: `a9c31e8` trên `main`, tag `v2.2.0-verified-complete` trỏ vào commit này. Sau đó chỉ có commit tài liệu (báo cáo này, số mutation).
- GitHub Actions run `48425648718`: **xanh toàn bộ**. `frappe-integration` ✓ (FrappeTestCase thật trên MariaDB/Frappe v15), `mutation-crosscheck` ✓, `tla` ✓, `verify` ✓ (strict: `VERDICT PASS`, failed=[], skipped=[]; static/boundary, Z3 29/29, unit+property, mutation, Frappe integration, build + e2e đều PASS).
- Mutation có mục tiêu chạy local: **85,4% (603/706)**, ngưỡng 80%.
- Lỗi CI đã sửa trong phiên: test Frappe lỗi thời (bootstrap cho guest, số custom field), test dùng `date.today()` (giờ máy) lệch `frappe.utils.getdate()` (múi giờ site) quanh nửa đêm UTC, trùng tên custom field giữa các DocType.

## 2. Ma trận `reports/GAP_NOVAMED_100_MATRIX.md`
- **93/95 `VERIFIED_LIVE`**; 2 dòng **không** đạt: G002, G011 (Web Push) chỉ `COMPLETE` mức hạ tầng: DocType đăng ký, API `push_config/push_subscribe/push_unsubscribe`, `sw.js`, nút bật/tắt, hàng đợi `notify_push`. `push_config.enabled=false` vì chưa có khoá VAPID; chưa gửi thử qua dịch vụ push thật.
- `VERIFIED_LIVE` = triển khai + crawl route 0 lỗi + CRUD/RBAC live cấp phân hệ. Đó KHÔNG phải kiểm từng hành vi nhỏ của từng dòng; chi tiết ở `reports/gap_status_A|B|C.md`.
- Chưa có số liệu ban đầu "37 MISSING + 36 PARTIAL + 5 STUB" còn lại: không còn dòng nào ở các trạng thái đó.

## 3. Giao diện: ảnh đối chiếu 1440 / 768 / 390
30 ảnh trong `reports/live_visual_proof/` (`<màn>_<1440|768|390>.png`): home, hrm_timesheet, hrm_directory, tender_kanban, inventory_ops, approvals, crm_deals, projects_board, settings_modules, settings_rbac. Kiểm tự động: tràn ngang = 0. Em chỉ xem tay vài ảnh (bảng công 390, kanban Thầu 768); bảng công 390 xuống dòng hơi lộn xộn nhưng đọc được, chưa chỉnh. Chưa so ảnh trực tiếp với `account.base.vn` trong phiên này.

## 4. Kết quả live (`frontend/e2e/live-full-verification.spec.ts`, 21/21 pass)
- Crawl admin: router 112–113 route, mở 111–112 (bỏ catch-all), 0 trắng trang, 0 PlaceholderView, 0 `console.error`/`pageerror`, 0 HTTP ≥400; `/vita/login` chưa đăng nhập: 0 lỗi.
- CRUD + F5: HRM, Duyệt (T5, ủy quyền), Mua, Bán (hủy nhả giữ chỗ), Hợp đồng, Thầu + Kanban kéo thả, Kho, CRM, Dự án, Collab, Quỹ, Bán lẻ (khuyến mại tạo bằng REST quản trị vì chưa có API).
- Tắt `mod_projects`: menu ẩn, URL bị chặn, API 403 `ERR_MODULE_DISABLED`, dữ liệu giữ, bật lại chạy được.
- RBAC: 9 tài khoản, 5 data scope, 80 cặp người dùng–route, 0 lệch.
- Kiểm local khác: pytest 1607, vitest 278, Playwright mock 68 + parity 38, ruff/pyright/import-linter/knip/eslint/vue-tsc sạch. Spec live 2.1/2.11 nay độc lập (ngày riêng mỗi lần chạy).
- Lệch với Frappe thật cần nhớ: dev-live là shim + SQLite (không kiểm DocPerm như Frappe thật); đăng nhập song song nhiều user từng gây 500 một lần (chưa điều tra).

## 5. Bảo mật (rà đối kháng)
Không có Critical. Đã sửa: 3 High (CRM trả gói thầu/thùng rác ngoài scope; job kho không theo kho; gán vị trí leo thang) và Medium (dự án/rủi ro không lọc scope, `simulate_run`/`list_rules` cần `view_cost_margin`, CORS dev-live).
**Chưa sửa (Medium):**
- Danh sách khách/liên hệ CRM không lọc scope (lộ tax_id, SĐT, email cho vai OWN_ONLY).
- Webhook webchat (guest, omnichannel) không rate limit/chữ ký; module mặc định TẮT.
- `issue_miniapp_token` tin `zalo_id` do client gửi; module mặc định TẮT.
- `check_conflicts` lộ id/sự tồn tại sự kiện PRIVATE; `_meeting_record` coi người được mời là owner.
- `post_note` chỉ cần quyền read (có thể chủ ý).
Chưa soi sâu: purchase, sales, tender_moq/tower, contracts, treasury/handover, einvoice.

## 6. Cần anh làm để Go-Live
1. Phase 5 deploy: Git URL, SSH/Proxmox (pve01) target, đường dẫn deploy, xác nhận `CONFIRM_CUTOVER=yes` (em KHÔNG deploy lên `vita.novamed.vn`).
2. Khoá thật cho 4 module đang tắt mặc định: `omnichannel` (Meta/Zalo/webchat token), `einvoice` (nhà cung cấp), `ai_copilot` (khoá + ngân sách), `portal_miniapp` (Zalo app secret). Sửa 2 Medium của omnichannel/portal trước khi bật.
3. Web Push: cặp khoá VAPID trong `frappe.conf` + cài `pywebpush`; thử gửi thật.
4. Điền `Warehouse.branch` cho mọi kho (kho thiếu `branch` thì Thủ kho bị từ chối) và áp mẫu quyền Thủ kho (`apply_position_template`) — cài mới vẫn deny-by-default.
5. Tuỳ chọn: sửa các Medium chưa làm ở mục 5.

## 7. Chạy local sáng mai
Cổng 8000/5200 đang do tiến trình ngoài phiên này giữ (em không kill). Dùng cổng khác:
`powershell -ExecutionPolicy Bypass -File scripts\start_vita_local.ps1 -ApiPort 8020 -WebPort 5220` (thêm `-Reset` để seed lại) → http://127.0.0.1:5220/vita/ ; script in tài khoản thử từ `.local/dev_users.json` (không commit). Đã chạy thử script ở 8020/5220: web 200, health ok. Server 8010/5210 của phiên kiểm live có thể còn chạy.
