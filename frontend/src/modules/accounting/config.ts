import type { DocConfig, LinesConfig } from '../../core/docConfig'
import { formatVnd } from '../../core/money'

const LINES: LinesConfig = {
  mode: 'sales',
  jsonField: 'lines_json',
  itemDoctype: 'Item',
  columns: [
    { key: 'item', label: 'Mặt hàng', kind: 'item', placeholder: 'Mã hàng' },
    { key: 'qty', label: 'Số lượng', kind: 'decimal' },
    { key: 'unit_price', label: 'Đơn giá (VND)', kind: 'decimal' },
    { key: 'discount', label: 'Chiết khấu (%)', kind: 'decimal', placeholder: '0' },
    { key: 'tax_rate', label: 'Thuế (%)', kind: 'decimal', placeholder: '0' },
  ],
  // Backend lưu discount_percent / tax_percent (invoice_service.parse_lines).
  fromServer: (r) => ({ ...r, discount: r['discount_percent'] ?? r['discount'] ?? '', tax_rate: r['tax_percent'] ?? r['tax_rate'] ?? '' }),
}

/** Dòng gửi lên server theo khoá của invoice_service.parse_lines. */
function serverLines(lines: readonly Record<string, string>[]): string {
  return JSON.stringify(lines.map((l) => ({ item: l['item'] ?? '', qty: l['qty'] ?? '', unit_price: l['unit_price'] ?? '', discount_percent: l['discount'] || '0', tax_percent: l['tax_rate'] || '0' })))
}

/** mod_accounting: hoá đơn nháp (tổng tách thuế theo từng dòng, làm tròn HALF_UP) và phân bổ thanh toán FIFO. */
export const accountingConfig: DocConfig = {
  module: 'mod_accounting',
  slug: 'accounting',
  basePath: '/vita/accounting',
  title: 'Hoá đơn nháp',
  singular: 'hoá đơn nháp',
  doctype: 'Vita Invoice Draft',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Invoice Draft', emptyText: 'Chưa có hoá đơn nháp nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'net', label: 'Tiền hàng', format: 'money' },
    { key: 'tax', label: 'Thuế', format: 'money' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'creation', label: 'Ngày tạo', format: 'date' },
  ],
  statusFilters: [],
  searchKeys: ['name', 'customer'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'net', label: 'Tiền hàng (chưa thuế)', format: 'money' },
    { key: 'tax', label: 'Thuế', format: 'money' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'tax_inclusive', label: 'Đơn giá đã gồm thuế', format: 'bool' },
    { key: 'owner', label: 'Người tạo' },
    { key: 'creation', label: 'Ngày tạo', format: 'datetime' },
  ],
  lines: LINES,
  create: {
    method: 'invoice.create_invoice_draft',
    fields: [{ key: 'customer', label: 'Khách hàng', type: 'text', required: true }],
    lines: LINES,
    taxInclusiveToggle: true,
    buildArgs: (form, lines, taxInclusive) => ({ customer: form['customer'] ?? '', lines_json: serverLines(lines), tax_inclusive: taxInclusive ? 1 : 0 }),
    simulate: {
      method: 'invoice.simulate_invoice',
      buildArgs: (_form, lines, taxInclusive) => ({ lines_json: serverLines(lines), tax_inclusive: taxInclusive ? 1 : 0 }),
      format: (r) => [`Tiền hàng: ${formatVnd(String(r['net'] ?? ''))}`, `Thuế: ${formatVnd(String(r['tax'] ?? ''))}`, `Tổng cộng: ${formatVnd(String(r['total'] ?? ''))}`],
    },
  },
  derive: () => ({ status: 'Draft' }),
  actions: [],
  linkedApproval: false,
  notices: () => ['Hoá đơn nháp chỉ lưu số liệu đã tính; chưa ghi sổ kế toán.'],
  extraLinks: [{ to: '/vita/accounting/payments', label: 'Phân bổ thanh toán', perm: 'read' }],
}
