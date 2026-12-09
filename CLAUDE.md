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

## Quyết định nghiệp vụ đã chốt (2026-12-09)
1. Approvals T5 (CEO): cấm auto-approve khi quá SLA, cấm bỏ qua T5. Cho Delegation có thời hạn (`delegate != requester`, ghi Audit Log). Không có ủy quyền thì giữ `PENDING_CEO_T5` + nhắc SLA. Cờ `allow_ceo_post_approval = False`.
2. Khuyến mại phần trăm chồng nhau: `stacking_mode` = `COMPOUNDING` (mặc định, nối tiếp theo `priority ASC`) | `ADDITIVE` | `EXCLUSIVE_BEST_WINS`. Trần `max_discount_cap` 50%, `final_price >= 0` (dưới giá vốn cần quyền `override_price`). Làm tròn VND.
3. Bậc tích luỹ tính bằng "Túi" qua `conversion_factor` của UOM Item; SKU không có quy đổi thì bỏ + log cảnh báo; cận dưới đóng (`>= tier_min_bags`); trả hàng/Credit Note trừ ngược.
4. Chấm công: KHÔNG gọi Nominatim (`enable_external_geocoding = False`). Chỉ lưu (lat, lng); kiểm bán kính offline bằng Haversine với Geofence. Reverse-geocoding nếu bật: bất đồng bộ `frappe.enqueue`, cache lưới ~11m, `geocoder_base_url` tự host.
5. Phép năm (BLLĐ 2019 Đ113–114), tham số trong `Vita HRM Settings`: gốc 12 ngày (14/16 theo nhóm), +1 ngày mỗi 5 năm thâm niên, tích luỹ tháng = năm/12 khi đủ >= 50% công chuẩn, thử việc tính gộp sau ký HĐLĐ, carry-over tối đa 5 ngày hết hạn 31/03. Bất biến `carryover + accrued_ytd - approved_used - pending_reserved >= 0`.
