# 02 — RBAC theo vị trí và bật/tắt module

- `Vita Position Role Matrix`: Vị trí (Designation) → quyền theo module/chức năng: read, create, write, delete, submit, cancel, approve, export, print, view_cost_margin, override_price, lock_unlock.
- Data Scope: OWN_ONLY, DEPARTMENT, APPROVER_QUEUE, BRANCH_WAREHOUSE, COMPANY_ALL. Mặc định từ chối (deny by default); nhiều vị trí → hợp quyền nhưng scope mở rộng nhất chỉ khi quyền action tương ứng cũng được cấp.
- Mọi API ghi dùng `@module_guard("mod_x")` rồi `@require_permission(module, action)`. Module tắt → HTTP 403 `ERR_MODULE_DISABLED`, kể cả hook `doc_events` (hook phải tự kiểm cờ).
- Tắt module không xoá DB; `mod_core` không tắt được.
- Người tạo chứng từ không được duyệt cấp cuối của chính nó (Z3 Proof 2).
- FE: `/api/vita/bootstrap` trả module bật + quyền; menu/route/widget/nút liên kết chéo ẩn theo đó. FE không phải nguồn chân lý.
- Mọi thay đổi RBAC phải kèm test ma trận (vị trí thấp không vượt vị trí cao, không đọc chéo scope) và chạy lại `formal/z3_verify.py`.
