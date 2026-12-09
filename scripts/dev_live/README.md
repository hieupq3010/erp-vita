Dev server local chạy mã vita_erp thật trên một lớp `frappe` giả (shim) lưu SQLite tại `.local/vita_dev.sqlite`.
Chạy: `.venv\Scripts\python.exe scripts/dev_live_server.py [--port 8000] [--reset] [--seed]` (DB rỗng tự seed; `--reset` xoá làm lại).
Chỉ dùng thư viện chuẩn Python; lắng nghe 127.0.0.1:8000, API dạng Frappe: `/api/method/...`, `/api/resource/...`, `/api/vita/{health,metrics,bootstrap}`.
Tài khoản thử (Administrator, CEO, trưởng phòng, nhân viên, thủ kho, kế toán, thực tập) và mật khẩu ngẫu nhiên nằm ở `.local/dev_users.json` (không commit).
Kết quả seed và bước nào lỗi ghi ở `.local/seed_report.json`; test nhanh: `python -m pytest -q --tb=short --maxfail=3 backend/tests/dev_live`.

Sai lệch so với Frappe thật (cần biết khi đọc kết quả):
1. Shim cho phép ghi doctype `Vita *` qua `/api/method/vita_erp.*` mà không kiểm DocPerm (check() của vita_erp vẫn chạy). Frappe thật sẽ chặn vì nhiều service gọi `doc.insert()` không `ignore_permissions` còn DocPerm Employee chỉ đọc; `/api/resource` vẫn siết DocPerm. Đây là sai lệch có chủ ý của dev-live, không phải hành vi production.
2. vita_erp chưa có adapter Frappe cho Port của hrm_comp (chấm công, nghỉ phép, ngày lễ, miễn chấm công) và StockPort của inventory_ops; dev-live gắn adapter riêng trong `scripts/dev_live/ports.py` (chỉ đọc/ghi bảng, không tính nghiệp vụ). Khi lên production cần adapter thật, nếu không bảng công trống và nhập kho trả 503.
