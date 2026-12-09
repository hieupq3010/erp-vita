# PROGRESS — VITA ERP v2

| Phase | Trạng thái | Bằng chứng |
|---|---|---|
| 0 Preflight & blueprint | xong | commit Checkpoint 0 |
| 1 Lõi + harness + shell | đang làm | — |
| 2 Port retail/hrm/tender/inventory | chưa | — |
| 3 approvals/purchase/sales/contracts | chưa | — |
| 4 Tổng kiểm + adversarial review | chưa | — |
| 5 Git + canary | chưa, thiếu thông tin kết nối | — |

## Môi trường (kiểm 2026-12-09)
Có: python 3.12.10, node 24, uv, ruff 0.8.6, pytest 9.2, git, gh, ssh. Thiếu: bench, docker, java, rg, pyright (cài qua pip/npm nếu cần).

## Chặn / cần người dùng
- Git remote URL, SSH target, deploy path, `.env` production (Phase 5).
- Không chạy được `FrappeTestCase` / TLC trên máy này.

## Backlog
Xem `BACKLOG_V2.md` (tạo khi cần đóng băng hạng mục phụ).
