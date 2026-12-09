# 01 — Ranh giới kiến trúc

- Mỗi module có 3 lớp: `domain/` (hàm thuần, Decimal, không I/O, không import frappe), `services/` (ORM Frappe), `api/` (whitelisted controller mỏng).
- `modules.A` không được import `modules.B`. Giao tiếp qua `vita_core.contracts` (Port/Protocol) và `vita_core.events`. Có fallback null-object khi module đích tắt.
- `vita_core` không được import `modules.*`.
- Kiểm bằng `import-linter` (`backend/.importlinter`) và `dependency-cruiser` (frontend). Vi phạm = lỗi build.
- Không copy mù từ `erp-hynozen`/`erp-novamed`: chỉ trích logic nghiệp vụ đúng, bỏ dead code. Phát hiện bằng `vulture`, `ruff`, `knip`.
- Python 3.11+, `from __future__ import annotations`, type hint đầy đủ; pyright strict cho `domain/` và `vita_core/`.
- TS: `strict`, `noUncheckedIndexedAccess`, `noImplicitOverride`; cấm `any` trừ khi có comment giải trình.
