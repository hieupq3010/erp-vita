import type { DocConfig } from '../../core/docConfig'
import { formatVnd, needsApproval } from '../../core/money'

/** mod_purchase: yêu cầu mua hàng. Ngưỡng duyệt đến từ bootstrap (server), không hard-code. */
export const purchaseConfig: DocConfig = {
  module: 'mod_purchase',
  slug: 'purchase',
  peek: true,
  basePath: '/vita/purchase',
  title: 'Yêu cầu mua hàng',
  singular: 'yêu cầu mua hàng',
  doctype: 'Vita Purchase Request',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Purchase Request', emptyText: 'Chưa có yêu cầu mua hàng nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'title', label: 'Tiêu đề' },
    { key: 'supplier', label: 'Nhà cung cấp' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['Draft', 'Pending Approval', 'Approved', 'Rejected'],
  searchKeys: ['name', 'title', 'supplier'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'supplier', label: 'Nhà cung cấp' },
    { key: 'total', label: 'Tổng tiền', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'owner', label: 'Người tạo' },
    { key: 'creation', label: 'Ngày tạo', format: 'datetime' },
  ],
  lines: {
    mode: 'purchase',
    jsonField: 'lines_json',
    itemDoctype: 'Item',
    columns: [
      { key: 'item', label: 'Mặt hàng', kind: 'item', placeholder: 'Mã hàng' },
      { key: 'qty', label: 'Số lượng', kind: 'decimal' },
      { key: 'unit_price', label: 'Đơn giá (VND)', kind: 'decimal' },
      { key: 'discount', label: 'Chiết khấu (%)', kind: 'decimal', placeholder: '0' },
    ],
  },
  create: {
    method: 'endpoints.create_request',
    fields: [
      { key: 'title', label: 'Tiêu đề', type: 'text', required: true },
      { key: 'supplier', label: 'Nhà cung cấp', type: 'text', required: true },
    ],
    lines: {
      mode: 'purchase',
      jsonField: 'lines_json',
      itemDoctype: 'Item',
      columns: [
        { key: 'item', label: 'Mặt hàng', kind: 'item', placeholder: 'Mã hàng' },
        { key: 'qty', label: 'Số lượng', kind: 'decimal' },
        { key: 'unit_price', label: 'Đơn giá (VND)', kind: 'decimal' },
        { key: 'discount', label: 'Chiết khấu (%)', kind: 'decimal', placeholder: '0' },
      ],
    },
    buildArgs: (form, lines) => ({
      title: form['title'] ?? '',
      supplier: form['supplier'] ?? '',
      lines_json: JSON.stringify(lines.map((l) => ({ ...l, discount: l['discount'] || '0' }))),
    }),
  },
  actions: [
    { id: 'submit', label: 'Gửi duyệt', perm: 'submit', statuses: ['Draft'], tone: 'primary', method: 'endpoints.submit_request', successMessage: 'Đã gửi yêu cầu' },
    { id: 'reopen', label: 'Mở lại để sửa', perm: 'write', statuses: ['Rejected'], method: 'endpoints.reopen_request', successMessage: 'Đã mở lại về Nháp' },
  ],
  linkedApproval: true,
  notices: ({ doc, threshold }) => {
    const out: string[] = []
    const status = String(doc?.['status'] ?? 'Draft')
    if (status === 'Draft') {
      const total = doc?.['total']
      if (threshold === null) out.push('Ngưỡng phê duyệt do hệ thống quyết định khi gửi duyệt.')
      else if (typeof total === 'string' && needsApproval(total, threshold)) {
        out.push(`Tổng ${formatVnd(total)} đạt hoặc vượt ngưỡng ${formatVnd(threshold)}: bắt buộc qua phê duyệt khi gửi.`)
      } else out.push(`Tổng từ ${formatVnd(threshold)} trở lên phải qua phê duyệt (ngưỡng do server quy định); dưới ngưỡng được duyệt ngay.`)
    }
    if (status === 'Approved') out.push('Yêu cầu đã được duyệt, sẵn sàng lập đơn mua (PO).')
    return out
  },
}
