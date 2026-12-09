# Nối 12 module parity vào main (sau khi Phiên #1 xong)

Nhánh `feat/full-parity-modules` chỉ THÊM file. Merge sạch, rồi làm đúng các điểm nối dưới đây.

## 3 điểm nối bắt buộc
1. **Registry lõi** — `backend/apps/vita_erp/vita_erp/vita_core/registry.py` (+ `rbac.py`, `frappe_api.py`):
   `module_guard`, `rbac.decide`, `frappe_api.bootstrap` hiện dùng `registry.effective_state` chỉ biết 10 module lõi,
   nên MỌI endpoint parity trả 403 cho tới khi nối. Cách nối: thêm `parity_registry.PARITY_KEYS` vào `ALL_MODULES` và
   `parity_registry.PARITY_HARD_DEPS` vào `HARD_DEPS` (deps trỏ tới mod_accounting/mod_inventory/mod_hrm/mod_tender_moq,
   đứng trước nên một lượt `effective_state` là đủ). `parity_registry.py` có hàm tương đương để đối chiếu.
   Bổ sung `ACTIONS` thêm `manage_config`. Sinh hàng quyền: `parity_registry.permission_rows()` (12×8×5) vào `Vita Position Role Matrix`.
2. **hooks.py** — `backend/apps/vita_erp/vita_erp/hooks.py`: thêm `doctype_map.DOCTYPE_MODULE` cho các DocType parity
   (`parity_registry.PARITY_MODULES[*].doctypes` + DocType trong `modules/*/doctype/`) để có `has_permission`;
   đăng ký `modules.txt` (`Vita Inventory Ops`, …); thêm custom field `sub_features_json` (Long Text) vào `Vita Module Config`
   (`setup/custom_fields.py`); scheduler/webhook omnichannel/treasury/payos phải tự kiểm cờ module.
3. **Frontend** — `frontend/src/router.ts` + `routes.ts` + `core/access.ts` + `modules/admin/` (SettingsView):
   `routes.ts`: `...filterParityRoutes(parityRoutes, enabled)` từ `src/router/parity_routes.ts`;
   `core/access.ts`: thêm `PARITY_MODULE_IDS` vào `MODULE_IDS`; Settings: render `modules/settings/ParityModulesSettingsPanel.vue`
   (API `vita_erp.vita_core.parity_settings_api.{get_settings,set_module,set_sub_feature}`).

## Điểm nối phụ
- Composition root: `inventory_ops.ports.set_stock_port(...)`, `crm.ports.register(...)` (đơn hàng/công nợ/ticket/hợp đồng/báo giá),
  `collab.ports.register_work_items(...)` (adapter của projects), `hrm_comp.ports.register_ports(...)`, `tender_kanban` TenderPort.
- `module_guard` trong tender_kanban: Port gọi `tender_moq` qua adapter, không import trực tiếp.
- `backend/.importlinter`: hợp nhất `backend/.importlinter.parity` (independence 12 module + domain-pure).
- `frontend/vite.config.ts`: `test.include` thêm `src/__tests__/parity/**`; CI chạy `scripts/parity_eval.py`,
  `formal/z3_parity_verify.py`, `playwright test -c playwright.parity.config.ts`.
- Tên module ticket: `crm.ports.SOURCE_MODULE["tickets"]` đang trỏ `mod_service` (chưa tồn tại).
- Secret ENV: `VITA_PAYOS_CHECKSUM_KEY`, `VITA_BANK_HMAC_SECRET`, `VITA_EINVOICE_*`, `PORTAL_TOKEN_SECRET`, `ZALO_APP_SECRET`, key LLM.
  Cờ: `omni_enabled_channels`, `ai_enabled` (mặc định tắt), `ai_budget_cap` (mặc định 0), `einvoice_provider=dryrun`.

## Lệnh hợp nhất (tại E:\erp-VITA)
Merge `feat/full-parity-modules` vào `main`, nối các điểm trên, chạy `scripts/verify_all.py` + `formal/z3_parity_verify.py` + `scripts/parity_eval.py` pass 100%, push `main`, xoá worktree `E:\erp-VITA-parity`.
