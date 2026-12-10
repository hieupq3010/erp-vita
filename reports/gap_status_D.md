# gap_status_D (Wave 3.2)

Môi trường kiểm chứng: dev-live thật (API 8010 + Vite 5210), Playwright `frontend/e2e/live-wave3-ui.spec.ts` (4 ca, 0 console.error, F5 giữ dữ liệu, RBAC, chụp 1440/768/390 vào `reports/live_visual_proof/`).

| ID | Trạng thái | Route / bằng chứng |
|---|---|---|
| Chính sách nội bộ: soạn (rich-text làm sạch), phiên bản v1/v2, chọn vị trí, phát hành, theo dõi đã đọc, nút "Đã đọc" | READY_FOR_LIVE_VERIFY | `/vita/hrm/policy-admin` (PolicyAdminView.vue, RichTextEditor.vue, PolicyBody.vue) + `/vita/hrm/pay` (nhân viên bấm Đã đọc). Domain `html_sanitize.py` (12 test) và bản phản chiếu `core/sanitizeHtml.ts` (13 test, fast-check). Ảnh `hrm_policy_{1440,768,390}.png` |
| Cấu hình quy tắc lương + khung Mô phỏng (Decimal, không ghi DB, `view_cost_margin`) | READY_FOR_LIVE_VERIFY | `/vita/hrm/pay-rules` (RuleConfigView.vue, SimulateFrame.vue, ruleForm.ts). API `comp_rule_versions`, `comp_simulate_employee` (domain `compensation.simulate_income`, `trace_rule`; 6 test). Ảnh `hrm_rules_{1440,768,390}.png` |
| Nhập sao kê / sổ quỹ (CSV/XLSX, ghép cột, Dry-Run OK/ERROR/DUPLICATE, ghi sổ bất biến số dư, idempotent) | READY_FOR_LIVE_VERIFY | `/vita/treasury/import` (ImportWizardView.vue) + `/vita/treasury` (CashbookView.vue). Domain `statement_import.py`, `xlsx_read.py` (40 test gồm Hypothesis). DocType `Vita Cash Import Batch`. Ảnh `treasury_import_{1440,768,390}.png` |
| Hóa đơn điện tử: lập, phát hành, điều chỉnh tăng/giảm/thông tin, thay thế (`original_invoice_id`), hủy (lý do + số biên bản), PDF/XML offline, nhật ký truyền nhận CQT | READY_FOR_LIVE_VERIFY | `/vita/einvoice` (EInvoiceView.vue + InvoiceForm.vue, drawer). Domain `document.py`, `adjustment.py`, `tax_transmission.py`, `render.py`, `lifecycle.py` (~28 test + Hypothesis). Provider mặc định `dryrun`, module mặc định TẮT. Ảnh `einvoice_lifecycle_{1440,768,390}.png` |

Giới hạn còn lại:
- Bậc `mix` của quy tắc TIERED không sửa được trên form (giữ nguyên từ bản cũ khi sửa; tạo mới chỉ dùng tỷ lệ theo bậc).
- PDF dry-run là PDF một trang chữ ASCII (bỏ dấu), có chữ "CHAY THU"; PDF chính thức phải do nhà cung cấp thật trả về.
- "KhoTien" được hiểu là sổ quỹ CASH.
- Test tích hợp Frappe `backend/apps/vita_erp/vita_erp/tests/test_wave3_ui_frappe.py` chỉ chạy ở CI (local không có bench).
