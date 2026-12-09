# PROGRESS — VITA ERP v2

| Phase | Trạng thái | Bằng chứng (chạy thật 2026-12-09) |
|---|---|---|
| 0 Preflight & blueprint | xong | commit Checkpoint 0 |
| 1 Lõi + harness + shell | **xong phần pure/FE; phần Frappe chưa chạy được** | pytest 37 pass; vitest 5 pass; Playwright 5 pass; Z3 11/11 PROVED; mutation 89.5% (111/124, `scripts/mutate.py`); ruff/pyright/import-linter/vulture/vue-tsc/eslint/knip/depcruise = 0 lỗi; build OK |
| 2 Port retail/hrm/tender/inventory | chưa | — |
| 3 approvals/purchase/sales/contracts | chưa | — |
| 4 Tổng kiểm + adversarial review | review Phase 1 đã làm 1 vòng, đã sửa các lỗi logic pure | — |
| 5 Git + canary | chưa, thiếu thông tin kết nối | — |

`verify_all.py` verdict hiện tại: **PARTIAL** (cổng 5 SKIPPED: không có bench/docker; mutation chạy riêng).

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
