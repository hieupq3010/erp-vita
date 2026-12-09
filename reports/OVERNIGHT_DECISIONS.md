# Quyết định tự chốt xuyên đêm (2026-12-09)

1. Merge `feat/live-base-ui` vào `main` sạch; `api.ts` của hrm_comp bị merge làm rơi 4 dòng export -> khôi phục từ nhánh.
2. Adapter Port `hrm_comp` thật: `vita_erp/composition_hrm_comp.py` (composition root, ngoài `modules/`, giữ import-linter). `hrm_comp.services.common.ports()` mặc định trỏ tới nó; `frappe.conf["vita_hrm_comp_ports"]` vẫn ghi đè được.
3. Thủ kho: KHÔNG tự nạp khi `after_install` (giữ quyết định #12 deny-by-default). Cung cấp mẫu `vita_core/default_matrix.py` + API `apply_position_template` (System Manager, có audit); dev_live seed dùng mẫu này.
4. DocPerm: giữ mô hình System Manager rwcd + Employee read (nền) + hook `has_permission`/`permission_query_conditions` ánh xạ sang ma trận (kể cả export/print). Thêm test `test_docperm_audit.py`.
5. ruff local 0.8.6 lệch bản pin 0.17.6 (RUF100 báo nhầm noqa S608) -> cài đúng bản pin.
6. Rail mới của Base shell dùng `data-nav=<app id>`; cập nhật e2e mock cho khớp (admin, sales).
