# Báo cáo kiểm tra đối kháng (read-only) - VITA ERP, nhánh feat/checklist-master

Phạm vi: `backend/apps/vita_erp/vita_erp` + router/API frontend. Không sửa mã, không chạm host production hay hệ thống ngoài. Phương pháp: AST quét 509 hàm `@frappe.whitelist` (so decorator), đọc service/domain của các đường nhạy cảm, đối chiếu route FE với view và API backend. Mọi mục "cần xác minh" là điều chỉ chứng minh được trên bench/CI (môi trường local không có bench).

## Tổng hợp

| Mức | Số lượng |
|---|---|
| Critical | 0 |
| High | 2 |
| Medium | 12 |
| Low | 8 |
| Info | 6 |

## Top 5

1. H-01 Khoá idempotency do client chọn làm tên dòng Sổ quỹ, va chạm khoá hệ thống (`PV-`, `sepay-`, `casso-`, `payos-`): phiếu chi báo ĐÃ CHI mà không có dòng OUT, hoặc giao dịch ngân hàng thật bị nuốt.
2. H-02 Sổ quỹ: ghi/huỷ/đóng ca/nhập sao kê không kiểm scope theo sổ/chi nhánh (`check(M, action)` không kèm Record).
3. M-01/M-02 Hộp thư đa kênh và HĐĐT không áp Data Scope: người chỉ có OWN_ONLY vẫn đọc/ghi mọi hội thoại, mọi hoá đơn.
4. M-05 `payos_webhook` (guest) nạp toàn bộ bảng lệnh thanh toán TRƯỚC khi kiểm chữ ký: khuếch đại tải không cần xác thực.
5. M-06/M-07 Race: số dư phép (không unique `(employee, year)`, kiểm trùng lịch trước khi khoá) và Yêu cầu mua (không `FOR UPDATE` ở `mark_received`/`submit`).

## Đã kiểm, đạt (xác nhận nhanh các mục đã vá)

- Module guard: 509 endpoint whitelisted; mọi endpoint ngoài `vita_core/*` đều có `@module_guard`. Hàm không guard nằm ở `vita_core` (bootstrap, health, metrics, shell_api, push_api, notify_api, matrix/integration/parity settings): đều tự kiểm đăng nhập hoặc `require_admin()` (System Manager).
- Quyền ghi qua service đều có `check()`; các service lớn (treasury vouchers, purchase, approvals, hrm, tender_moq, retail) dùng `record_of`/`Record` theo bản ghi.
- Four-Eyes: `rbac.decide` chặn `SELF_APPROVAL`; `engine.py:62`, `delegation.py:50,87,95` chặn người yêu cầu tự quyết; `shift.approve_variance` chặn thủ kho tự duyệt chênh lệch; `submit_for_ref` lấy requester = chủ chứng từ, số tiền/cấp/SLA do server quyết; `act()` khoá `for_update` trước khi đọc trạng thái.
- Phân quyền vị trí: `_require_position_within_caller`, cấm tự đổi chức danh/tự bổ nhiệm (`profile_service.py:49,134,188`); `upsert_position_role_matrix`/`apply_position_template`/`set_module` chỉ System Manager, có audit.
- Webhook: SePay/Casso/PayOS/bank so sánh `hmac.compare_digest`, khoá chỉ đọc từ env/conf, thiếu khoá = từ chối; txn id có tiền tố nhà cung cấp (`sepay-`, `casso-`, `payos-`) nên không đè nhau; Casso có cửa sổ thời gian (`bank_providers.py:67`); log PayOS đã `redact`; metrics token so sánh hằng thời gian, rỗng = từ chối.
- Push: allowlist host HTTPS, cấm userinfo, `max_redirects = 0` (`push.py:107`), payload che email/số dài, route nội bộ `/vita`.
- Giữ chỗ tồn: khoá Batch + đọc `FOR UPDATE`, idempotent theo `(reserved_for, item, warehouse)`.
- Doc hook `has_permission`/`permission_query_conditions` đọc owner/department/branch từ DB, không tin đối tượng trong bộ nhớ; escape SQL bằng `frappe.db.escape`.
- Dead links FE: 0 route trỏ tới view không tồn tại (46/46 import lazy resolve được); mọi đường `/vita/...` trong mã đều khớp một route; mọi hàm backend mà FE gọi qua tiền tố `vita_core.*_api.` và hậu tố `file.fn` đều có `@frappe.whitelist`.

## Phát hiện

### [HIGH] H-01 - Khoá idempotency do client chọn làm PK dòng Sổ quỹ, va chạm khoá hệ thống
- File: `modules/treasury/services/treasury_service.py:76-101` (`record_entry`, `_post_entry`), `modules/treasury/api/treasury.py:37` (nhận `kind`, `idempotency_key` từ client), `modules/treasury/services/payments_service.py:93-101` (`_pay`), `modules/treasury/services/bank_hooks_service.py:30-52`.
- Mô tả: `idempotency_key` của client trở thành `name` của `Vita Cash Entry`. Hệ thống tự dùng khoá `PV-<phiếu chi>`, `sepay-<id>`, `casso-<id>`, `payos-<txn>`. `cashbook.post` chỉ coi trùng khi trùng id TRONG CÙNG sổ (`cashbook.py:88`) và `_pay` bỏ qua cờ `duplicate` của `_post_entry` (`payments_service.py:97` rồi gán `PAID`).
- Kịch bản: người có quyền `create` (vd thủ quỹ/nhân viên bình thường) gọi `record_entry(book=A, direction=IN, amount=1, kind=..., idempotency_key="PV-PV-0042")` khi biết (autoname tuần tự) tên phiếu chi sắp duyệt. Khi người duyệt bấm duyệt: cùng sổ -> `post` trả "trùng", phiếu vẫn chuyển PAID (assert `exists(ENTRY,key)` cũng đúng) nhưng KHÔNG có dòng OUT thật, số dư sổ sai. Khác sổ -> `insert` đụng khoá chính, phiếu chi 500, không thanh toán được. Tương tự đặt trước `sepay-<id>`: giao dịch thật từ ngân hàng bị tính là trùng và bỏ qua (`_ingest` đếm `duplicate`), thất thoát đối soát.
- Khuyến nghị: đặt tên dòng do server sinh (hash), tách cột `idempotency_key` có namespace theo nguồn (`user:<uid>:<key>`); từ chối tiền tố dành riêng (`PV-`, `sepay-`, `casso-`, `payos-`, `bank-`); `_pay` phải kiểm `res["duplicate"]` và ném `InvariantViolation` nếu dòng đã tồn tại mà không thuộc chính phiếu đó; chỉ cho `record_entry` nhận `kind` thuộc danh mục thủ công.

### [HIGH] H-02 - Sổ quỹ ghi/huỷ không kiểm scope theo sổ (IDOR theo sổ/chi nhánh)
- File: `treasury_service.py:76-80 record_entry`, `:104-111 void_entry`, `:135 import_commit`, `:312-343 shift_open/shift_close/shift_approve_variance`, `:465-473 statement_commit`, `:208-216 payos_create_link`.
- Mô tả: mọi hàm chỉ gọi `check(M, "<action>")` không truyền `rbac.Record` nên mọi scope (kể cả `OWN_ONLY`/`BRANCH_WAREHOUSE`) đều qua. `Vita Cash Book` có `branch`/`department` nhưng không được dùng để kiểm. `shift_close` còn tải ca bằng `frappe.get_doc` không `for_update` (`_shift`, dòng 299) nên đóng ca và duyệt chênh lệch có thể chạy chồng.
- Kịch bản: thủ kho chi nhánh B có `create`/`write` gọi `statement_commit(book=<sổ chi nhánh A>, rows=[+500.000.000 IN])` hoặc `void_entry`/`shift_close(name=<ca của người khác>, counted_cash=...)`. Số dư sổ tăng giả rồi được rút bằng phiếu chi (chỉ cần duyệt).
- Khuyến nghị: dựng `Record(owner, department, branch)` từ `Vita Cash Book`/`Vita Cash Shift` đọc từ DB và truyền vào `check`; khoá ca `for_update` giống `_load_voucher`.

### [MEDIUM] M-01 - Hộp thư đa kênh không áp Data Scope, assign tới user tuỳ ý
- File: `modules/omnichannel/services/__init__.py:151-181` (`list_conversations`, `assign`, `set_status`), `inbox_service.py:43-200` (`list_inbox`, `get_conversation`, `update_contact`, `tag_attribution`, `send_payment_link`).
- Mô tả: chỉ `check(M, read|write)` không Record; không dùng `apply_data_scope`. `assign` không kiểm `user` tồn tại, đang bật hay có quyền `mod_omnichannel`.
- Kịch bản: nhân viên scope OWN_ONLY đọc toàn bộ hội thoại (tên, số điện thoại khách), đổi trạng thái, gán hội thoại của người khác cho một tài khoản bất kỳ, gửi link thanh toán qua hội thoại không thuộc mình.
- Khuyến nghị: lọc danh sách bằng `apply_data_scope`; mọi hàm nhận `conv` dùng `check(M, action, record_of("Vita Conversation", conv))`; `assign` dùng `can_user(user, M, "write")`.

### [MEDIUM] M-02 - Hoá đơn điện tử không áp scope
- File: `modules/einvoice/services/einvoice_service.py:334 lookup`, `:364 list_invoices`, `:397 get_invoice`, `:424 render`, `:220 adjust`, `:251 replace`, `:297 cancel`.
- Mô tả: `check(M, "read"|"write"|"cancel")` không Record. Chỉ ràng buộc bởi việc cấp quyền ma trận, không theo bản ghi/chi nhánh.
- Kịch bản: người dùng được cấp `read` scope phòng ban xuất PDF/XML (base64) mọi hoá đơn công ty; người có `write` điều chỉnh/thay thế hoá đơn của phòng khác.
- Khuyến nghị: Record theo `department/branch` của hoá đơn; `apply_data_scope` cho danh sách.

### [MEDIUM] M-03 - Đọc Sổ quỹ/sự kiện ngân hàng không lọc scope
- File: `payments_service.py:412 bank_event_list` (số tài khoản, nội dung chuyển khoản, mã thanh toán của mọi sổ), `:273 receipt_candidates` (liệt kê mọi Sales Invoice còn nợ), `treasury_service.py:350 book_list`, `:366 book_entries`, `:66 book_summary`, `:509 statement_batches`, `:259 payos_link_status`.
- Kịch bản: vị trí có `read` scope OWN_ONLY vẫn thấy toàn bộ dòng sổ, số dư và nhật ký webhook ngân hàng (PII/tài khoản).
- Khuyến nghị: `apply_data_scope("mod_treasury","read", rows)` như `voucher_list`/`receipt_list` đã làm.

### [MEDIUM] M-04 - Đặt giữ chỗ tồn theo nhãn tuỳ ý, không kiểm kho/chi nhánh (squatting)
- File: `modules/inventory/api/reservation.py:44-52 reserve`, `services/reservation_service.py:96`.
- Mô tả: chỉ `check(MOD, "write")` không Record; `reserved_for` là nhãn tự do; trả chỗ của người khác cần `lock_unlock`.
- Kịch bản: nhân viên bất kỳ có `write` đặt giữ chỗ mọi lô FEFO của một mặt hàng dưới nhãn `SO-xxxx` đang trống, chặn bán/xuất; chỉ người có `lock_unlock` mới nhả được. Kho thuộc chi nhánh khác vẫn đặt được.
- Khuyến nghị: kiểm `Record(branch=Warehouse.branch)`; `reserved_for` phải trỏ chứng từ thật mà người gọi có quyền `write`; hạn mức số lượng giữ chỗ chưa xác nhận.

### [MEDIUM] M-05 - `payos_webhook` guest nạp toàn bảng lệnh trước khi kiểm chữ ký
- File: `treasury_service.py:158-171` (`frappe.get_all(LINK, ...)` trước `payos.process_webhook` ở dòng 171, nơi mới `verify_webhook_signature`). Tương tự `bank_webhook` dòng 280 nạp toàn bộ `ENTRY` (sau verify, nên chỉ tốn tài nguyên khi kẻ gửi hợp lệ), và `import_commit:136-141` nạp toàn bộ khoá.
- Kịch bản: kẻ ngoài bắn POST rác (chữ ký sai) với tốc độ cao; mỗi request đọc toàn bảng `Vita Payment Link` rồi mới trả 400. Không có rate-limit cho nhóm webhook treasury (chỉ webchat có).
- Khuyến nghị: verify chữ ký ngay đầu (tách `verify_webhook_signature` ra trước), sau đó tra đúng `order_code` bằng `get_value`; thêm giới hạn kích thước body và rate-limit IP cho 4 webhook guest.

### [MEDIUM] M-06 - Phép năm: race tạo dòng quỹ và kiểm trùng lịch ngoài khoá
- File: `modules/hrm/services/leave_service.py:57-68 balance_row`, `:170-246 request_leave` (overlap check ở dòng ~190 chạy TRƯỚC `balance_row(lock=True)` ở ~204), DocType `vita_core/doctype/vita_leave_balance/vita_leave_balance.json` (`autoname: hash`, không unique `(employee, year)`).
- Mô tả: hai request đầu năm cùng lúc đều thấy chưa có dòng và cùng `insert` -> hai dòng quỹ; `get_value` về sau lấy dòng tuỳ ý, bất biến `carryover + accrued - used - reserved >= 0` bị phá. Kiểm trùng lịch không nằm trong khoá nên hai đơn trùng ngày cùng lọt (loại phép không trừ quỹ không có khoá nào). `float(days)` lưu cột Float.
- Khuyến nghị: unique index `(employee, year)` + `INSERT ... ON DUPLICATE KEY`/bắt lỗi trùng; khoá hàng Employee (`FOR UPDATE`) đầu hàm trước overlap check; đổi cột số ngày sang Decimal.

### [MEDIUM] M-07 - Yêu cầu mua: đọc-sửa-ghi không khoá
- File: `modules/purchase/services/request_service.py:86-101 mark_received`, `:40 submit`, `:57 finalize`, `:77 create_po`, `:65 reopen`.
- Mô tả: `frappe.get_doc(DOCTYPE, name)` không `for_update`. Hai lần nhận một phần đồng thời cùng đọc `received_qty` rồi ghi đè (mất cập nhật: nhận thiếu/thừa); hai `submit` đồng thời tạo hai phiếu duyệt trước khi `_assert_no_open_request` kịp khoá (hàm này chỉ được gọi bên trong approval service sau lần đọc status).
- Khuyến nghị: `frappe.get_doc(..., for_update=True)` ở mọi chuyển trạng thái; `received_qty` lưu Decimal.

### [MEDIUM] M-08 - Giao hàng thầu vượt số lượng đơn gọi hàng (race)
- File: `modules/tender_moq/services/contract_service.py:409-441 record_delivery` (tổng đã giao đọc không khoá, dòng ~425-436), `:452 d.db_set("paid_amount", float(...))`.
- Kịch bản: hai request giao cùng `call_off` song song đều thấy `delivered + q <= co.qty` và cùng ghi, tổng vượt đơn gọi hàng. `record_payment` đã khoá đúng (`for_update`) nhưng lưu `paid_amount` bằng float.
- Khuyến nghị: khoá `call_off` `for_update` trước khi cộng; cột tiền Decimal/Currency.

### [MEDIUM] M-09 - Tác vụ nền bỏ qua cờ module tắt
- File: `modules/projects/services/task_service.py:484 run_recurring`, `:550 send_daily_digest`; `modules/contracts/services/contract_service.py:63 expire_due_contracts`; (hook scheduler khai ở `hooks.py:93-112`).
- Mô tả: quy tắc 3 "tắt module = 403 + ẩn, hook phải tự kiểm cờ". Ba job này không kiểm `effective_state`: tắt `mod_projects`/`mod_contracts` vẫn tiếp tục sinh việc định kỳ, ghi bản tin, chuyển hợp đồng sang Expired. (Các job khác đã kiểm đúng: hrm accrual, retail, collab, crm, inventory_ops, tender_moq.)
- Khuyến nghị: thêm đầu hàm `if not registry.effective_state(requested_modules()).get(MODULE): return`.

### [MEDIUM] M-10 - Webchat guest: token chỉ kiểm regex; chống lạm dụng dựa vào IP
- File: `modules/omnichannel/domain/adapters.py:223-240 WebchatAdapter`, `domain/guard.py:65-87`, `services/__init__.py:108-122`.
- Mô tả: widget token là bí mật dùng chung nhúng trong JS công khai; token phiên khách chỉ cần khớp `^[A-Za-z0-9_-]{16,40}$` (không do server cấp), nên mỗi request tự sinh được một "khách"/hội thoại mới. Khi không gửi `Origin` mà có widget token thì qua (curl). Giới hạn tần suất khoá theo `frappe.local.request_ip`: cần xác minh trên bench rằng giá trị này không lấy từ `X-Forwarded-For` do client đặt. Token bucket đọc-sửa-ghi không nguyên tử (tự nêu trong `guest_guard.py` docstring).
- Kịch bản: spam tạo hàng nghìn hội thoại/contact rác (đổi `token` mỗi request, mỗi IP ~120/phút), làm đầy hộp thư và gây nhiễu AI suggest.
- Khuyến nghị: server cấp token phiên có ký (HMAC + hạn); quota hội thoại mới theo IP/ngày; xác nhận proxy chỉ tin XFF từ nginx.

### [MEDIUM] M-11 - OTP CTV: SMS pumping, đoán mã song song, mã giới thiệu suy được
- File: `modules/retail/services/partner_service.py:73-134`, `domain/partner.py:63-100`.
- Mô tả: (a) `request_otp` guest chỉ giới hạn 5 lần/giờ/SỐ, không giới hạn theo IP/tổng: kẻ tấn công bắn OTP tới hàng loạt số khác nhau (đốt chi phí SMS/ZNS, spam người khác). (b) `attempts` cập nhật đọc-sửa-ghi không khoá nên nhiều request song song cùng đọc `attempts<5` và đoán đồng thời (OTP 6 chữ số, 5 OTP/giờ). (c) `register` đọc `used` rồi ghi sau, không khoá: một OTP hợp lệ dùng cho hai đăng ký song song; `_unique_referral` kiểm tồn tại rồi tạo. (d) salt rơi về hằng `"vita-otp"` khi thiếu `encryption_key` (`_salt`, dòng 62). (e) `referral_code = sha256(mobile:n)[:8]` không muối: ai biết số điện thoại CTV tính được mã, `lookup_ref` (guest, không rate-limit) xác nhận và trả tên hiển thị.
- Khuyến nghị: rate-limit IP + toàn cục cho `request_otp`/`lookup_ref`; `UPDATE ... SET attempts = attempts + 1 WHERE attempts < 5` nguyên tử và khoá dòng OTP `for_update` trong `register`; mã giới thiệu sinh ngẫu nhiên (`secrets`) lưu DB; không cho phép salt mặc định (thiếu cấu hình = lỗi).

### [MEDIUM] M-12 - Endpoint ghi chấp nhận GET; hai bản `set_module` lệch bảo vệ
- File: 23 hàm ghi không có `methods=["POST"]`: `vita_core/frappe_api.py:724 set_module`, `:749 apply_position_template`, `:759 upsert_position_role_matrix`; `approvals/api/endpoints.py:29,45,53,73,84` (submit/approve/reject/create_delegation/submit_business_trip); `purchase/api/endpoints.py:24,32,48,57,65`; `sales/api/sales_api.py:26,38,50,77`; `inventory/api/reservation.py:45,54`; `contracts/api/endpoints.py:24`; `accounting/api/invoice.py:25`; `omnichannel/api/__init__.py:249`.
- Mô tả: Frappe chỉ kiểm CSRF token với phương thức không an toàn; hàm cho phép GET tránh được kiểm tra này. Thực nghiệm cần chạy trên bench: Frappe không commit giao dịch của request GET (chỉ UNSAFE method), nên nhiều thay đổi có thể bị rollback, nhưng tác dụng phụ ngoài DB (email, enqueue, xoá cache, gọi dịch vụ) vẫn chạy. `parity_settings_api.set_module` (POST) và `frappe_api.set_module` (cho phép GET) cùng bật/tắt module nhưng bảo vệ khác nhau; FE (`ModuleAdmin.vue:15`) dùng bản cũ.
- Khuyến nghị: thêm `methods=["POST"]` cho mọi hàm ghi (đặc biệt 3 hàm quản trị RBAC/module); hợp nhất `set_module`.

### [MEDIUM] M-13 - Tiền/số lượng lưu `float` ở biên DB và API (vi phạm bất biến 1)
- File: `modules/accounting/services/invoice_service.py:44-46` (`net/tax/total` float trong Vita Invoice Draft), `tender_moq/services/contract_service.py:367,368,438,452` (`qty/unit_price/amount/paid_amount`), `tender_moq/services/demand_service.py:329-330` (PO `amount`), `pool_hub_service.py:414,463,548`, `inventory/services/reservation_service.py:123`, `hrm/services/leave_service.py:161,219` (số ngày phép), `accrual_service.py:151-164`.
- Mô tả: tính toán bằng Decimal nhưng lưu/đọc lại bằng float; cộng dồn `paid_amount` qua float tích luỹ sai số, so sánh `a > owed` dựa trên Decimal(str(float)).
- Khuyến nghị: cột `Currency/Float` precision cố định + `Decimal(str(round(...)))` quanh mọi đọc; ưu tiên cột chuỗi Decimal như `Vita Cash Entry.amount`.

### [LOW] L-01 - Webhook không có cửa sổ chống replay (SePay, Zalo, Meta) và Casso cho phép token tĩnh
- File: `bank_providers.py:32-37` (SePay API key tĩnh), `:76` (Casso `secure-token` không timestamp), `omnichannel/domain/security.py:38-67`.
- Ảnh hưởng: replay một request đã bắt được chỉ lặp lại tin/giao dịch đã có (được chặn bởi idempotency theo id); rủi ro thực chỉ nếu khoá tĩnh bị lộ. Khuyến nghị: bỏ nhánh `secure-token` khi đã bật chữ ký; kiểm `timestamp` Zalo trong cửa sổ.

### [LOW] L-02 - Allowlist push theo hậu tố rộng, không hạn chế cổng
- File: `vita_core/push_logic.py:16-22,48-58`. `googleapis.com` gồm `storage.googleapis.com` (bucket do người dùng điều khiển), `windows.com`, `apple.com`; cổng bất kỳ. Người đăng ký chỉ gửi được POST mù có chữ ký VAPID tới các host này (không đọc được phản hồi). Khuyến nghị: allowlist chính xác `fcm.googleapis.com`, `*.push.services.mozilla.com`, `*.notify.windows.com`, `web.push.apple.com`; cổng 443.

### [LOW] L-03 - `geocoder_base_url` không kiểm SSRF
- File: `modules/hrm/services/geocode.py:34-46`. URL do System Manager cấu hình, gọi qua `make_get_request` không chặn IP nội bộ/metadata. Mặc định tắt (quyết định 4). Khuyến nghị: tái dùng `integration_policy.validate_base_url` + chặn dải riêng.

### [LOW] L-04 - AI Copilot: ngân sách và tiêu thụ token
- File: `modules/ai_copilot/services/__init__.py:70-130`. `_spent()` không khoá nên các yêu cầu song song cùng vượt `ai_budget_cap`; `simulate(prompt)` chỉ cần `read`, không giới hạn độ dài prompt/tần suất; `copilot_suggest(conversation_id)` chưa kiểm quyền với hội thoại gốc khi `ContextPort` thật được nối. Khuyến nghị: khoá/đếm nguyên tử, giới hạn kích thước, kiểm `record_of` hội thoại.

### [LOW] L-05 - Chấm công tin toạ độ do client gửi
- File: `modules/hrm/services/attendance_service.py:34-69`. `lat/lng/accuracy` tự báo (mock location); chấp nhận theo thiết kế offline Haversine. Chế độ `FLAG` mặc định chỉ gắn cờ. Khuyến nghị: gắn cờ độ chính xác bất thường, kết hợp IP văn phòng/Wi-Fi.

### [LOW] L-06 - Ngưỡng duyệt 5.000.000 có thể bị chia nhỏ
- File: `treasury/services/payments_service.py:144-158` (dưới ngưỡng chi ngay khi `submit`, không có duyệt), `purchase/services/request_service.py:40-55`. Một người lập nhiều phiếu dưới ngưỡng cho cùng người nhận/ngày không bị cộng dồn. Khuyến nghị: tổng hợp theo người nhận/ngày hoặc người lập/ngày.

### [LOW] L-07 - `voucher_decide` luôn cấp vai trò "Approver"
- File: `payments_service.py:165-166`: `roles = get_roles | {"Approver"}` làm kiểm vai trò trong domain vô nghĩa; quyền duy nhất là `check(M,"approve", record)`. An toàn hiện tại nhưng dễ gãy nếu domain bổ sung kiểm vai trò khác. Khuyến nghị: bỏ vai trò giả, hoặc ghi rõ trong domain.

### [LOW] L-08 - FE gating quản trị lệch với server
- File: `frontend/src/routes.ts` (`/vita/admin/*` dùng `requires: 'lock_unlock'`) và `core/apps.ts:101-102`; server dùng `require_admin()` (System Manager). Người có `lock_unlock` thấy menu quản trị nhưng mọi gọi API trả 403; ngược lại System Manager không có `lock_unlock` không thấy menu. Không phải lỗ hổng (server là chân lý) nhưng gây nhầm lẫn.

### [INFO]
- I-01 `bootstrap` trả `{guest:true}` cho khách, `health` chỉ trả `status` cho khách: đúng.
- I-02 Không tìm thấy webhook Vietinvoice inbound (module einvoice chỉ gọi ra); phần "vietinvoice HMAC verify" không áp dụng. Adapter ra dùng `validate_base_url` (https, cấm userinfo).
- I-03 `vita_retail_otp_echo` trả `dev_code` trong response nếu bật conf: bảo đảm không bật ở production.
- I-04 `book_list`/`_load_book` tải toàn bộ dòng sổ cho từng sổ (O(N)); `bank_webhook`/`import_commit` nạp mọi khoá: hiệu năng xấu khi dữ liệu lớn, nhân thêm bề mặt DoS ở M-05.
- I-05 `create_exception` không xác minh `reference_name` tồn tại và người đề nghị có quyền với chứng từ đó; `exception_status` cho module khác hỏi "đã duyệt ngoại lệ chưa" nên cần đảm bảo bên tiêu thụ kiểm cả người tạo.
- I-06 Quản trị ma trận không có kiểm soát hai người (một System Manager tự cấp quyền cho vị trí của mình); đã có audit Comment trên Designation.

## Ghi chú giới hạn

- Không chạy `verify_all`/test tích hợp (CI chạy). Các mục H-01 (khoá trùng liên sổ) và M-12 (hành vi GET của Frappe) nên có test tái hiện ở CI trước khi sửa.
- Chưa đọc đầy đủ: hrm_comp (lương), crm (lead/customer ops), tender_kanban, collab knowledge/events, marketing_service; nhóm này có cùng mẫu `check(M, action)` không Record ở một số hàm (xem danh sách file không dùng scope: `accounting_reports/report_service.py`, `collab/knowledge_service.py`, `hrm_comp/announcement_service.py`, `omnichannel/marketing_service.py`, `tender_moq/calloff_service.py`) và nên được rà tiếp.

## Xử lý sau audit (2026-12-16)
Đã vá và có test: H-01, H-02, M-01, M-02, M-03, M-05, M-07, M-08, M-09, M-11, M-12 (24 endpoint ghi chỉ nhận POST).
Test mới: `test_treasury_audit_fixes` (24), `test_audit_medium_omni_einv_inv_retail` (21), `test_audit_m06_m13_locks` (9), `test_audit_m12_post_only`. Live E2E 103/103 sau vá (`reports/live_e2e_final2.log`).

Còn mở một phần (không đóng được bằng mã, xem DECISIONS_LOG D-009..D-012):
- **M-04** nhãn `reserved_for` vẫn là chuỗi tự do; đã chặn kho/chi nhánh và đặt trần 100 nhãn mở/người.
- **M-06** đã khoá hàng Employee + get-or-create dưới khoá; chưa có unique `(employee, year)` ở DB (rủi ro migrate dữ liệu cũ).
- **M-10** chưa có session token ký HMAC cho webchat; đã bắt buộc Origin + giới hạn hội thoại mới theo IP. Cần xác nhận proxy chỉ tin `X-Forwarded-For` từ nginx.
- **M-13** phía đọc/tính đã Decimal; cột DB và API ghi còn `float` (kiểu Float/Currency của Frappe).
- Vùng chưa đọc có cùng mẫu `check(M, action)` không record: hrm_comp, crm khách hàng, collab tri thức, omnichannel marketing, accounting_reports, tender_moq call-off.
- L-01..L-08 chưa xử lý.
