# 03 — Tài chính và kiểm thử

- Tiền, thuế, tỷ lệ, số lượng: `Decimal` với context rõ ràng; làm tròn qua helper chung `vita_core.money`. Cấm `float`.
- Phân bổ chi phí (Landed Cost): Largest Remainder, tổng phân bổ == tổng gốc tuyệt đối.
- Giữ chỗ tồn: FEFO theo `expiry_date`, `reserved <= eligible_on_hand`, không âm. Đủ 100% thì 0 Material Request.
- Giao dịch tài chính/kho/duyệt: `assert_invariant()` đầu và cuối; lỗi mang mã chuẩn + correlation ID.
- API tính toán quan trọng có bản `simulate` không ghi DB.
- Kiểm thử: unit (domain 100%) → Hypothesis/fast-check → mutmut trên domain trọng yếu (≥80%) → tích hợp (FrappeTestCase, chạy ở CI) → Playwright E2E.
- Lỗi lặp 2 lần cùng nguyên nhân: dừng, đọc root cause. Không báo hoàn thành khi chưa có exit code 0 thật của `scripts/verify_all.py`.
