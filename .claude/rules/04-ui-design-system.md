# 04 — UI / Design system

- Nguồn: `base-account-to-vita/02_design_system/` (`tokens.css`, `animations.css`, `design-tokens.json`, `responsive-matrix.md`, `style-and-aesthetic.md`). Sao chép token vào `frontend/src/design-system/`; không hard-code màu/spacing.
- Base không responsive: Vita phải tự định nghĩa 4 breakpoint 1440 / 1280 / 768 / 390 (sidebar thu gọn → drawer, bảng → thẻ ở mobile).
- Gộp bậc xám theo khuyến nghị (≈3 nền, 4 chữ). Không dùng màu ngữ nghĩa cho trang trí.
- Component tái dùng: DataTable, FormRenderer, ApprovalBar, ChatterPanel, AppSwitcher, WorkspaceSidebar.
- Agent thiết kế nạp skill `design-taste-frontend`; rà soát xong bằng `web-design-guidelines`.
- Cấu trúc webapp giữ như `E:\erp-novamed\apps\nvm_web` (Vue 3 + vue-router + Vite, `base: /assets/<app>/vita/`, manifest, SPA qua `website_route_rules`).
