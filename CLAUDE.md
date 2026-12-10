# CLAUDE.md — VITA ERP v2

Người dùng: phụ trách IT Novamed, xưng "anh", em xưng "em", trả lời tiếng Việt. Kế hoạch: `ARCHITECTURE_PLAN.md`. Tiến độ: `PROGRESS.md`. Quy tắc chi tiết: `.claude/rules/`.

## Bản đồ
- `backend/apps/vita_erp/vita_erp/vita_core/` — lõi: registry, rbac, flags, contracts, observability.
- `backend/apps/vita_erp/vita_erp/modules/<mod>/{domain,services,api}` — 22 module: 10 lõi (`mod_core` luôn bật) + 12 parity (CRM, omnichannel, portal/miniapp, treasury, einvoice, accounting_reports, inventory_ops, tender_kanban, hrm_comp, projects, collab, ai_copilot). Khai báo ở `vita_core/parity_registry.py`, gộp vào `registry.ALL_MODULES`/`HARD_DEPS`.
- `frontend/src/{core,design-system,modules/<mod>}` — Vue 3 + TS strict.
- `formal/` Z3 + TLA+. `scripts/verify_all.py` = cổng duy nhất. `deploy/canary/` rollout/rollback.
- Tham chiếu chỉ đọc (không git): `base-account-to-vita/` (design), `viindoo-erp-to-vita/06_vita_webapp_blueprint/` (đặc tả), `vita_tender_moq.md` (14 edge-case). Nguồn cũ: `E:\erp-hynozen`, `E:\erp-novamed`.

## Lệnh
- `python scripts/verify_all.py` — chạy toàn bộ cổng, ghi `reports/eval_summary.json`.
- `python -m pytest -q --tb=short --maxfail=3 backend/tests` — test nhanh.
- `python formal/z3_verify.py` — chứng minh Z3.

## Bất biến
1. `domain/` không import `frappe`; tiền/thuế/số lượng dùng `Decimal`, cấm `float`.
2. Module không import nội bộ module khác; chỉ qua `vita_core.contracts`/events.
3. Tắt module = 403 `ERR_MODULE_DISABLED` + ẩn UI, không xoá dữ liệu.
4. Quyền kiểm ở server trước, FE chỉ phản chiếu.
5. Không báo "xong" khi chưa chạy `verify_all` và trích số liệu thật.
6. Không commit secret; thư mục tham chiếu bị `.gitignore`.
7. Môi trường local không có bench/docker/java: test tích hợp chạy ở CI.

## Quyết định nghiệp vụ đã chốt (2026-12-09)
1. Approvals T5 (CEO): cấm auto-approve khi quá SLA, cấm bỏ qua T5. Cho Delegation có thời hạn (`delegate != requester`, ghi Audit Log). Không có ủy quyền thì giữ `PENDING_CEO_T5` + nhắc SLA. Cờ `allow_ceo_post_approval = False`.
2. Khuyến mại phần trăm chồng nhau: `stacking_mode` = `COMPOUNDING` (mặc định, nối tiếp theo `priority ASC`) | `ADDITIVE` | `EXCLUSIVE_BEST_WINS`. Trần `max_discount_cap` 50%, `final_price >= 0` (dưới giá vốn cần quyền `override_price`). Làm tròn VND.
3. Bậc tích luỹ tính bằng "Túi" qua `conversion_factor` của UOM Item; SKU không có quy đổi thì bỏ + log cảnh báo; cận dưới đóng (`>= tier_min_bags`); trả hàng/Credit Note trừ ngược.
4. Chấm công: KHÔNG gọi Nominatim (`enable_external_geocoding = False`). Chỉ lưu (lat, lng); kiểm bán kính offline bằng Haversine với Geofence. Reverse-geocoding nếu bật: bất đồng bộ `frappe.enqueue`, cache lưới ~11m, `geocoder_base_url` tự host.
5. Phép năm (BLLĐ 2019 Đ113–114), tham số trong `Vita HRM Settings`: gốc 12 ngày (14/16 theo nhóm), +1 ngày mỗi 5 năm thâm niên, tích luỹ tháng = năm/12 khi đủ >= 50% công chuẩn, thử việc tính gộp sau ký HĐLĐ, carry-over tối đa 5 ngày hết hạn 31/03. Bất biến `carryover + accrued_ytd - approved_used - pending_reserved >= 0`.

## Quyết định bổ sung (2026-12-09, đợt 2)
6. Custom field Sales Order/Batch tạo tự động trong `setup/custom_fields.py` (idempotent, gọi ở `after_install` + `after_migrate`). Không tạo tay trên site. `custom_compliance_ready` (Batch) chỉ đọc, tự tính từ CO=VERIFIED, CQ=VERIFIED và có số đăng ký.
7. Cấu hình nghiệp vụ đọc theo thứ tự Vita ERP Settings -> `frappe.conf` -> mặc định trong Python (`vita_core/settings_defaults.py`, `frappe_api.get_setting`); thiếu cấu hình không được làm crash. Ngưỡng duyệt mua hàng mặc định 5.000.000 VND.
8. Vita Stock Reservation có `status` RESERVED|CONSUMED|RELEASED; huỷ Sales Order/Báo giá nhả toàn bộ giữ chỗ (khoá hàng FOR UPDATE, idempotent).
9. HRM v1: chỉ "Phép năm" trừ quỹ (`track_balance`); công hưởng phép = ngày chấm công + nghỉ phép có lương đã duyệt + ngày lễ + công tác đã duyệt; vị trí miễn chấm công (`exempt_from_checkin`) và đang Active tính đủ công chuẩn. Công tác là loại phiếu `BUSINESS_TRIP` trong mod_approvals, không có DocType riêng; hrm đọc qua `BusinessTripPort`.
10. Phase 5 (push Git, canary) chỉ chạy khi người dùng cung cấp Git URL, SSH target, đường dẫn deploy và xác nhận cutover.
11. `submit_for_approval(ref_doctype, ref_name)` chỉ nhận hai tham số; số tiền, cấp duyệt (`vita_default_approval_levels`, phép dùng `vita_leave_chain`) và SLA do server quyết định; một chứng từ chỉ có một phiếu duyệt mở (409 `ERR_DUPLICATE_APPROVAL`). Không ghi trực tiếp qua `/api/resource`: DocPerm role Employee chỉ đọc, thay đổi đi qua service/API đã kiểm ma trận ở mức bản ghi.
12. `after_install` chỉ seed cờ module, không seed quyền ma trận (deny by default). `/api/vita/health` và `/api/vita/metrics` do nginx rewrite sang `/api/method/vita_erp.vita_core.frappe_api.{health,metrics}`; Frappe không tự route `/api/vita/*`.
13. SPA chạy dưới `/vita/...` (history base `/`), asset ở `/assets/vita_erp/vita/`; mọi route SPA phải bắt đầu bằng `/vita/`.

## Quyết định bổ sung (2026-12-09, đợt 3: nối 12 module parity)
11. 12 module parity mặc định: BẬT `mod_crm, mod_treasury, mod_inventory_ops, mod_hrm_comp, mod_projects, mod_collab, mod_accounting_reports, mod_tender_kanban`; TẮT (chờ khoá/webhook production) `mod_omnichannel, mod_einvoice, mod_ai_copilot, mod_portal_miniapp`. Hàng `Vita Module Config` tạo bởi `setup.install.seed_module_configs` (cả `after_install` và `after_migrate`, không ghi đè lựa chọn quản trị viên).
12. DocType của module parity nằm ở `vita_core/doctype/` (module "Vita Core") như DocType lõi; DocType con ở `doctype_map.CHILD_DOCTYPES`. Dữ liệu lương/sổ quỹ/HĐĐT chỉ System Manager (đi qua service), không mở REST cho Employee.
13. Settings: `vita_core/parity_settings_api.py` (bật/tắt + cascade + sub-feature) và panel `modules/admin/ParityModulesSettingsPanel.vue`. `ai_enabled` mặc định tắt, `ai_budget_cap` = 0, `einvoice_provider` = dryrun.
14. Kiểm chứng riêng parity: `python scripts/parity_eval.py` (+ `formal/z3_parity_verify.py`, `playwright.parity.config.ts` đã nằm trong `verify_all`).

## Quyết định bổ sung (2026-12-10, đợt 4: hợp nhất + kiểm live)
15. Port: adapter Frappe thật của `hrm_comp` (`vita_erp/composition_hrm_comp.py`) và StockPort `inventory_ops` nằm ở composition root, nạp bằng importlib (mặc định trong `services/common`), vẫn ghi đè được bằng `frappe.conf["vita_hrm_comp_ports"]`.
16. Mẫu quyền Thủ kho (`BRANCH_WAREHOUSE` + `OWN_ONLY`) ở `vita_core/default_matrix.py`, áp bằng `apply_position_template` (System Manager, có audit); KHÔNG tự nạp khi cài. Kho phải có `Warehouse.branch` (custom field) thì Thủ kho mới thao tác được.
17. Thăm dò quyền trong service dùng `frappe_api.can()` (không `try: check()`: ngoại lệ bị nuốt vẫn để lại 403 trên phản hồi thành công). Hook `before_insert "*"` `stamp_scope` đóng dấu phòng ban/chi nhánh để scope DEPARTMENT/BRANCH_WAREHOUSE khớp.
18. Gán vị trí (`update_employee_profile`, `assign_position`) chỉ trong phạm vi quyền người gọi; vị trí cao hơn cần System Manager; cấm tự gán.
19. Web Push: DocType `Vita Push Subscription`, API `push_config/push_subscribe/push_unsubscribe`; khoá VAPID riêng chỉ đọc từ `frappe.conf`, tắt khi thiếu khoá/`pywebpush`. Chấm công: màn `/vita/hrm/attendance-config` (`mod_hrm.manage_config`), chế độ ngoài văn phòng ALLOW/FLAG/BLOCK.
20. Kiểm live: `cd frontend && BASE=http://127.0.0.1:<vite> npx playwright test -c playwright.live.config.ts` (API: `scripts/dev_live_server.py --port <p>`; Vite với `VITE_API_TARGET`). Khởi chạy 1 chạm: `scripts/start_vita_local.ps1 [-ApiPort -WebPort -Reset]`.


## Quyết định bổ sung (2026-12-10, đợt 5: Base.vn hóa, vá bảo mật, adapter ngoài)
21. Kanban chỉ dùng `design-system/BaseKanbanBoard.vue` (SortableJS): optimistic, `onMove` trả Promise, lỗi server thì hoàn tác + toast. Icon chỉ qua `design-system/iconRegistry.ts` (lucide-vue-next, stroke 1.75).
22. RBAC có 15 action (thêm `comment`; `post_note`/ghi chú đòi `comment` + scope bản ghi cha). Webchat guest: token bucket + payload ≤ 64 KB + origin/widget token, quá hạn mức trả 429 + `Retry-After`. `issue_miniapp_token` chỉ nhận token/oauth_code, xác thực qua Port `ZaloMiniAppAuthAdapter`, không bao giờ nhận `zalo_id` từ client.
23. Tích hợp ngoài (Zalo, Meta, PayOS, Vietinvoice, SePay/Casso) là adapter HTTP thật ở `vita_core/integration_*` + `composition_integrations.py`; bí mật chỉ từ env/`frappe.conf`; module giữ mặc định TẮT/SANDBOX; nút "Kiểm tra kết nối" ở `/vita/admin/integrations` trả "chưa cấu hình" khi thiếu khoá (không giả OK). Test bằng `responses`, không gọi mạng thật.
24. Web Push: khoá VAPID riêng chỉ từ conf/env (`scripts/generate_vapid_keys.py --write-dev` ghi `.local/vapid_dev.env`, đã gitignore); SW ở `/assets/vita_erp/vita/sw.js`. Chưa kiểm qua FCM/Mozilla thật.
25. CTV/Partner, voucher, thẻ quà tặng, gói định kỳ nằm trong `mod_retail`; phiếu kỹ thuật NVM trong `mod_crm`; bàn giao việc khi nghỉ phép qua `WorkHandoverPort` (hrm→projects). Parity với erp.novamed.vn/erp.hynozen.vn chưa đạt 100%: xem `reports/PARITY_NOVAMED_HYNOZEN_100.md`.
26. Cờ môi trường dev-live: một server cũ chiếm cổng và Vite proxy nhầm sang API cũ gây lỗi "Method not found" giả; luôn kiểm đúng một listener cho mỗi cổng và `VITE_API_TARGET`.
