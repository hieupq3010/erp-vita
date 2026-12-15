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

## 2026-12-16 — Sau audit đối kháng
- **D-009 Khoá Sổ quỹ:** khoá idempotency client không còn là tên dòng; server tạo `usr-<sha256(user,khoá)>`, từ chối tiền tố hệ thống (`PV-`, `sepay-`, `casso-`, `payos-`, `bank-`). `record_entry` thủ công chỉ nhận loại CASH_RECEIPT/PAYMENT/TRANSFER_IN/TRANSFER_OUT: không giả báo có ngân hàng. Seed dev đổi `BANK_CREDIT` -> `TRANSFER_IN`.
- **D-010 Webhook công khai:** trần body 64 KB (413), giới hạn theo IP 120/phút (429 + Retry-After, conf `vita_treasury_webhook_rate_per_min`); webchat tạo hội thoại mới 200/IP/ngày (`omni_webchat_new_conv_per_ip_day`); OTP CTV 10/giờ/IP và 300/giờ toàn cục; thiếu muối OTP trả 503.
- **D-011 Thứ tự kiểm:** quyền module kiểm trước khi tra bản ghi (người không quyền luôn nhận 403, không lộ tồn tại qua 404); cấu hình PayOS kiểm trước khi truy cập sổ.
- **D-012 Rủi ro còn mở:** M-04, M-06, M-10, M-13 (chi tiết ở ADVERSARIAL_AUDIT.md) chưa đóng hẳn; E05 giữ `[ ]` cho tới khi anh chốt chấp nhận rủi ro hoặc cho phép đổi schema (unique `(employee, year)`, cột tiền sang Decimal).
- **D-013 Test live theo giờ địa phương:** server dùng ngày địa phương, test dựng ngày UTC sẽ lệch sau 00:00 (GMT+7); spec live dùng ngày địa phương trừ chỗ FE mặc định UTC (`sp-del-...` ở gapJ).
