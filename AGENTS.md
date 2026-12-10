# AGENTS.md — Bàn giao VITA ERP v2 (AI-agnostic)

Người dùng: phụ trách IT Novamed, xưng "anh". Trả lời tiếng Việt. Quy tắc dự án chi tiết: `CLAUDE.md`, `.claude/rules/*.md`, `ARCHITECTURE_PLAN.md`, `PROGRESS.md`.
Bản này ghi từ trạng thái thật lúc 2026-12-10 (khoảng 10:30 giờ máy). Mục nào ghi `[CHƯA XÁC MINH]` là điều chưa kiểm lại trong phiên viết file này.

## 1. Cold-Start Playbook (60 giây)
1. `git status --short` và `git branch --show-current`. Có phiên khác ghi cùng thư mục: file lạ chưa commit có thể là việc dở của họ, KHÔNG xoá/sửa nếu không chắc.
2. Đọc theo thứ tự: mục 2 và 4 của file này, `CLAUDE.md`, `PROGRESS.md` (Checkpoint 6 cuối file), `reports/MORNING_REPORT.md`, `reports/PARITY_NOVAMED_HYNOZEN_100.md`.
3. Xác minh hiện trạng, không tin số cũ: `python -m pytest -q --tb=short backend/tests`; `cd backend && python -m ruff check . && python -m pyright`; `cd frontend && npx vue-tsc --noEmit && npx eslint . --max-warnings 0 && npx knip && npx depcruise src --config .dependency-cruiser.cjs`.
4. Xem CI: `gh run list --limit 6`; đọc job đỏ bằng `gh run view <id> --log-failed`.
5. Tiếp tục từ dòng `[IN_PROGRESS]` rồi `[TODO]` đầu tiên ở mục 4.

Luật bất biến:
- Không lấy số liệu báo cáo cũ làm bằng chứng hoàn thành. Chỉ báo "xong" khi `scripts/verify_all.py` có exit code 0 thật và trích số thật (CLAUDE.md bất biến 5).
- Không viết mock giả ở FE để qua mặt Live E2E.
- Không chạm server production khi anh chưa xác nhận Phase 5 (mục 4.9).
- Không commit secret. Lỗi lặp 2 lần cùng nguyên nhân: dừng, đọc root cause.

## 2. Snapshot trạng thái (ghi lúc viết file)
- Nhánh đang làm: `feat/latest-work-2026-12-10`, HEAD `d12551a`, đã push lên origin. So với `origin/main`: 0 commit phía sau, 4 commit phía trước. Chưa merge vào `main`, chưa có PR.
- Nhánh `chore/upgrade-frappe-v16` (đã push): nâng stack Frappe/ERPNext v15 lên v16 (commit `f10b765`, `3c88e57`). Chưa merge. Nhánh `feat/latest-work…` được cắt sau nhánh này nên đã chứa 2 commit đó.
- Tag mới nhất: `v2.2.0-verified-complete`; trước đó `v2.0.1-rc2` (xanh trên CI với Frappe v15, 156 test Frappe).
- Chưa commit: 8 file sửa (marketing_service.py, payments_service.py, test_retail_gapl_domain.py, playwright.live.config.ts, PARITY_NOVAMED_HYNOZEN_100.md, 3 ảnh live_visual_proof) và khoảng 95 file mới chưa theo dõi (đợt gap J/K/L: retail, voucher, tích hợp, collab knowledge, treasury payments). Đây là việc dở của một phiên khác đang chạy; đợi họ commit.
- CI (GitHub Actions, workflow `ci-cd`): run `48453989269` (v16, lần 1): `frappe-integration` đỏ (20 lỗi, đã sửa bằng commit `3c88e57`). Run `48459748541` (v16, lần 2): `tla` xanh, `mutation-crosscheck` xanh, `frappe-integration` ĐỎ (nguyên nhân CHƯA đọc, đọc bằng `gh run view 48459748541 --log-failed`), `verify` chưa xong lúc ghi. Hai run trên nhánh `feat/latest-work-2026-12-10` (`48460591298`, `48462061271`) đang chạy lúc ghi. Job `nginx-validate` và `e2e` có trong workflow nhưng chưa xem kết quả `[CHƯA XÁC MINH]`.
- Local Windows: `scripts/dev_live_server.py` cổng 8000 (SQLite `.local/vita_dev.sqlite`) và Vite cổng 5200 đang chạy từ `E:\erp-VITA`. Mật khẩu thử nằm trong `.local/dev_users.json` (gitignored), không ghi vào đây. Có thêm worktree `E:\erp-VITA-live` (nhánh `feat/live-base-ui`, DB riêng) và worktree agent trong `.claude/worktrees/`.
- Kiểm gần nhất trên nhánh `feat/latest-work…` (local, trước đợt retail dở): ruff sạch, pyright 0 lỗi, vue-tsc sạch, eslint sạch, depcruise sạch, pytest pass (trừ test `test_event_reminder_sent_once_per_occurrence` fail khi chạy cả bộ, pass khi chạy riêng, nghi do đợt code dở). knip ĐỎ: báo `src/modules/retail/logic.ts`, `ops.ts`, `RetailOrdersView.vue` chưa dùng (file dở của phiên khác, chưa nối route). `verify_all.py` đầy đủ chưa chạy lại sau các sửa này.

## 3. Kiến trúc và quy tắc bất biến
- Monorepo: `backend/apps/vita_erp/vita_erp/{vita_core,modules,setup,tests}`, `frontend/src/{core,design-system,modules,router}`, `formal/` (Z3 + TLA+), `deploy/{canary,test}`, `scripts/` (gồm `dev_live/`), `reports/`. Tham chiếu chỉ đọc, bị gitignore: `base-account-to-vita/`, `viindoo-erp-to-vita/`, `vita_tender_moq.md`. Nguồn cũ: `E:\erp-hynozen`, `E:\erp-novamed`.
- 22 module khai báo ở `vita_core/registry.py` + `vita_core/parity_registry.py`: 10 lõi (`mod_core` luôn bật, không tắt được) + 12 parity (crm, omnichannel, portal_miniapp, treasury, einvoice, accounting_reports, inventory_ops, tender_kanban, hrm_comp, projects, collab, ai_copilot). Mặc định BẬT 18; TẮT 4: `mod_omnichannel`, `mod_einvoice`, `mod_ai_copilot`, `mod_portal_miniapp` (chờ khoá/webhook production). Hàng `Vita Module Config` tạo bởi `setup/install.py::seed_module_configs`.
- Tắt module: API trả 403 `ERR_MODULE_DISABLED` (cả hook `doc_events`), UI tự ẩn, không xoá DB.
- Lớp: `domain/` (hàm thuần, `Decimal`, cấm `float`, không import `frappe`) / `services/` (ORM) / `api/` (whitelisted, mỏng). `modules.A` không import `modules.B` (qua `vita_core.contracts`/events; kiểm bằng import-linter và dependency-cruiser). `vita_core` không import `modules.*`.
- RBAC: `Vita Position Role Matrix` theo Designation, mặc định từ chối. Action: read, create, write, delete, submit, cancel, approve, export, print, view_cost_margin, override_price, lock_unlock, manage_config. Data scope: OWN_ONLY, DEPARTMENT, APPROVER_QUEUE, BRANCH_WAREHOUSE, COMPANY_ALL (mở rộng nhất chỉ khi quyền action tương ứng cũng được cấp). Thứ tự decorator: `@module_guard("mod_x")` rồi `@require_permission(module, action)`. Người tạo không duyệt cấp cuối của chính nó (Z3 Proof 2). DocPerm Frappe: System Manager + Employee chỉ đọc, ghi qua service. Đổi RBAC phải kèm test ma trận và chạy lại `formal/z3_verify.py`.
- UI: nguồn thiết kế `base-account-to-vita/02_design_system/`. Icon dùng thư viện `lucide-vue-next` qua `frontend/src/design-system/iconRegistry.ts`. Component dùng chung: `BaseKanbanBoard.vue`, `BaseAppShell.vue`, `AppSwitcher.vue`, `BaseSubSidebar.vue`… Breakpoint tự định nghĩa 1440/1280/768/390. Agent thiết kế phải nạp skill `design-taste-frontend`, rà bằng `web-design-guidelines`. SPA chạy dưới `/vita/...`, asset `/assets/vita_erp/vita/`.
- Stack: đang chuyển Frappe/ERPNext v15 sang v16 (Python 3.14, Node 24, MariaDB 11.8 trên CI; `requires-python` của app vẫn `>=3.11` vì máy local Python 3.12). Test tích hợp dùng `IntegrationTestCase` (v16) với dự phòng `FrappeTestCase` ở `vita_erp/tests/utils.py`. Mã chưa được thử đầy đủ trên v16: coi CI là nguồn sự thật.

Quyết định nghiệp vụ đã chốt (KHÔNG hỏi lại; chi tiết ở `CLAUDE.md`):
- Đợt 1: (1) T5 CEO: cấm auto-approve quá SLA, cho Delegation có thời hạn (`delegate != requester`, ghi Audit Log), cờ `allow_ceo_post_approval = False`. (2) Khuyến mại %: `stacking_mode` COMPOUNDING mặc định | ADDITIVE | EXCLUSIVE_BEST_WINS, trần `max_discount_cap` 50%, `final_price >= 0`. (3) Bậc tích luỹ tính bằng "Túi" qua `conversion_factor`, cận dưới đóng, trả hàng trừ ngược. (4) Chấm công: KHÔNG gọi Nominatim, Haversine offline với Geofence. (5) Phép năm theo BLLĐ 2019: gốc 12 ngày, +1 mỗi 5 năm, carry-over tối đa 5 ngày hết hạn 31/03.
- Đợt 2: custom field tạo tự động ở `setup/custom_fields.py`; cấu hình đọc Vita ERP Settings, rồi `frappe.conf`, rồi mặc định Python (`settings_defaults.py`), ngưỡng duyệt mua mặc định 5.000.000 VND; `Vita Stock Reservation` có status RESERVED|CONSUMED|RELEASED + khoá FOR UPDATE; HRM v1 chỉ "Phép năm" trừ quỹ, công tác là phiếu `BUSINESS_TRIP` trong `mod_approvals`; Phase 5 chỉ chạy khi anh cung cấp Git URL/SSH/đường dẫn/xác nhận cutover; `submit_for_approval(ref_doctype, ref_name)` chỉ 2 tham số; `after_install` không seed quyền ma trận.
- Đợt 3: 12 module parity mặc định như trên; DocType parity nằm ở `vita_core/doctype/`; dữ liệu lương/sổ quỹ/HĐĐT chỉ System Manager qua service.
- Điểm chờ anh xác nhận: mục 7 của `base-account-to-vita/HANDOVER_REPORT.md` (file nằm trong thư mục tham chiếu bị gitignore). Điểm nào đã áp mặc định thì ghi ở đó; chưa đọc lại trong phiên viết file này `[CHƯA XÁC MINH]`.

## 4. Task ledger
Nhãn: `[DONE_VERIFIED]` đã có bằng chứng chạy thật | `[DONE_UNVERIFIED]` đã code, chưa có bằng chứng | `[IN_PROGRESS]` | `[TODO]`.
1. UI kiểu Base.vn: `[IN_PROGRESS]`. Shell, icon registry, Kanban kéo-thả (`frontend/src/design-system/BaseKanbanBoard.vue`) có từ Checkpoint 6; live E2E 21/21 và 30 ảnh `reports/live_visual_proof/` là số của Checkpoint 6 (ngày 2026-12-10 sáng), chưa chạy lại sau các thay đổi sau đó. Pass khi: `frontend/e2e/live-full-verification.spec.ts` xanh, 0 console.error, 0 tràn ngang ở 1440/768/390.
2. 5 lỗ hổng Medium (khách/liên hệ lọc scope, rate limit webchat guest, `issue_miniapp_token` tin `zalo_id`, `check_conflicts` lộ event PRIVATE, `post_note` chỉ cần read): `[DONE_UNVERIFIED]` hoặc `[IN_PROGRESS]` `[CHƯA XÁC MINH]`. Có file mới `crm/services/customer_scope.py`, `omnichannel/domain/ratelimit.py`, `omnichannel/domain/guard.py`. Pass khi: mỗi lỗ hổng có test âm tính trong `backend/tests` và `reports/MORNING_REPORT.md` đóng mục Medium.
3. G072 Gói thầu VITA-native (Control Tower, HĐ nguyên tắc 4 tab, split-pane gọi hàng + lot inspector, min/max, rổ MOQ + co-purchase ledger Largest Remainder): `[IN_PROGRESS]`. Code ở `frontend/src/modules/tender/`, `backend/.../modules/tender_moq/`. Pass khi: có trong `reports/GAP_NOVAMED_100_MATRIX.md` với trạng thái `VERIFIED_LIVE` và test live.
4. 3 UI còn thiếu (soạn chính sách/rule lương thưởng + simulate; import sao kê 3 bước dry-run + chống trùng; điều chỉnh/thay thế/huỷ HĐĐT): `[IN_PROGRESS]` `[CHƯA XÁC MINH]`. Code gần đây: `frontend/src/modules/hrm_comp/PayPolicyView.vue`, `einvoice/EInvoiceView.vue`, `treasury/`.
5. Parity 100% novamed/hynozen: `[IN_PROGRESS]`. Ma trận: `reports/GAP_NOVAMED_100_MATRIX.md` (Checkpoint 6: 93/95 `VERIFIED_LIVE`), `reports/PARITY_NOVAMED_HYNOZEN_100.md` (đang được phiên khác sửa). Pass khi: mọi dòng `VERIFIED_LIVE`.
6. Web Push (G002, G011): `[DONE_UNVERIFIED]` mức hạ tầng. Còn thiếu: khoá VAPID riêng chỉ ở `frappe.conf`, gửi thử qua dịch vụ push thật, `pywebpush` + receiver local. Pass khi: integration test gửi thật pass.
7. 4 adapter HTTP thật (Zalo OA/MiniApp, Meta, PayOS HMAC-SHA256 + idempotency, Vietinvoice): `[IN_PROGRESS]`. File mới: `modules/*/integrations/`, `composition_integrations.py`, `vita_core/integration_{api,policy,runtime}.py`, `tests/parity/test_integrations_contract.py`. Pass khi: contract test pass + nút kiểm tra kết nối trong Settings (`frontend/src/modules/admin/IntegrationsSettingsPanel.vue`). Khoá thật do anh cấp (mục 9).
8. Hạ tầng kiểm chứng: `[IN_PROGRESS]`. Có `nginx-validate` và `tla` trong `.github/workflows/ci-cd.yml`. Việc còn: đưa `frappe-integration` trên v16 về XANH (đang đỏ, xem mục 2); chạy lại `python scripts/verify_all.py` đầy đủ và trích số thật; đồng bộ `PROGRESS.md`/`README.md` (README đã đổi sang v16, PROGRESS chưa có mục v16); knip xanh (chờ đợt retail dở được nối route).
9. Phase 5 Go-Live/Canary: `[TODO]`, ĐANG CHỜ ANH. Cần: SSH hoặc địa chỉ pve01 + xác thực Proxmox, đường dẫn bench và tên site, Git URL, xác nhận cutover (`CANARY_ONLY` hoặc `FULL_CUTOVER`), khoá thật cho Zalo/Meta/PayOS/Vietinvoice. Script: `deploy/canary/rollout.sh`, `rollback.sh` (dry-run mặc định, chạy thật cần `CONFIRM_CUTOVER=yes`, luôn sao lưu DB trước).
10. Merge vào `main`: `[TODO]`. Điều kiện: phiên đang viết đợt gap J/K/L commit xong; `verify_all` xanh; CI v16 xanh. Anh đã đồng ý "chờ rồi merge".

## 5. Bảy lớp bảo đảm chất lượng (công cụ, lệnh)
1. Hình dạng codebase: `graphify` (nếu có `graphify-out/`), `knip`, `vulture`.
2. Static và ranh giới (chạy trong `backend/` và `frontend/`): `ruff check .`, `ruff format --check .`, `pyright` (strict cho `domain/` và `vita_core/`), `lint-imports` (`backend/.importlinter`), `vulture`, `vue-tsc --noEmit`, `eslint . --max-warnings 0`, `knip`, `depcruise src --config .dependency-cruiser.cjs`.
3. Test: pytest (unit, Hypothesis ở `backend/tests/property`), vitest (fast-check), mutation có mục tiêu (`scripts/mutate.py`, ngưỡng 80%), FrappeTestCase/IntegrationTestCase ở CI (`deploy/test/run-tests.sh`), Playwright mock và live (`frontend/playwright*.config.ts`).
4. Hình thức: `python formal/z3_verify.py`, `formal/z3_parity_verify.py`, `formal/*.tla` (TLC chạy ở CI job `tla`).
5. Runtime: `vita_core/observability.py`, `X-Request-ID`, `/api/vita/health`, `/api/vita/metrics`, `redact()`, canary (`deploy/canary/`).
6. Vòng phản hồi: `scripts/verify_all.py` (cổng duy nhất, ghi `reports/eval_summary.json`) và GitHub Actions.
7. Phán đoán agent: `.claude/rules/`, review phản biện (bảo mật, race, Frappe thật). Số liệu gần nhất đáng tin: mục 2.

## 6. Lệnh chuẩn trên Windows (PowerShell)
Chạy local live (hai cửa sổ):
```powershell
python scripts/dev_live_server.py --port 8000
cd frontend; npm run dev -- --port 5200 --host 127.0.0.1 --strictPort
```
Có sẵn `scripts/start_vita_local.ps1` `[CHƯA XÁC MINH cách dùng]`. Trang: `http://127.0.0.1:5200/vita/home`. Nếu `python` mặc định không chạy được server, dùng Python 3.14 của uv: `C:\Users\hieup\AppData\Roaming\uv\python\cpython-3.14-windows-x86_64-none\python.exe`.
Kiểm tra:
```powershell
python -m pytest -q --tb=short --maxfail=3 backend/tests
python formal/z3_verify.py
python scripts/verify_all.py --skip-mutation
cd frontend; npx vitest run; npx playwright test
gh run list --limit 6
```
Lưu ý: khi đầu ra qua pipe, một số công cụ bị lọc mất dòng (ví dụ pytest chỉ in "No tests collected"); ghi ra file rồi đọc file.

## 7. Bẫy kỹ thuật (đừng vấp lại)
- Máy Windows không có Docker/WSL/MariaDB/bench/Java: local dùng `scripts/dev_live_server.py` (SQLite, shim Frappe ở `scripts/dev_live/`), Frappe + MariaDB thật chỉ chạy ở GitHub Actions. Hành vi `DocPerm`, `has_permission`, `FOR UPDATE`, `ports_registry`, `www/vita` khác giữa dev_live và Frappe thật: đừng tin dev_live cho các điểm này.
- Cổng gần nhất đã đỏ vì lỗi chỉ lộ trên Frappe thật: client MariaDB đòi TLS, `apps.txt` thiếu xuống dòng, `get_setting` bị Currency 0 che mặc định, `manage_config` thiếu trong Select. Trên v16: ERPNext đòi bật Stock Settings "Activate Serial / Batch No for Item" (`enable_serial_and_batch_no_for_item`) trước khi tạo Item có lô; `FrappeTestCase` deprecated.
- Hai thư mục chạy server: `E:\erp-VITA` (main/nhánh hiện tại, DB riêng) và worktree `E:\erp-VITA-live` (nhánh `feat/live-base-ui`). Chạy nhầm thư mục thì không thấy thay đổi. Mật khẩu thử khác nhau theo từng thư mục (`.local/dev_users.json` của mỗi nơi).
- Nhiều phiên cùng ghi vào một thư mục: số lỗi lint có thể đổi trong lúc chạy. Chạy ruff đúng chỗ cổng chạy: từ `backend/`, lệnh `ruff check .`. `# noqa` đặt cuối dòng không có tác dụng với câu lệnh nhiều dòng và có thể rơi vào trong chuỗi SQL: dùng `per-file-ignores` trong `backend/pyproject.toml` kèm ghi chú.
- File `.py` ở repo có CRLF ở nhiều nơi: khi sửa bằng script, giữ nguyên kiểu xuống dòng (`newline=''`).
- Mutation đầy đủ mất khoảng 52 phút: chỉ chạy có mục tiêu trên file `domain/` đã sửa; CI có job `mutation-crosscheck`.
- DocType JSON phải có `modified`/`creation` cố định `2026-12-09 00:00:00.000000` (test `test_doctype_map`).
- Bỏ qua khi quét: `node_modules/`, `.local/`, `dist/`, `.hypothesis/`, `.ruff_cache/`, `apps/frappe/`, `apps/erpnext/`, `.claude/worktrees/`.
- Bảo mật: không ghi mật khẩu, API key, khoá VAPID riêng, cookie vào file này hoặc vào git. Chỉ trỏ tới `.local/dev_users.json`, `.env.example`. Khoá VAPID riêng chỉ nằm ở `frappe.conf`.

## 8. Key file index
- Lõi: `backend/apps/vita_erp/vita_erp/vita_core/{registry.py,parity_registry.py,rbac.py,default_matrix.py,frappe_api.py,doctype_map.py,settings_defaults.py,contracts.py,ports_registry.py,observability.py}`, `hooks.py`, `setup/{install.py,custom_fields.py}`, `composition_*.py`.
- Test tích hợp Frappe: `backend/apps/vita_erp/vita_erp/tests/utils.py`; test nhanh: `backend/tests/{unit,parity,property,dev_live}`.
- Lint/boundary: `backend/pyproject.toml`, `backend/.importlinter`, `frontend/.dependency-cruiser.cjs`, `frontend/knip*`.
- Frontend: `frontend/src/{routes.ts,router/,core/apps.ts,core/api.ts,core/views/HomeView.vue,design-system/}`, `frontend/e2e/live-full-verification.spec.ts`, `frontend/playwright.live.config.ts`.
- Dev live: `scripts/dev_live_server.py`, `scripts/dev_live/{boot,server,shim,store,seed*.py}`.
- CI/deploy: `.github/workflows/ci-cd.yml`, `deploy/test/{run-tests.sh,docker-compose.frappe-test.yml}`, `deploy/canary/`.
- Cổng và báo cáo: `scripts/verify_all.py`, `scripts/parity_eval.py`, `scripts/mutate.py`, `reports/{MORNING_REPORT.md,GAP_NOVAMED_100_MATRIX.md,PARITY_NOVAMED_HYNOZEN_100.md,eval_summary.json}`, `PROGRESS.md`, `PARITY_MANIFEST.md`.

## 9. Giao thức cập nhật liên tục
Mọi AI (phiên này và AI kế tiếp) PHẢI cập nhật Mục 2 và Mục 4 của file này ngay sau mỗi commit/checkpoint hoàn tất một hạng mục, hoặc ngay khi sắp chạm giới hạn token, rồi `git commit` riêng hoặc kèm commit tính năng. Chỉ ghi điều đã kiểm bằng lệnh thật; điều chưa kiểm ghi `[CHƯA XÁC MINH]`. Không ghi secret.
