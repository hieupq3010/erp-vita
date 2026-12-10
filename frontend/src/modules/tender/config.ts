import type { DocConfig } from '../../core/docConfig'
import { formatCell } from '../../core/format'

const LINKS = [
  { to: '/vita/tender/dashboard', label: 'Tháp điều khiển', perm: 'read' },
  { to: '/vita/tender/contracts', label: 'Hợp đồng thầu', perm: 'read' },
  { to: '/vita/tender/call-offs', label: 'Đơn gọi hàng', perm: 'read' },
  { to: '/vita/tender/replenishment', label: 'Bổ sung hàng', perm: 'read' },
  { to: '/vita/tender/moq-pooling', label: 'Gom hàng MOQ', perm: 'read' },
  { to: '/vita/tender/fefo', label: 'Giữ hàng FEFO', perm: 'read' },
]
const linksExcept = (to: string): typeof LINKS => LINKS.filter((l) => l.to !== to)

/** Gói thầu (Vita Tender). Backend không có API tạo/sửa gói thầu: nhập trên Desk; FE chỉ đọc. */
export const tenderConfig: DocConfig = {
  module: 'mod_tender_moq',
  slug: 'tender',
  basePath: '/vita/tender',
  title: 'Gói thầu',
  singular: 'gói thầu',
  doctype: 'Vita Tender',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Tender', emptyText: 'Chưa có gói thầu nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'tender_name', label: 'Tên gói thầu' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'won_qty', label: 'SL trúng thầu', format: 'number' },
    { key: 'called_qty', label: 'Đã gọi', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['Open', 'Closed'],
  searchKeys: ['name', 'tender_name', 'customer'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'customer', label: 'Khách hàng' },
    { key: 'won_qty', label: 'SL trúng thầu', format: 'number' },
    { key: 'amended_delta', label: 'Điều chỉnh theo phụ lục', format: 'number' },
    { key: 'tolerance_percent', label: 'Dung sai (%)', format: 'number' },
    { key: 'called_qty', label: 'Đã gọi hàng', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  lines: null,
  create: null,
  titleKey: 'tender_name',
  actions: [],
  linkedApproval: false,
  notices: ({ doc }) => {
    if (!doc) return []
    const eff = Number(doc['won_qty'] ?? 0) + Number(doc['amended_delta'] ?? 0)
    const max = (eff * (100 + Number(doc['tolerance_percent'] ?? 0))) / 100
    return [`Số lượng hiệu lực ${formatCell(eff, 'number')}; tối đa được gọi ${formatCell(max, 'number')} (đã gồm dung sai). Vượt mức này đơn gọi hàng bị từ chối.`]
  },
  extraLinks: LINKS,
}

/** Đơn gọi hàng theo gói thầu; vượt hạn mức trả ERR_TENDER_QUOTA_EXCEEDED (409). */
export const callOffConfig: DocConfig = {
  module: 'mod_tender_moq',
  slug: 'tender-call-offs',
  basePath: '/vita/tender/call-offs',
  title: 'Đơn gọi hàng',
  singular: 'đơn gọi hàng',
  doctype: 'Vita Tender Call Off',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Tender Call Off', emptyText: 'Chưa có đơn gọi hàng nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'tender', label: 'Gói thầu' },
    { key: 'qty', label: 'Số lượng', format: 'number' },
    { key: 'delivery_date', label: 'Ngày giao', format: 'date' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['Open', 'Closed', 'Cancelled'],
  searchKeys: ['name', 'tender'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'tender', label: 'Gói thầu' },
    { key: 'qty', label: 'Số lượng', format: 'number' },
    { key: 'delivery_date', label: 'Ngày giao', format: 'date' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  lines: null,
  titleKey: 'name',
  create: {
    method: 'tender_moq.create_call_off',
    fields: [
      { key: 'tender', label: 'Gói thầu', type: 'select', required: true, optionsFrom: { doctype: 'Vita Tender', value: 'name', label: 'tender_name' } },
      { key: 'qty', label: 'Số lượng', type: 'decimal', required: true },
      { key: 'delivery_date', label: 'Ngày giao', type: 'date', required: true },
    ],
    lines: null,
    validate: (f) => {
      const e: Record<string, string> = {}
      if (!f['tender']) e['tender'] = 'Chọn gói thầu'
      const q = Number(f['qty'] ?? '')
      if (!f['qty'] || !Number.isFinite(q) || q <= 0) e['qty'] = 'Số lượng phải lớn hơn 0'
      if (!f['delivery_date']) e['delivery_date'] = 'Chọn ngày giao'
      return e
    },
    buildArgs: (f) => ({ tender: f['tender'] ?? '', qty: f['qty'] ?? '', delivery_date: f['delivery_date'] ?? '' }),
    simulate: {
      method: 'tender_moq.simulate_call_off',
      buildArgs: (f) => ({ tender: f['tender'] ?? '', qty: f['qty'] ?? '' }),
      format: (r) => [
        `Số lượng hiệu lực: ${formatCell(r['effective_won_qty'], 'number')}`,
        `Tối đa được gọi: ${formatCell(r['max_allowed_qty'], 'number')}${r['uses_tolerance'] === true ? ' (đang dùng dung sai)' : ''}`,
        `Tổng đã gọi sau đơn này: ${formatCell(r['total_after'], 'number')}`,
      ],
    },
  },
  actions: [
    { id: 'cancel', label: 'Huỷ đơn gọi hàng', perm: 'cancel', statuses: ['Open'], tone: 'danger', method: 'tender_moq.cancel_call_off', confirm: 'Huỷ đơn gọi hàng và trả lại số lượng vào hạn mức gói thầu?', successMessage: 'Đã huỷ đơn gọi hàng' },
  ],
  linkedApproval: false,
  extraLinks: linksExcept('/vita/tender/call-offs'),
}

/** Rổ mua chung (Vita Purchase Pool): danh sách. Chi tiết chuyển sang màn Gom hàng MOQ. */
export const poolConfig: DocConfig = {
  module: 'mod_tender_moq',
  slug: 'tender-pools',
  basePath: '/vita/tender/pools',
  title: 'Rổ mua chung',
  singular: 'rổ mua chung',
  doctype: 'Vita Purchase Pool',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Purchase Pool', emptyText: 'Chưa có rổ mua chung nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'pool_type', label: 'Loại rổ', labels: { INTERNAL: 'Nội bộ', CO_PURCHASE: 'Mua chung với đối tác' } },
    { key: 'importer_entity_name', label: 'Pháp nhân nhập khẩu' },
    { key: 'moq_qty', label: 'MOQ (SL)', format: 'number' },
    { key: 'mov_amount', label: 'MOV (VND)', format: 'money' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['OPEN_POOL', 'LOCKED'],
  searchKeys: ['name', 'importer_entity_name'],
  fields: [],
  lines: null,
  create: null,
  actions: [],
  linkedApproval: false,
  derive: (row) => ({ status: row['locked'] === 1 || row['locked'] === true || row['locked'] === '1' ? 'LOCKED' : 'OPEN_POOL' }),
  extraLinks: LINKS,
}
