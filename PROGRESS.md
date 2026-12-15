# PROGRESS — VITA ERP v2

| Phase | Trạng thái | Bằng chứng (chạy thật 2026-12-09) |
|---|---|---|
| 0 Preflight & blueprint | xong | commit Checkpoint 0 |
| 1 Lõi + harness + shell | **xong phần pure/FE; phần Frappe chưa chạy được** | pytest 37 pass; vitest 5 pass; Playwright 5 pass; Z3 11/11 PROVED; mutation 89.5% (111/124, `scripts/mutate.py`); ruff/pyright/import-linter/vulture/vue-tsc/eslint/knip/depcruise = 0 lỗi; build OK |
| 2 Port retail/hrm/tender/inventory | chưa | — |
| 3 approvals/purchase/sales/contracts | chưa | — |
| 4 Tổng kiểm + adversarial review | review Phase 1 đã làm 1 vòng, đã sửa các lỗi logic pure | — |
| 5 Git + canary | chưa, thiếu thông tin kết nối | — |
| 6 Full-parity (12 module Hynozen/Novamed) | **xong, đã nối registry/hooks/router/Settings** | pytest 1428 pass; vitest 205 pass (23 file); Z3 gốc + parity 23/23 PROVED; Playwright 68 (mock) + 38 (parity harness); import-linter 5 kept/0 broken; ruff/pyright/vulture/vue-tsc/eslint/knip/depcruise = 0 lỗi; mutation 89.9% (chạy trước khi sửa lint) |

`verify_all.py --skip-mutation` verdict: **PARTIAL** (cổng 5 SKIPPED: không có bench/docker; mutation chạy riêng ~52 phút, đạt 89.9% >= 80%, exit 0).
Chưa làm với 12 module parity (cần CI/bench): test tích hợp services/api, adapter HTTP thật (Zalo/Meta/PayOS/Vietinvoice), UI soạn chính sách/rule lương, UI import sao kê, UI điều chỉnh/thay thế HĐĐT. Chi tiết: `PROGRESS_PARITY.md`, `scripts/wire_parity_modules.md`.

## Chưa kiểm chứng (nói thẳng)
- `frappe_api.py`, DocType JSON, hooks: chưa từng chạy với Frappe thật (không có bench). Cần FrappeTestCase ở CI.
- TLA+ (`formal/*.tla`): chưa chạy TLC (không có Java).
- Z3: P2 chỉ phủ chế độ tuần tự (BMC 6 bước, 2 cấp, 4 người); chế độ song song + four-eyes mới được phủ bằng Hypothesis, chưa Z3.
- Z3 là mô hình; khớp với mã Python được canh bằng test tương đương 2048 tổ hợp (RBAC) chứ chưa phải chứng minh trên chính mã.
- mutmut không chạy trên Windows → dùng `scripts/mutate.py` tự viết (AST).
- Mock FE (`VITE_MOCK=1`) chỉ cho dev/E2E; build production ném lỗi nếu bật.

## Việc còn từ review Phase 1
- Server: permission_query_conditions/has_permission cho DocType module (module_guard mới chỉ bọc whitelisted fn); API ghi bật/tắt module + RBAC; ánh xạ Vị trí hiện qua `Employee.designation`.
- FEFO: row lock `SELECT ... FOR UPDATE` ở services; kiểm hạn dùng so với ngày giao.
- redact() chuỗi `key=value`.

## Môi trường
Có: python 3.12 (venv 3.14), node 24, uv, ruff, pytest, hypothesis, z3, pyright, import-linter, vulture, Edge (Playwright channel msedge). Thiếu: bench, docker, java, rg.

## Cần người dùng (Phase 5)
Git remote URL, SSH target, deploy path, `.env` production, xác nhận cutover.

## Checkpoint 2 — Phase 2 (domain)
- Thêm domain: tender_moq (5 file, TC-A1..D3), retail (pricing, commission), hrm (attendance, leave), accounting (invoicing), `vita_core.contracts` (Ports + null-object), `vita_core.fefo`.
- verify_all: PARTIAL (gate 5 SKIPPED, không có bench). pytest 73 pass; mutation 81.0% (234/289, ngưỡng 80); Z3 PASS; vitest, build, Playwright PASS; lint/type 0 lỗi.
- Chưa làm: services/api và doctype cho module mới, nối hook has_permission/permission_query_conditions, hrm/retail còn thiếu phần (xem manifest scout), TLC/FrappeTestCase chưa chạy.
- Cần anh chốt: CEO deferral T5, cơ sở % khi chồng KM phần trăm, đơn vị túi bậc tích luỹ, Nominatim gửi GPS ra ngoài, công thức phép năm (nguồn cũ không có).

## Quyết định ngày 2026-12-09
5 điểm nghiệp vụ đã chốt, ghi trong CLAUDE.md mục "Quyết định nghiệp vụ đã chốt". Triển khai: domain + test trước, rồi services/api, hooks phân quyền.

## Checkpoint 3 — backend layers
- Domain cho 5 quyết định (delegation T5, promo_stack, accumulation túi, geofence Haversine, leave_balance) + test.
- 17 DocType + `vita_core/doctype_map.py` + hook has_permission/permission_query_conditions + scheduler (nhắc SLA T5 theo giờ, hết hạn hợp đồng, phép năm theo tháng).
- services/api cho approvals, purchase, sales, contracts, inventory, accounting, retail, hrm, tender_moq. Chưa chạy được local (không có bench): kiểm bằng FrappeTestCase ở CI.
- `vita_core/ports_registry.get_ports()` nạp composition bằng importlib để module không phụ thuộc chéo.
- Giả định agent cần xác nhận: field custom trên Sales Order (vita_commission_json, shipping_fee, voucher_amount, company_promo_addback), custom field Batch (custom_co_status, custom_cq_status, custom_registration_number), site_config (vita_default_approval_levels, vita_leave_chain, vita_commission_rates, vita_purchase_approval_threshold).
- verify_all --skip-mutation: PARTIAL (gate 4 chạy riêng, gate 5 skipped).

## Checkpoint 4 (2026-12-09): backend A1-A4, frontend 4 module, verify_all
Kết quả `scripts/verify_all.py` (đầy đủ, có mutation): VERDICT PARTIAL, failed=[], skipped=[5_integration_frappe].
- Gate 1 static/boundary (ruff, pyright, lint-imports, vulture, vue-tsc, eslint, knip, depcruise): PASS.
- Gate 2 Z3: PASS (17/17 mệnh đề, gồm Proof 4 hoàn trả tồn sau CANCEL). TLA+ chưa chạy vì máy thiếu Java.
- Gate 3 pytest + vitest: PASS (vitest 35 test, Playwright 19 test).
- Gate 4 mutation: PASS, 81.0% (353/436 mutant bị bắt, ngưỡng 80%).
- Gate 5 FrappeTestCase: SKIPPED (không có bench/docker); chạy ở CI.
- Gate 6 build + Playwright E2E: PASS.

Đã làm theo quyết định đợt 2 (xem CLAUDE.md mục 6-10):
- A1 custom field Sales Order/Batch tự tạo (`setup/custom_fields.py`, after_install + after_migrate), `custom_compliance_ready` tự tính ở doc_event Batch.
- A2 cấu hình đọc `Vita ERP Settings` -> `frappe.conf` -> mặc định; ngưỡng duyệt mua 5.000.000.
- A3 Vita Stock Reservation có status/released_at/release_reason; `release_reservation`/`consume_reservation` khoá FOR UPDATE; huỷ Sales Order/Báo giá nhả giữ chỗ; Z3 Proof 4.
- A4 HRM: `track_balance` (chỉ Phép năm), miễn chấm công, công hưởng phép gồm công tác đã duyệt, `BUSINESS_TRIP` qua `BusinessTripPort`.
- Bổ sung khi tích hợp: phân giải cấp duyệt theo vai trò thành người duyệt thật (`ERR_NO_APPROVER`), `confirm_quotation`/`cancel_quotation` giữ/nhả tồn qua `StockReservationPort`, bootstrap trả `position` và ngưỡng mua hàng.
- Frontend: bộ component dùng chung (ModuleListPage, DocumentDetailShell, ApprovalActionBar, LineItemsTable, ChatterSidebar, PrintPreviewModal), 4 module cấu hình bằng config, guard bật/tắt module và RBAC.
- `deploy/canary/rollout.sh`, `rollback.sh`: dry-run mặc định, chạy thật cần `CONFIRM_CUTOVER=yes`, luôn sao lưu DB trước.

Chưa kiểm chứng được ở máy này: toàn bộ lớp Frappe (services, api, hook, DocType JSON, migrate), bản FE chạy với backend thật (E2E dùng mock). Còn thiếu: trạng thái PO của phiếu mua, endpoint hết hạn hợp đồng thủ công, huỷ báo giá chưa đóng phiếu duyệt đang mở, danh sách/chi tiết dùng `/api/resource` chưa thử với backend thật.
Phase 5 chưa chạy: thiếu Git URL, SSH target, đường dẫn deploy và xác nhận cutover.

## Checkpoint 5 (2026-12-09): đóng audit, review phản biện, chuẩn bị rc1
`scripts/verify_all.py` (đầy đủ, local): VERDICT PARTIAL, failed=[], skipped=[5_integration_frappe].
- Gate 1 static/boundary: PASS. Gate 2 Z3: PASS 29/29 (TLA+ chưa chạy TLC local, có job CI `tla`). Gate 3: PASS, pytest 1147 test, vitest 87 test. Gate 4 mutation: PASS 89.9% (603/671). Gate 6: build PASS, Playwright mock 66 test PASS.
- Gate 5 chưa chạy local; job CI `frappe-integration` đã bật (156 phương thức FrappeTestCase). Chưa có kết quả CI tại thời điểm ghi mục này.

Đã đóng từ audit: SPA `www/vita` + build `/assets/vita_erp/vita/`, deploy từ monorepo (symlink app, preflight RAM), nginx canary `split_clients`, `vita_canary_percent` đọc phía Frappe, trạng thái PO, hết hạn hợp đồng thủ công, huỷ báo giá đóng phiếu duyệt, redact/X-Request-ID/health/metrics, ghi API bật/tắt module và ma trận quyền, Z3 duyệt song song + four-eyes, FE đủ 5 module + home, mutation từ 81.0% lên 89.9%.

Lỗi thật tìm ra và đã sửa trong đợt này: `largest_remainder` mất chữ số với tổng trên 28 chữ số (`abs()` làm tròn); giữ chỗ lô đã hết hạn; hook `has_permission` bị Frappe gọi với tên tham số khác (`ptype`); hook `on_trash` sai chữ ký; kết quả duyệt không ghi về chứng từ; tên class controller hai DocType Settings sai quy tắc Frappe; `__init__.py` rỗng làm `pip install -e` hỏng; SPA router sai base khi chạy dưới `/vita/`; canary health luôn khiến tự rollback.
Review phản biện (bảo mật, race, Frappe thật) và cách xử lý: ghi REST trực tiếp bị chặn (DocPerm Employee chỉ đọc, trường workflow read_only); kiểm record-level ở mọi endpoint; `submit_for_approval(ref_doctype, ref_name)` chỉ nhận 2 tham số, cấp duyệt và số tiền lấy từ server; `FOR UPDATE` đọc hiện tại cho tender/leave/approval; release/consume idempotent theo `status`.

Quyết định thêm: `after_install` seed Vita Module Config (bật hết, không ghi đè); KHÔNG seed quyền ma trận (deny by default), cần cấu hình Vita Position Role Matrix trước khi dùng. Administrator qua hook sau kiểm module bật; System Manager không có vị trí bị hook từ chối.
Chưa kiểm chứng được ở máy này: toàn bộ lớp Frappe chạy trên bench/MariaDB thật (migrate, hook, khoá hàng, scheduler), nginx `-t`, ssh thật, TLC.
Deploy: chưa làm. Cần địa chỉ pve01 + xác thực Proxmox (hoặc SSH VM mới) và xác nhận cutover.

### Kết quả CI cho `v2.0.1-rc2` (commit dc5b222, run 48328667303)
`verify_all --strict` trên GitHub Actions: VERDICT PASS, failed=[], skipped=[]. Cổng 5 PASS: 156 test FrappeTestCase chạy thật (OK, 68,7 giây) + 2 test E2E live. Mutation 4_targeted PASS, Playwright mock + parity PASS, TLA+ job `tla` PASS.
Lần chạy Frappe thật đầu tiên tìm ra các lỗi mà test local không thấy, đã sửa: client MariaDB đòi TLS, `apps.txt` thiếu xuống dòng khiến bench ghép `erpnextvita_erp`, `get_setting` bị trường Currency chưa lưu (0) che mặc định 5.000.000, thiếu `manage_config` trong Select hành động của ma trận quyền, lớp lỗi API che lớp lỗi nghiệp vụ, lỗi 403 chưa là `PermissionError`, fixture thiếu Gender, uỷ quyền rò giữa các test.
Tag `v2.0.1-rc1` trỏ vào commit 266bead khi CI còn đỏ; không dời tag đã đẩy (tránh force). Dùng `v2.0.1-rc2`.
Chưa kiểm chứng: TLC (không có Java ở local, job `tla` của CI đã chạy), nginx `-t` thật, ssh deploy thật.

## Checkpoint 6 (2026-12-10): hợp nhất 3 luồng, giao diện Base toàn site, kiểm live
Hợp nhất `feat/live-base-ui` + 3 agent song song (HRM/Dự án/Collab; Thầu/Kho/Việc; Shell/CRM/ERP lõi/Cài đặt) vào `main`.
- Ma trận `reports/GAP_NOVAMED_100_MATRIX.md`: 93/95 `VERIFIED_LIVE`; G002/G011 (Web Push) chỉ `COMPLETE` mức hạ tầng (chưa khoá VAPID, chưa gửi thử qua dịch vụ push thật). `VERIFIED_LIVE` là kiểm cấp phân hệ/route (crawl + CRUD + RBAC), không phải từng hành vi nhỏ.
- Live (`frontend/e2e/live-full-verification.spec.ts`, API dev-live + Vite): 21/21 pass; crawl 111/112 route mở được (bỏ catch-all) với 0 trắng trang, 0 PlaceholderView, 0 console.error, 0 HTTP >=400; CRUD + F5 cho HRM, Duyệt, Mua, Bán, Hợp đồng, Thầu + Kanban, Kho, CRM, Dự án, Collab, Quỹ, Bán lẻ; tắt/bật `mod_projects` (403 `ERR_MODULE_DISABLED`); RBAC 5 data scope + 80 cặp người dùng-route; 30 ảnh 1440/768/390 ở `reports/live_visual_proof/` (tràn ngang = 0).
- Kiểm local: mutation có mục tiêu 85,4% (603/706, ngưỡng 80%), pytest 1607, vitest 278, Playwright mock 68 + parity 38, Z3 29/29, ruff/pyright/import-linter/knip/eslint/vue-tsc sạch.
- Bug thật sửa nhờ kiểm live/rà đối kháng: `check()` làm phản hồi thành công mang 403 (thêm `frappe_api.can()`); Thủ kho thao tác được kho chi nhánh khác (phạm vi theo `Warehouse.branch`); DEPARTMENT không bao giờ khớp (hook `stamp_scope` đóng dấu phòng/chi nhánh khi tạo); chuyển Lead thiếu quyền; CRM lộ gói thầu/thùng rác ngoài scope; gán vị trí leo thang quyền (`exceeds_caller`); dự án/rủi ro dự án không lọc scope.
- Quyết định mới: adapter Frappe thật cho Port hrm_comp (`composition_hrm_comp.py`) và StockPort inventory_ops ở composition root; mẫu quyền Thủ kho `vita_core/default_matrix.py` + `apply_position_template` (không tự nạp khi cài, giữ deny-by-default); DocPerm = System Manager + Employee chỉ đọc, mở rộng qua hook ma trận (test `test_docperm_audit.py`); Web Push: khoá VAPID riêng chỉ ở `frappe.conf`, endpoint kiểm allowlist host; cấu hình chấm công `/vita/hrm/attendance-config` (quyền `manage_config`).
- Chưa sửa (Medium, ghi ở `reports/MORNING_REPORT.md`): danh sách khách/liên hệ không lọc scope, webhook webchat guest không rate limit, `issue_miniapp_token` tin `zalo_id` client, `check_conflicts` lộ id sự kiện PRIVATE, `post_note` chỉ cần read.
- Chưa kiểm chứng ở máy này: FrappeTestCase (CI), TLC (CI), Web Push thật, deploy thật.


## Checkpoint 7 (2026-12-10): Base.vn hóa giao diện, vá 5 Medium, G072, 3 UI, Web Push, 4 adapter, parity
Chạy song song nhiều agent (sở hữu file riêng). Số liệu dưới đây lấy từ lần chạy local cuối của phiên này; CI chưa xác nhận tại thời điểm ghi.
- Giao diện: shell Base (rail tối 64px, App Switcher, lưới ứng dụng, sidebar phải), `iconRegistry.ts` (lucide, test không thiếu icon), `BaseKanbanBoard` duy nhất (SortableJS, optimistic + rollback), áp cho Thầu/CRM Deal/Bảng việc/Việc của tôi. Live kéo thả thật + F5: pass.
- Bảo mật: 5 lỗ hổng Medium đã đóng (scope CRM, rate limit 429 webchat guest, `issue_miniapp_token` xác thực server-side, `check_conflicts` ẩn PRIVATE, `post_note` cần action `comment` mới, ACTIONS 14→15). Z3 core 29/29, parity 29/29.
- Chức năng: G072 5 màn Thầu/MOQ, chính sách + quy tắc lương thưởng (có Simulate), import sao kê 3 bước, vòng đời HĐĐT, hộp thư omnichannel, tri thức nội bộ, phiếu chi + đối chiếu phiếu thu, 4 báo cáo kế toán, bán lẻ/CTV/voucher/khuyến mại, phễu CRM, lead tự gán, khối Hôm nay 27 khối theo vai, phiếu kỹ thuật, bàn giao việc khi nghỉ phép.
- Web Push: VAPID P-256 (`scripts/generate_vapid_keys.py`, khoá dev ở `.local/vapid_dev.env`), SW, `pywebpush`; test với receiver local (chữ ký ES256, aes128gcm, giải mã RFC 8291). Chưa gửi qua FCM/Mozilla thật.
- 4 adapter HTTP thật (Zalo OA/MiniApp, Meta Graph, PayOS, Vietinvoice) + SePay/Casso: contract test bằng `responses`; mặc định TẮT/SANDBOX, thiếu khoá báo "chưa cấu hình". Mã/đường dẫn viết theo tài liệu công khai, chưa thử với dịch vụ thật.
- CI: thêm job `nginx-validate` (render template canary + `nginx -t`), `verify` phụ thuộc `tla` và `nginx-validate`. Chưa chạy được ở local.
- Kiểm local: pytest toàn backend 0 lỗi, vitest 391, Playwright mock + parity qua, live 21/21 (`live-full-verification`) và các spec gap J/K/L/M, g072, wave3-ui, integrations, push, kanban pass; `verify_all --skip-mutation`: VERDICT PARTIAL (failed=[], bỏ qua mutation đầy đủ và Frappe integration, chạy ở CI).
- Parity (`reports/PARITY_NOVAMED_HYNOZEN_100.md`): CHƯA 100%. Novamed 61/137 VERIFIED_LIVE, Hynozen 53/131; còn gap cần khoá ngoài/chưa làm (cổng CTV, PayOS thật, HĐĐT job, kênh Zalo/Meta thật...).

## Checkpoint 8 (2026-12-15): CHECKLIST_MASTER 40 mục, kiểm tươi
- `CHECKLIST_MASTER.md` là nguồn trạng thái nghiệm thu (bằng chứng từng mục ở cuối file); `ARCHITECTURE_LOCK.md` khoá ranh giới; `reports/DECISIONS_LOG.md` ghi quyết định tự chọn.
- Local: `verify_all --keep-going` PARTIAL (failed=[], bỏ qua cổng 5 Frappe), mutation 87.5%; Live E2E API 8010 + Vite 5210 (DB riêng `VITA_DEV_LIVE_DIR=.local/w0`) 103/103 pass, crawl 139/141 route 0 lỗi.
- Sửa: SeenChip gọi `mark_seen` 400 trên Batch (cherry-pick từ wave2); spec live đọc `VITA_DEV_LIVE_DIR`, selector `Lọc` exact.
- CI trên HEAD 191cac6 (PR #2): `tla`, `frappe-integration`, `nginx-validate`, `mutation-crosscheck`, `verify` strict đều pass.
- Chạy live cô lập: `VITA_DEV_LIVE_DIR=<dir> python scripts/dev_live_server.py --port 8010 --reset --seed`; copy `.local/vapid_dev.env` vào dir; `VITE_API_TARGET=http://127.0.0.1:8010 npx vite --port 5210`; test: `VITA_DEV_LIVE_DIR=<dir> BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts`.
- Mở: MOQ Pooling không kéo-thả (D-007), ADVERSARIAL_AUDIT, chưa deploy production.

## Checkpoint 9 (2026-12-16): vá audit đối kháng, CI xanh trên HEAD f40e9ca
- Vá H-01/H-02, M-01..M-12 (treasury key/rate limit, omnichannel scope, einvoice scope, kho `warehouse_record`, OTP, khoá hàng, POST-only 24 endpoint). Còn mở: M-04, M-06, M-10, M-13 một phần, L-01..L-08 (D-012).
- Live E2E 103/103 pass (giờ địa phương, D-013). `verify_all --skip-mutation` exit 0 (cổng 1,2,3,6 PASS); bản đầy đủ có mutation exit 0.
- CI HEAD f40e9ca: tla, nginx-validate, frappe-integration, mutation-crosscheck, verify đều pass (2 run). Sửa fixture kho thật (04185c7) và retries=1 trên CI cho spec mock (f40e9ca).
- Quét secret: không có file .env/.local/storageState/vapid/pem/key được track; không khớp mẫu khoá. Chưa deploy production.
