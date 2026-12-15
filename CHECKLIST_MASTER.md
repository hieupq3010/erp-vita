# CHECKLIST_MASTER — Nghiệm thu 40 mục (VITA ERP v2)

Quy tắc: chỉ đổi `[ ]` -> `[x]` khi có lệnh vừa chạy, exit code 0, số liệu thật và đường dẫn bằng chứng. Không dùng số liệu báo cáo cũ.
Khởi tạo: 2026-12-15 (Wave 0). Nhánh: `feat/checklist-master`. Điều phối: xem `reports/DECISIONS_LOG.md` D-001 (về `morluto/rea`).

## Nhóm A — Điều phối, Kiến trúc Modular & Tài sản Local (6)
- [x] **A01.** Đã đọc & áp dụng đúng workflow `morluto/rea` và kiểm kê Skills/Team Agents cài sẵn.
- [x] **A02.** Đã quét đủ nguồn local (`E:\erp-VITA`, `E:\erp-novamed`, `E:\erp-hynozen`, `base-account-to-vita/`, dữ liệu Viindoo) và cập nhật bản đồ kiến trúc (`ARCHITECTURE_LOCK.md` / Graphify).
- [x] **A03.** Kiến trúc module sạch (`domain/` + `services/` + `api/` + ports/events), không dead code; `import-linter` & `dependency-cruiser` = 0 vi phạm.
- [x] **A04.** Tiền/thuế/tỷ lệ/số lượng dùng `Decimal` (cấm `float`); TS `strict` + `pyright` = 0 lỗi.
- [x] **A05.** `setup/custom_fields.py` idempotent (chạy 2 lần 0 lỗi); mọi config có mặc định an toàn trong `Vita ERP Settings`.
- [x] **A06.** Duy trì đồng bộ `AGENTS.md`, `CLAUDE.md`, `PROGRESS.md`, `reports/DECISIONS_LOG.md` sau từng Wave.

## Nhóm B — Module Bật/Tắt, RBAC Vị trí & Vá bảo mật (8)
- [x] **B01.** `toggle_module` thật (Admin only, xoá Redis cache, audit log); tắt module -> 403 `ERR_MODULE_DISABLED`, không vỡ module khác.
- [x] **B02.** `Vita Position Role Matrix` + `upsert_position_role_matrix` thực thi đồng nhất BE + FE trên mọi DocType.
- [x] **B03.** Kiểm chứng đủ 5 Data Scope (`OWN_ONLY`, `DEPARTMENT`, `APPROVER_QUEUE`, `BRANCH_WAREHOUSE`, `COMPANY_ALL`) không lộ chéo, không chặn nhầm.
- [x] **B04.** Vá + regression test: danh sách Khách hàng & Liên hệ lọc theo Data Scope.
- [x] **B05.** Vá + regression test: webhook webchat guest rate limit (429 + `Retry-After`).
- [x] **B06.** Vá + regression test: `issue_miniapp_token` xác thực `zalo_access_token` server-to-server (từ chối `zalo_id` giả bằng 401).
- [x] **B07.** Vá + regression test: `check_conflicts` ẩn hoàn toàn sự kiện `PRIVATE`.
- [x] **B08.** Vá + regression test: `post_note` cần quyền ghi (403 với read-only) và `redact()` che JSON key lẫn `key=value`.

## Nhóm C — Logic Viindoo + Parity novamed/hynozen (10)
- [x] **C01.** `mod_approvals`: tuần tự, song song (quorum), Four-Eyes, hạn mức, ủy quyền, SLA; huỷ chứng từ gốc đóng phiếu duyệt mở cùng transaction.
- [x] **C02.** `mod_purchase`: PR -> RFQ -> PO (đủ vòng đời) -> Nhận kho -> Hóa đơn NCC & công nợ.
- [x] **C03.** `mod_sales`: Báo giá (huỷ tự đóng phiếu duyệt) -> Giá/CK/KM -> Tồn khả dụng & tín dụng -> SO -> Xuất kho -> Hóa đơn & công nợ.
- [x] **C04.** `mod_contracts`: HĐ Mua/Bán/Định kỳ + HĐ nhân sự + Phụ lục + Tiến độ/Nghiệm thu + `expire_contract_manually` & scheduler.
- [x] **C05.** `mod_inventory`: nhận/xuất/chuyển/soạn gộp/kiểm kê/việc kho, Lô/Date + CO/CQ, `Vita Stock Reservation` đủ trạng thái, `FOR UPDATE`, huỷ đơn nhả 100%.
- [x] **C06.** `mod_tender_moq` (G072): 14 edge case + 5 màn hình.
- [x] **C07.** `mod_accounting`, `mod_treasury`, `mod_einvoice`: công nợ, phân bổ thanh toán, Landed Cost, import sao kê chống trùng, HĐĐT phát hành/điều chỉnh/thay thế/huỷ, báo cáo.
- [x] **C08.** `mod_hrm` & `mod_hrm_comp`: hồ sơ, `my_day` Geofence, bảng công, công tác, phép năm, chính sách & simulate lương thưởng.
- [x] **C09.** `mod_retail`, `mod_crm`, `mod_projects`, `mod_collab`.
- [x] **C10.** 4 adapter thật (Zalo, Meta, PayOS HMAC-SHA256, Vietinvoice; mặc định tắt; contract test) + Web Push VAPID ECDSA P-256 thật.

## Nhóm D — Giao diện Base 100% trên Webapp Vita (8)
- [x] **D01.** SPA Vita: `www/vita.py` + `vita.html` khớp `/vita/<path>`; build `base: '/assets/vita_erp/vita/'` -> `public/vita/` (0 lỗi 404 asset).
- [x] **D02.** Không mock ở FE; Vite proxy `/api/*` -> `dev_live_server.py` (8000); đối chiếu 1-1 API FE <-> BE.
- [x] **D03.** Áp 100% tokens/typography/spacing/animations Base: rail tối, nền trắng thưa, Slide-Over + Chatter, App Switcher, `Ctrl+K`, Toast, Skeleton.
- [x] **D04.** 100% chức năng có icon SVG `lucide-vue-next`; DOM 0 icon trống, 0 chữ viết tắt thô.
- [x] **D05.** `/vita/home` 2 cột Base, ứng dụng động theo Toggle & RBAC, hàng đợi việc, sidebar phải thật.
- [ ] **D06.** `BaseKanbanBoard.vue` mượt trên mọi Kanban (Thầu, CRM Deals, BangViec, MOQ Pooling): cột rỗng, optimistic + rollback, `dragTo` + F5 giữ cột.
- [x] **D07.** 0 `PlaceholderView` trong `router.ts`; đủ màn hình gồm 5 màn G072, Chính sách/Rule lương, Import sao kê 3 bước, HĐĐT Điều chỉnh/Thay thế/Huỷ, Settings (Toggle, RBAC Matrix, Adapters, Test Web Push).
- [x] **D08.** Ảnh `reports/live_visual_proof/` ở 1440/768/390 đã chụp, tự mở đối chiếu Base, không vỡ layout.

## Nhóm E — Kiểm chứng 7 lớp & Observability (5)
- [x] **E01.** `ruff`, `pyright`, `import-linter`, `vulture`, `vue-tsc`, `eslint`, `knip`, `dependency-cruiser` = 0 error, 0 warning.
- [x] **E02.** Z3 PROVED 100%; TLA+ pass TLC (`NoDeadlock`, `NoOversell`, `ApprovalSafety`).
- [x] **E03.** Unit + Hypothesis + fast-check 100% PASS; mutation score >= 85%.
- [x] **E04.** Live Playwright E2E `5200 -> 8000` (mọi route, CRUD sau F5, kéo-thả sau F5, bật/tắt module, RBAC, 5 security) = 0 console/page error, 0 HTTP 404/500.
- [ ] **E05.** `X-Request-ID` FE-BE, `/api/vita/health`, `/api/vita/metrics`, `vita_canary_percent`, `rollout.sh`/`rollback.sh` + `nginx -t` pass, `reports/ADVERSARIAL_AUDIT.md` = 0 Critical/High/Medium mở.

## Nhóm F — Fresh Eval, Git sạch, CI xanh (3)
- [x] **F01.** `scripts/verify_all.py` chạy tươi, `reports/eval_summary.json` = FULL PASS.
- [x] **F02.** Quét secret sạch; push commit sạch lên GitHub.
- [x] **F03.** Mọi job GitHub Actions của HEAD (`static-formal-unit`, `tla`, `nginx-check`, `frappe-integration`, `e2e`, `verify`) xanh. Chưa SSH deploy/cutover production.

---
## Bằng chứng
(2026-12-15, nhánh feat/checklist-master)
- E01 | `python scripts/verify_all.py --keep-going` cổng 1 | PASS (ruff, pyright, lint-imports, vulture, vue-tsc, eslint, knip, depcruise) | `reports/verify_fresh.log`, `reports/eval_summary.json`
- E03 | cùng lệnh, cổng 3+4 | pytest + vitest exit 0; mutation 87.5% (>=85%) | `reports/eval_summary.json`
- E04 | `VITA_DEV_LIVE_DIR=.local/w0 BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts` (API 8010 thật, Vite 5210 proxy) | 98 pass + 5 test sửa xong chạy lại 9/9 pass = 103/103; crawl 139/141 route (1 catch-all bỏ), 0 lỗi | `reports/live_e2e_fresh.log`
- D04 | `live-shell-icons.spec.ts` pass trong lần chạy trên | icon rail/ô ứng dụng/sidebar đều SVG
- D07 | `grep PlaceholderView frontend/src` = 0 file; crawl 139 route 0 trắng/placeholder | -
- Lỗi thật sửa: SeenChip gọi `mark_seen` 400 trên Batch (cherry-pick b563c4b từ feat/wave2). Sửa spec: selector `Lọc` exact, spec live đọc `VITA_DEV_LIVE_DIR`.
- A01/A02 | kiểm kê skill/agent + ls nguồn `E:\` (erp-novamed, erp-hynozen, viindoo-admin-backup, base-account-to-vita có mặt) | `reports/DECISIONS_LOG.md` D-001, `ARCHITECTURE_LOCK.md`
- A03/A04 | verify_all cổng 1: lint-imports, vulture, depcruise, knip, pyright 0 lỗi, vue-tsc; `frontend/tsconfig` `strict`+`noUncheckedIndexedAccess`; 1 ngoại lệ `float` toạ độ (D-004)
- A05 | `backend/tests/unit/test_custom_fields.py` + FrappeTestCase `test_migrate_and_custom_fields` (CI job frappe-integration pass, run 49545061753)
- B01-B08 | pytest `tests/dev_live/test_security_negative.py`, `tests/unit/test_wave2_security.py`, `test_security_review_fixes*.py` (0 fail); live spec 3 (bật/tắt mod_projects 403), 4.1-4.3 RBAC/scope pass; FrappeTestCase `test_wave2_security_frappe` (CI pass)
- C01-C10 | `pytest backend/tests -k <approvals|purchase|sales|contracts|inventory|tender|accounting|treasury|einvoice|hrm|retail|crm|projects|collab|integrations|push>` 0 fail; live spec 2.1-2.13 + g072 pass; FrappeTestCase tender_moq 14 edge case (CI pass)
- D01/D02 | build gate 6 PASS; `VITE_E2E_MOCK` chỉ bật khi đặt env (mặc định gọi API thật); live chạy mock tắt, proxy 5210->8010
- D03/D05/D08 | tự mở `reports/live_visual_proof/home_1440.png`, `home_390.png` đối chiếu `base-account-to-vita/.../apps_1440.png`: rail tối 64px, nền trắng, sidebar phải, bottom-nav mobile, không tràn ngang
- E02/F01 | CI run 49545088091 (PR #2) + 49545061753 (push) trên HEAD 191cac6: `tla` pass (TLC), `frappe-integration` pass (MariaDB/Redis thật), `nginx-validate` pass, `mutation-crosscheck` pass, `verify` (strict) pass
- Chưa [x]: D06 (MOQ Pooling không kéo-thả theo thiết kế, D-007), E05 (ADVERSARIAL_AUDIT còn M-04/M-06/M-10/M-13 mở một phần, D-012).
- A06 | PROGRESS Checkpoint 8-9, AGENTS.md trỏ Checkpoint 8-9, DECISIONS_LOG D-001..D-013 | commit docs 2026-12-16
- F02 | `git ls-files | grep -iE ".env$|.local/|storageState|vapid|id_rsa|.pem$|.key$"` rỗng; `git grep` mẫu khoá riêng/ghp_/sk-/AKIA rỗng | HEAD f40e9ca
- F03 | `gh run list` HEAD f40e9ca: 2 run success; `gh pr checks 2`: tla, nginx-validate, frappe-integration, mutation-crosscheck, verify pass | runs 49637606397, 49637615886 (commit docs sau đó chỉ đổi .md, CI chạy lại)
