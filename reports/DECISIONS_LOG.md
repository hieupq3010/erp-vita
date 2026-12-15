# DECISIONS_LOG (tự quyết khi chạy tự hành)

## 2026-12-15 — Wave 0
- **D-001 `morluto/rea`:** MCP `rea` đã nạp trong phiên là bộ công cụ reverse-engineering (nhị phân, web bundle, Electron, trace), không phải bộ điều phối vòng lặp. Vòng lặp Research->Plan->Execute->Verify->Fix chạy bằng quy trình của chính phiên này (verify_all + subagent). `rea` chỉ dùng khi cần phân tích ngược nguồn tham chiếu (vd. bundle `account.base.vn`) ở chế độ chỉ đọc.
- **D-002 Nền xuất phát:** repo đã qua Checkpoint 1-7 + Wave2/3 (CI main xanh trước đó). Wave 0-5 không làm lại từ đầu mà kiểm tươi từng mục, chỉ sửa chỗ hở thật.
- **D-003 Nhánh:** làm trên `feat/checklist-master` cắt từ `main` (557ad5c), push nhánh + PR, không force-push.
- **D-004 `float` trong domain:** `hrm/domain/attendance_config.py` dùng `float` cho lat/lng/bán kính (toạ độ địa lý, không phải tiền/thuế/số lượng); chấp nhận, ghi chú ngoại lệ.
- **D-005 TLC local:** máy không có Java; TLA+ chỉ chứng minh bằng job CI `tla`.
- **D-006 Frappe thật:** máy không có bench/docker; lớp Frappe chỉ kiểm bằng job CI `frappe-integration`.
- **D-007 MOQ Pooling kéo-thả (D06):** cột của `MoqPoolingView` (Đang gom / Đủ MOQ / Chờ duyệt ngoại lệ / Đã khoá-PO) suy ra từ trạng thái nghiệp vụ; chuyển cột = `request_exception` / `lock_and_create_po` (sinh PO, có tiền). Kéo-thả sẽ vượt bước xác nhận nên giữ bảng chỉ đọc (bấm mở chi tiết), vẫn dùng `BaseKanbanBoard`. Thầu, CRM Deal, Bảng việc kéo-thả thật (live test pass). Nếu anh muốn kéo-thả cho MOQ, cần chốt luật chuyển cột.
- **D-008 Mock FE:** thư mục `frontend/src/core/mock` còn cho gate Playwright mock (`VITE_E2E_MOCK=1`, bị chặn ở production); mặc định và toàn bộ live chạy API thật.
