# DECISIONS_LOG (tự quyết khi chạy tự hành)

## 2026-12-15 — Wave 0
- **D-001 `morluto/rea`:** MCP `rea` đã nạp trong phiên là bộ công cụ reverse-engineering (nhị phân, web bundle, Electron, trace), không phải bộ điều phối vòng lặp. Vòng lặp Research->Plan->Execute->Verify->Fix chạy bằng quy trình của chính phiên này (verify_all + subagent). `rea` chỉ dùng khi cần phân tích ngược nguồn tham chiếu (vd. bundle `account.base.vn`) ở chế độ chỉ đọc.
- **D-002 Nền xuất phát:** repo đã qua Checkpoint 1-7 + Wave2/3 (CI main xanh trước đó). Wave 0-5 không làm lại từ đầu mà kiểm tươi từng mục, chỉ sửa chỗ hở thật.
- **D-003 Nhánh:** làm trên `feat/checklist-master` cắt từ `main` (557ad5c), push nhánh + PR, không force-push.
- **D-004 `float` trong domain:** `hrm/domain/attendance_config.py` dùng `float` cho lat/lng/bán kính (toạ độ địa lý, không phải tiền/thuế/số lượng); chấp nhận, ghi chú ngoại lệ.
- **D-005 TLC local:** máy không có Java; TLA+ chỉ chứng minh bằng job CI `tla`.
- **D-006 Frappe thật:** máy không có bench/docker; lớp Frappe chỉ kiểm bằng job CI `frappe-integration`.
