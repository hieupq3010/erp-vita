Dev server local chạy mã vita_erp thật trên một lớp `frappe` giả (shim) lưu SQLite tại `.local/vita_dev.sqlite`.
Chạy: `.venv\Scripts\python.exe scripts/dev_live_server.py [--port 8000] [--reset] [--seed]` (DB rỗng tự seed; `--reset` xoá làm lại).
Chỉ dùng thư viện chuẩn Python; lắng nghe 127.0.0.1:8000, API dạng Frappe: `/api/method/...`, `/api/resource/...`, `/api/vita/{health,metrics,bootstrap}`.
Tài khoản thử (Administrator, CEO, trưởng phòng, nhân viên, thủ kho, kế toán, thực tập) và mật khẩu ngẫu nhiên nằm ở `.local/dev_users.json` (không commit).
Kết quả seed và bước nào lỗi ghi ở `.local/seed_report.json`; test nhanh: `python -m pytest -q --tb=short --maxfail=3 backend/tests/dev_live`.
