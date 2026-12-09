# CLAUDE.md — VITA ERP v2

Người dùng: phụ trách IT Novamed, xưng "anh", em xưng "em", trả lời tiếng Việt. Kế hoạch: `ARCHITECTURE_PLAN.md`. Tiến độ: `PROGRESS.md`. Quy tắc chi tiết: `.claude/rules/`.

## Bản đồ
- `backend/apps/vita_erp/vita_erp/vita_core/` — lõi: registry, rbac, flags, contracts, observability.
- `backend/apps/vita_erp/vita_erp/modules/<mod>/{domain,services,api}` — 10 module (`mod_core` luôn bật).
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
