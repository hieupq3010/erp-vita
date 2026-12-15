# ARCHITECTURE_LOCK (2026-12-15)

Bản đồ 4 lớp. Đổi ranh giới dưới đây cần ghi `reports/DECISIONS_LOG.md`.

| Lớp | Vị trí | Ranh giới khoá |
|---|---|---|
| 1. Logic Viindoo (nguồn đặc tả, chỉ đọc) | `viindoo-erp-to-vita/`, `viindoo-inventory-audit/`, `E:\viindoo-admin-backup` | Không sửa; chỉ trích logic đúng |
| 2. Backend modular | `backend/apps/vita_erp/vita_erp/{vita_core,modules/<mod>/{domain,services,api}}` | `domain/` thuần, `Decimal`, không import frappe; module không import module khác (qua `vita_core.contracts`/events); `vita_core` không import `modules.*`; khoá bằng `backend/.importlinter` |
| 3. Webapp Vita | `frontend/src/{core,design-system,modules,router}`, `www/vita.py`+`vita.html`, build `public/vita/` | Route `/vita/*`, `base:/assets/vita_erp/vita/`, API `/api/vita/bootstrap`, `/api/method/*`; khoá bằng depcruise + knip |
| 4. Design tokens Base | `base-account-to-vita/02_design_system/` -> `frontend/src/design-system/` | Không hard-code màu/spacing; icon chỉ qua `iconRegistry.ts`; Kanban chỉ `BaseKanbanBoard.vue` |

Nguồn tham chiếu nghiệp vụ local: `E:\erp-novamed`, `E:\erp-hynozen` (chỉ đọc). Live 2 tầng: `scripts/dev_live_server.py` (8000, SQLite `.local/`) + Vite 5200; CI Linux Frappe thật.
Cổng duy nhất: `scripts/verify_all.py`. Deploy production: KHOÁ đến khi có lệnh riêng.
