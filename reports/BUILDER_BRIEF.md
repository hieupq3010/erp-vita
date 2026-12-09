# BUILDER BRIEF (chung cho mọi Builder Agent, Phiên #2 parity)
Worktree DUY NHẤT được ghi: `E:\erp-VITA-parity` (nhánh feat/full-parity-modules). KHÔNG đụng `E:\erp-VITA`. Nguồn cũ `E:\erp-hynozen`, `E:\erp-novamed` chỉ ĐỌC khi manifest thiếu.
Đọc: `PARITY_MANIFEST.md` (chỉ hàng của module mình), `CLAUDE.md`, `.claude/rules/01..04`, mẫu `backend/apps/vita_erp/vita_erp/modules/tender_moq/` (domain/services/api), `vita_core/{errors,money,invariants,contracts,frappe_api,rbac,parity_registry}.py`.
## Luật
- Backend `backend/apps/vita_erp/vita_erp/modules/<mod>/{domain,services,api}/__init__.py`. `domain/`: hàm thuần, KHÔNG import frappe/services, Decimal (cấm float), dataclass frozen, type đầy đủ (pyright strict pass), `from __future__ import annotations`, `assert_invariant()` đầu/cuối giao dịch tài chính/kho. `services/`: ORM Frappe (gọi qua `frappe`), `api/`: `@frappe.whitelist()` + `@module_guard("mod_x")` + kiểm quyền, mỏng. Module KHÔNG import module khác (chỉ vita_core.contracts Ports; tạo Port Protocol + null-object trong CHÍNH module mình nếu cần, vd `ports.py`). Module tắt => ModuleDisabledError (403).
- Tích hợp ngoài (Zalo/FB/PayOS/eInvoice/AI): Adapter Pattern (Protocol + Mock offline cho test), secret chỉ đọc từ ENV/Password field, `redact()` log, verify chữ ký HMAC (hmac.compare_digest), idempotency key.
- DocType JSON (nếu cần) đặt trong `modules/<mod>/doctype/`; chỉ khai báo tối thiểu, tên "Vita ...".
- Có hàm `simulate_*` không ghi DB cho tính toán quan trọng.
- Frontend `frontend/src/modules/<mod>/`: `types.ts`, `api.ts` (dùng `../../core/api`), `logic.ts` (thuần, test được), 1-3 `.vue` view (Vue3 `<script setup lang="ts">`, dùng token CSS `var(--...)` từ design-system, không hard-code màu), và `routes.ts` export `export const <mod>Routes: RouteRecordRaw[]` (meta: {module, requires, title}). TS strict, KHÔNG `any`.
- Test: `backend/tests/parity/test_<mod>_*.py` (pytest + Hypothesis cho bất biến), `frontend/src/__tests__/parity/<mod>.test.ts` (vitest). Test domain thuần, không cần frappe.
## CẤM sửa
`parity_registry.py`, `backend/.importlinter`, `www/vita*`, `vite.config.ts`, `deploy/*`, `formal/*`, `.github/*`, `scripts/verify_all.py`, `CLAUDE.md`, `PROGRESS.md`, router/routes.ts gốc, `modules/{approvals,purchase,sales,contracts,tender_moq,inventory,accounting,retail,hrm}/*`, thư mục module của Builder khác. KHÔNG git commit (Orchestrator commit).
## Cổng tự kiểm (chạy từ `E:\erp-VITA-parity`)
`cd backend && python -m ruff check --output-format=concise <đường dẫn mình> && python -m pyright <domain+ports mình> && python -m pytest -q --tb=short --maxfail=3 tests/parity/test_<mod>*`; `cd frontend && npx vue-tsc --noEmit && npx vitest run src/__tests__/parity/<mod>*`. Pyright chỉ bắt buộc cho domain/ (services/api bị exclude). Fail lặp 2 lần cùng nguyên nhân -> đọc root cause, không đoán mò.
## Báo cáo cuối
Tối đa 15 dòng: file đã tạo, số test pass (số thật), lệnh đã chạy + kết quả, chỗ chưa làm/thiếu, quyết định cần người dùng chốt.
