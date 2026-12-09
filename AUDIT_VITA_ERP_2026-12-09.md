# Audit VITA ERP v2 — yêu cầu gốc vs thực tế (2026-12-09)

Phạm vi: chỉ đọc `E:\erp-VITA`. Không sửa file, không commit, không chạy lệnh trên server. Số liệu lấy từ `reports/eval_summary.json` và `PROGRESS.md`; không chạy lại `verify_all`.

**Kết luận:** Phase 0–4 có đủ mã, nhưng toàn bộ lớp Frappe chưa chạy lần nào. Phần chặn go-live là CI Frappe và đường dẫn SPA.

**Về hai file đặc tả gốc (prompt "gemini-code"):** không tìm thấy file `*gemini*` trong repo; `PROGRESS.md` và `ARCHITECTURE_PLAN.md` không trỏ tới. Đối chiếu theo `ARCHITECTURE_PLAN.md`, `CLAUDE.md`, `.claude/rules/`.

## (a) Hạng mục đầu vào

| Hạng mục | Mức | Bằng chứng |
|---|---|---|
| 10 module có `domain/services/api` | Đạt | 9 module nghiệp vụ trong `backend/apps/vita_erp/vita_erp/modules/` đủ 3 lớp; `mod_core` ở `vita_core/` |
| DocType | Đạt | 20 JSON + 20 `.py` trong `vita_core/doctype/`; `modules.txt` chỉ có "Vita Core" |
| Tắt module trả 403 `ERR_MODULE_DISABLED` | Một phần | `module_guard` (`frappe_api.py:55`), `errors.py:16`, `rbac.py:78`; hook `doc_events` tự kiểm cờ. Chưa chạy Frappe thật |
| Ẩn UI khi tắt module | Một phần | Guard route + `/api/vita/bootstrap`; chỉ có test Playwright dùng mock |
| RBAC theo vị trí + 5 data scope | Một phần | `rbac.py` đủ 5 scope; Z3 17/17 PROVED; hook `has_permission`/`permission_query_conditions` gắn 20 DocType. Chưa chạy Frappe thật |
| 14 edge-case `vita_tender_moq.md` | Một phần | `backend/tests/unit/test_tender_moq.py` có TC-A1..A4, B1..B5, C1..C2, D1..D3 (domain thuần; B5 chỉ mô hình tuần tự). Test `FrappeTestCase` thật: 0 file |
| 5 quyết định 2026-12-09 | Đạt (domain) / chưa xác minh (Frappe) | `delegation`, `promo_stack`, `accumulation`, `geofence`, `leave_balance`; test `test_decisions_2026_12.py` |
| Quyết định đợt 2 (mục 6–10) | Một phần | A1–A4 có mã + test (`test_custom_fields.py`, `test_settings_defaults.py`, `test_reservation_state.py`, `test_hrm_trip_exempt.py`); mục 7, 9 còn thiếu (xem b.6) |
| Gate `verify_all` | Một phần | PARTIAL, failed=[], skipped=`5_integration_frappe`. Gate 1/2/3/4/6 PASS |
| Số liệu | — | Z3 17/17; vitest 35; Playwright 19; mutation 81.0% (353/436, ngưỡng 80); pyright 0 lỗi |
| TLA+ | Chưa | `formal/*.tla` chưa chạy TLC (thiếu Java) |
| Frontend 4 module mới | Đạt (với mock) | `modules/{approvals,purchase,sales,contracts}/config.ts` dùng chung `DocListView/DocCreateView/DocDetailView`; mọi `method:` trong config đều có hàm whitelisted ở `api/*.py` |
| Frontend 5 module còn lại | Chưa | `router.ts:36`: inventory, accounting, retail, hrm, tender, home dùng `PlaceholderView` |
| Deploy canary | Một phần | `deploy/canary/rollout.sh`, `rollback.sh` (dry-run mặc định, cần `CONFIRM_CUTOVER=yes`); chưa chạy. GitHub: `main` và tag `v2.0.0-canary` cùng trỏ `c275fce` |

## (b) Việc dang dở theo ưu tiên

### Chặn go-live
1. **CI `frappe-integration` đang `if: false`** (`.github/workflows/ci-cd.yml:43`), chưa có test `FrappeTestCase` nào → gate 5 không bao giờ PASS. Độ lớn: **lớn**.
2. **Chưa có trang `www/vita`.** `hooks.py:11` route `/vita/<path>` → "vita" nhưng không có `www/` hay `templates/` → SPA 404. **Nhỏ**.
3. **Webapp build không đi cùng mã.** `public/vita/` bị `.gitignore` (dòng 36); `bench build --app vita_erp` (`rollout.sh:66`) không build Vue; `vite.config.ts` để `base: '/'` trong khi rule 04 yêu cầu `/assets/<app>/vita/`. **Vừa**.
4. **`rollout.sh:62` giả định `apps/vita_erp` là git root.** Repo đặt app ở `backend/apps/vita_erp/` → `git fetch` trên server sai chỗ. **Nhỏ**.
5. **Thiếu thông tin Phase 5:** địa chỉ pve01, xác thực Proxmox, `.env` production, đường dẫn deploy, xác nhận cutover. VM 4 GB đã được tư vấn là thiếu (chưa xác minh).

### Nên làm trước canary
6. Mục thiếu tự ghi trong `PROGRESS.md`: trạng thái PO của phiếu mua; endpoint hết hạn hợp đồng thủ công; huỷ báo giá chưa đóng phiếu duyệt đang mở; `/api/resource` chưa thử với backend thật. **Vừa**.
7. Còn từ review Phase 1: `redact()` chuỗi `key=value`; FEFO `FOR UPDATE`; API ghi bật/tắt module + RBAC. Một phần đã làm ở A3, chưa kiểm từng dòng (chưa xác minh). **Vừa**.
8. Không thấy `/metrics` hay `X-Request-ID` trong `*.py`; `vita_core/observability.py` có file nhưng chưa đọc kỹ; rule 01 yêu cầu có. Chưa xác minh. **Nhỏ**.
9. `vita_canary_percent` chỉ được set (`rollout.sh:71`, `rollback.sh:34`), không code nào đọc → canary chưa chia lưu lượng thật; cần nginx/LB. **Vừa**.
10. Z3 P2 chỉ phủ chế độ tuần tự; song song + four-eyes mới có Hypothesis. **Vừa**.

### Để sau
11. FE cho inventory, accounting, retail, hrm, tender. **Lớn**.
12. TLC cần Java; job `tla` trong CI đã có, chờ CI xanh. **Nhỏ**.
13. Mutation sát ngưỡng (81.0 vs 80); mutant sống ở `money.py`, `fefo.py`, `contract_quota.py`, `shelf_life_fefo.py`. **Vừa**.
14. `scripts/mutate.py` tự viết thay mutmut (mutmut không chạy trên Windows). **Nhỏ**.
15. Knip còn 1 gợi ý cấu hình dư (`playwright.config.ts`). **Nhỏ**.

## (c) Rủi ro khi chạy bench thật mà local chưa kiểm

- **`bench migrate`:** 20 DocType JSON chưa từng được Frappe nạp; lỗi schema (fieldtype, link, naming) chỉ lộ ở migrate.
- **Custom field:** `setup/custom_fields.py` trên Sales Order/Batch có thể xung đột field có sẵn của site.
- **Hook phân quyền:** `has_permission`/`permission_query_conditions` cho 20 DocType chưa chạy; sai = chặn nhầm hoặc lộ dữ liệu chéo scope. Ánh xạ vị trí qua `Employee.designation` chưa kiểm với dữ liệu thật.
- **Race kho:** `FOR UPDATE` giữ chỗ (A3) và TC-B5 chỉ kiểm bằng mô hình tuần tự, chưa có test song song trên MariaDB.
- **Scheduler:** hourly nhắc SLA T5, daily hết hạn hợp đồng, monthly tích luỹ phép chưa chạy thật.
- **FE với backend thật:** E2E dùng mock; `/api/resource` danh sách/chi tiết chưa thử; cấu trúc trả về `bootstrap` có thể lệch.
- **Cấu hình site:** `vita_default_approval_levels`, `vita_leave_chain`, `vita_commission_rates`, `vita_purchase_approval_threshold` (`PROGRESS.md:47`); thiếu thì dùng mặc định Python.
- **`ports_registry` nạp bằng `importlib`:** lỗi đường dẫn chỉ hiện lúc chạy.
- **Tài nguyên:** MariaDB + Redis + Frappe + build webapp trên VM 4 GB dễ hết RAM.

## Chưa xác minh
Nội dung từng hàm services/api; `observability.py`; việc có endpoint FE nào gọi ngoài `config.ts`, `approval.ts`, `DelegationView`.
