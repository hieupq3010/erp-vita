import type { DocConfig, LinesConfig } from '../../core/docConfig'

const LINES: LinesConfig = {
  mode: 'sales',
  jsonField: 'lines_json',
  itemDoctype: 'Item',
  columns: [
    { key: 'item', label: 'Mặt hàng', kind: 'item', placeholder: 'Mã hàng' },
    { key: 'qty', label: 'Số lượng', kind: 'decimal' },
    { key: 'unit_price', label: 'Đơn giá (VND)', kind: 'decimal' },
    { key: 'tax_rate', label: 'Thuế (%)', kind: 'decimal', placeholder: '0' },
  ],
}

/** mod_sales: báo giá -> duyệt -> xác nhận đơn (giữ chỗ tồn) -> huỷ (giải phóng giữ chỗ). */
export const salesConfig: DocConfig = {
  module: 'mod_sales',
  slug: 'sales',
  peek: true,
  basePath: '/vita/sales',
  title: 'Báo giá và đơn bán',
  singular: 'báo giá',
  doctype: 'Vita Sales Quotation',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Sales Quotation', emptyText: 'Chưa có báo giá nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'creation', label: 'Ngày tạo', format: 'date' },
  ],
  statusFilters: ['Draft', 'Pending Approval', 'Approved', 'Confirmed', 'Cancelled', 'Rejected'],
  searchKeys: ['name', 'customer'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'owner', label: 'Người tạo' },
    { key: 'creation', label: 'Ngày tạo', format: 'datetime' },
  ],
  lines: LINES,
  create: {
    method: 'sales_api.create_quotation',
    fields: [{ key: 'customer', label: 'Khách hàng', type: 'text', required: true }],
    lines: LINES,
    taxInclusiveToggle: true,
    buildArgs: (form, lines, taxInclusive) => ({
      customer: form['customer'] ?? '',
      lines: JSON.stringify(lines.map((l) => ({ ...l, tax_rate: l['tax_rate'] || '0' }))),
      tax_inclusive: taxInclusive ? 1 : 0,
    }),
  },
  actions: [
    { id: 'submit', label: 'Gửi duyệt', perm: 'submit', statuses: ['Draft'], tone: 'primary', method: 'sales_api.submit_quotation', successMessage: 'Đã gửi duyệt báo giá' },
    { id: 'confirm', label: 'Xác nhận đơn bán', perm: 'submit', statuses: ['Approved'], tone: 'primary', method: 'sales_api.confirm_quotation', successMessage: 'Đã xác nhận đơn và giữ chỗ tồn kho' },
    {
      id: 'cancel',
      label: 'Huỷ',
      perm: 'cancel',
      statuses: ['Draft', 'Pending Approval', 'Approved', 'Confirmed'],
      tone: 'danger',
      method: 'sales_api.cancel_quotation',
      confirm: 'Huỷ chứng từ này sẽ giải phóng toàn bộ giữ chỗ tồn kho (RESERVED chuyển thành RELEASED) và trả lại tồn khả dụng. Tiếp tục?',
      successMessage: 'Đã huỷ và giải phóng giữ chỗ tồn kho',
    },
  ],
  linkedApproval: true,
  showStock: true,
  notices: ({ doc }) => {
    const status = String(doc?.['status'] ?? '')
    if (status === 'Approved') return ['Xác nhận đơn bán sẽ giữ chỗ tồn kho cho các dòng hàng.']
    if (status === 'Confirmed') return ['Đơn đang giữ chỗ tồn kho. Huỷ sẽ giải phóng giữ chỗ và trả lại tồn khả dụng.']
    if (status === 'Cancelled') return ['Đã huỷ: giữ chỗ tồn kho đã được giải phóng.']
    return []
  },
}
