# GAP_RUNTIME_LIVE — crawl live http://127.0.0.1:5200 (proxy → 127.0.0.1:8000, SQLite + mã vita_erp thật)
Script: `frontend/e2e/live-crawl.mjs` (đăng nhập Administrator, đi 59 route từ router). Dữ liệu thô: `reports/live_crawl.json`.

| # | Route | Lỗi | Trạng thái |
|---|---|---|---|
| 1 | /vita/login | 403 bootstrap khi chưa đăng nhập (đúng thiết kế), 404 tài nguyên | xem lại (404 là gì) |
| 2 | /vita/omnichannel | 404 `omnichannel.api.api.list_conversations` (đường dẫn thừa `api.`) | đã sửa FE |
| 3 | /vita/ai | 404 `ai_copilot.api.api.status` (cùng lỗi) | đã sửa FE |
| 4 | /vita/accounting/payments | pageerror `text.trim is not a function` (`paymentError` nhận number) | đã sửa FE |
| 5 | /vita/hrm/pay | 404 `comp_my_income`: seed thiếu dòng Comp Run; FE nên có empty state | giao dev-live seed |
| 6 | /vita/hrm/timesheet | Bảng công toàn "V"/0.00 dù có 4781 checkin seed | giao dev-live điều tra |
Tổng: 59 route, 6 console error, 4 HTTP ≥400 trước khi sửa. Chưa chạy lại sau sửa.
