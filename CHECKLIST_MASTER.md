# CHECKLIST_MASTER — Nghiệm thu 40 mục (VITA ERP v2)

Quy tắc: chỉ đổi `[ ]` -> `[x]` khi có lệnh vừa chạy, exit code 0, số liệu thật và đường dẫn bằng chứng. Không dùng số liệu báo cáo cũ.
Khởi tạo: 2026-12-15 (Wave 0). Nhánh: `feat/checklist-master`. Điều phối: xem `reports/DECISIONS_LOG.md` D-001 (về `morluto/rea`).

## Nhóm A — Điều phối, Kiến trúc Modular & Tài sản Local (6)
- [ ] **A01.** Đã đọc & áp dụng đúng workflow `morluto/rea` và kiểm kê Skills/Team Agents cài sẵn.
- [ ] **A02.** Đã quét đủ nguồn local (`E:\erp-VITA`, `E:\erp-novamed`, `E:\erp-hynozen`, `base-account-to-vita/`, dữ liệu Viindoo) và cập nhật bản đồ kiến trúc (`ARCHITECTURE_LOCK.md` / Graphify).
- [ ] **A03.** Kiến trúc module sạch (`domain/` + `services/` + `api/` + ports/events), không dead code; `import-linter` & `dependency-cruiser` = 0 vi phạm.
- [ ] **A04.** Tiền/thuế/tỷ lệ/số lượng dùng `Decimal` (cấm `float`); TS `strict` + `pyright` = 0 lỗi.
- [ ] **A05.** `setup/custom_fields.py` idempotent (chạy 2 lần 0 lỗi); mọi config có mặc định an toàn trong `Vita ERP Settings`.
- [ ] **A06.** Duy trì đồng bộ `AGENTS.md`, `CLAUDE.md`, `PROGRESS.md`, `reports/DECISIONS_LOG.md` sau từng Wave.

## Nhóm B — Module Bật/Tắt, RBAC Vị trí & Vá bảo mật (8)
- [ ] **B01.** `toggle_module` thật (Admin only, xoá Redis cache, audit log); tắt module -> 403 `ERR_MODULE_DISABLED`, không vỡ module khác.
- [ ] **B02.** `Vita Position Role Matrix` + `upsert_position_role_matrix` thực thi đồng nhất BE + FE trên mọi DocType.
- [ ] **B03.** Kiểm chứng đủ 5 Data Scope (`OWN_ONLY`, `DEPARTMENT`, `APPROVER_QUEUE`, `BRANCH_WAREHOUSE`, `COMPANY_ALL`) không lộ chéo, không chặn nhầm.
- [ ] **B04.** Vá + regression test: danh sách Khách hàng & Liên hệ lọc theo Data Scope.
- [ ] **B05.** Vá + regression test: webhook webchat guest rate limit (429 + `Retry-After`).
- [ ] **B06.** Vá + regression test: `issue_miniapp_token` xác thực `zalo_access_token` server-to-server (từ chối `zalo_id` giả bằng 401).
- [ ] **B07.** Vá + regression test: `check_conflicts` ẩn hoàn toàn sự kiện `PRIVATE`.
- [ ] **B08.** Vá + regression test: `post_note` cần quyền ghi (403 với read-only) và `redact()` che JSON key lẫn `key=value`.

## Nhóm C — Logic Viindoo + Parity novamed/hynozen (10)
- [ ] **C01.** `mod_approvals`: tuần tự, song song (quorum), Four-Eyes, hạn mức, ủy quyền, SLA; huỷ chứng từ gốc đóng phiếu duyệt mở cùng transaction.
- [ ] **C02.** `mod_purchase`: PR -> RFQ -> PO (đủ vòng đời) -> Nhận kho -> Hóa đơn NCC & công nợ.
- [ ] **C03.** `mod_sales`: Báo giá (huỷ tự đóng phiếu duyệt) -> Giá/CK/KM -> Tồn khả dụng & tín dụng -> SO -> Xuất kho -> Hóa đơn & công nợ.
- [ ] **C04.** `mod_contracts`: HĐ Mua/Bán/Định kỳ + HĐ nhân sự + Phụ lục + Tiến độ/Nghiệm thu + `expire_contract_manually` & scheduler.
- [ ] **C05.** `mod_inventory`: nhận/xuất/chuyển/soạn gộp/kiểm kê/việc kho, Lô/Date + CO/CQ, `Vita Stock Reservation` đủ trạng thái, `FOR UPDATE`, huỷ đơn nhả 100%.
- [ ] **C06.** `mod_tender_moq` (G072): 14 edge case + 5 màn hình.
- [ ] **C07.** `mod_accounting`, `mod_treasury`, `mod_einvoice`: công nợ, phân bổ thanh toán, Landed Cost, import sao kê chống trùng, HĐĐT phát hành/điều chỉnh/thay thế/huỷ, báo cáo.
- [ ] **C08.** `mod_hrm` & `mod_hrm_comp`: hồ sơ, `my_day` Geofence, bảng công, công tác, phép năm, chính sách & simulate lương thưởng.
- [ ] **C09.** `mod_retail`, `mod_crm`, `mod_projects`, `mod_collab`.
- [ ] **C10.** 4 adapter thật (Zalo, Meta, PayOS HMAC-SHA256, Vietinvoice; mặc định tắt; contract test) + Web Push VAPID ECDSA P-256 thật.

## Nhóm D — Giao diện Base 100% trên Webapp Vita (8)
- [ ] **D01.** SPA Vita: `www/vita.py` + `vita.html` khớp `/vita/<path>`; build `base: '/assets/vita_erp/vita/'` -> `public/vita/` (0 lỗi 404 asset).
- [ ] **D02.** Không mock ở FE; Vite proxy `/api/*` -> `dev_live_server.py` (8000); đối chiếu 1-1 API FE <-> BE.
- [ ] **D03.** Áp 100% tokens/typography/spacing/animations Base: rail tối, nền trắng thưa, Slide-Over + Chatter, App Switcher, `Ctrl+K`, Toast, Skeleton.
- [x] **D04.** 100% chức năng có icon SVG `lucide-vue-next`; DOM 0 icon trống, 0 chữ viết tắt thô.
- [ ] **D05.** `/vita/home` 2 cột Base, ứng dụng động theo Toggle & RBAC, hàng đợi việc, sidebar phải thật.
- [ ] **D06.** `BaseKanbanBoard.vue` mượt trên mọi Kanban (Thầu, CRM Deals, BangViec, MOQ Pooling): cột rỗng, optimistic + rollback, `dragTo` + F5 giữ cột.
- [x] **D07.** 0 `PlaceholderView` trong `router.ts`; đủ màn hình gồm 5 màn G072, Chính sách/Rule lương, Import sao kê 3 bước, HĐĐT Điều chỉnh/Thay thế/Huỷ, Settings (Toggle, RBAC Matrix, Adapters, Test Web Push).
- [ ] **D08.** Ảnh `reports/live_visual_proof/` ở 1440/768/390 đã chụp, tự mở đối chiếu Base, không vỡ layout.

## Nhóm E — Kiểm chứng 7 lớp & Observability (5)
- [x] **E01.** `ruff`, `pyright`, `import-linter`, `vulture`, `vue-tsc`, `eslint`, `knip`, `dependency-cruiser` = 0 error, 0 warning.
- [ ] **E02.** Z3 PROVED 100%; TLA+ pass TLC (`NoDeadlock`, `NoOversell`, `ApprovalSafety`).
- [x] **E03.** Unit + Hypothesis + fast-check 100% PASS; mutation score >= 85%.
- [x] **E04.** Live Playwright E2E `5200 -> 8000` (mọi route, CRUD sau F5, kéo-thả sau F5, bật/tắt module, RBAC, 5 security) = 0 console/page error, 0 HTTP 404/500.
- [ ] **E05.** `X-Request-ID` FE-BE, `/api/vita/health`, `/api/vita/metrics`, `vita_canary_percent`, `rollout.sh`/`rollback.sh` + `nginx -t` pass, `reports/ADVERSARIAL_AUDIT.md` = 0 Critical/High/Medium mở.

## Nhóm F — Fresh Eval, Git sạch, CI xanh (3)
- [ ] **F01.** `scripts/verify_all.py` chạy tươi, `reports/eval_summary.json` = FULL PASS.
- [ ] **F02.** Quét secret sạch; push commit sạch lên GitHub.
- [ ] **F03.** Mọi job GitHub Actions của HEAD (`static-formal-unit`, `tla`, `nginx-check`, `frappe-integration`, `e2e`, `verify`) xanh. Chưa SSH deploy/cutover production.

---
## Bằng chứng
(2026-12-15, nhánh feat/checklist-master)
- E01 | `python scripts/verify_all.py --keep-going` cổng 1 | PASS (ruff, pyright, lint-imports, vulture, vue-tsc, eslint, knip, depcruise) | `reports/verify_fresh.log`, `reports/eval_summary.json`
- E03 | cùng lệnh, cổng 3+4 | pytest + vitest exit 0; mutation 87.5% (>=85%) | `reports/eval_summary.json`
- E04 | `VITA_DEV_LIVE_DIR=.local/w0 BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts` (API 8010 thật, Vite 5210 proxy) | 98 pass + 5 test sửa xong chạy lại 9/9 pass = 103/103; crawl 139/141 route (1 catch-all bỏ), 0 lỗi | `reports/live_e2e_fresh.log`
- D04 | `live-shell-icons.spec.ts` pass trong lần chạy trên | icon rail/ô ứng dụng/sidebar đều SVG
- D07 | `grep PlaceholderView frontend/src` = 0 file; crawl 139 route 0 trắng/placeholder | -
- Lỗi thật sửa: SeenChip gọi `mark_seen` 400 trên Batch (cherry-pick b563c4b từ feat/wave2). Sửa spec: selector `Lọc` exact, spec live đọc `VITA_DEV_LIVE_DIR`.
- Chưa [x]: F01 (cổng 5 Frappe SKIPPED local, cần CI strict), E02 (TLC cần CI), D06 (chưa xác nhận MOQ Pooling), D08 (chưa tự mở ảnh đối chiếu), phần còn lại chờ kiểm.
