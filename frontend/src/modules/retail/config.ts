import type { DocConfig } from '../../core/docConfig'
import { STACKING_LABELS, STACKING_NOTES, parseTiers, tierItems } from './promo'

const enabledStatus = (row: Readonly<Record<string, unknown>>): Record<string, unknown> => ({ status: row['enabled'] === 1 || row['enabled'] === true || row['enabled'] === '1' ? 'ENABLED' : 'DISABLED' })

const LINKS = [
  { to: '/vita/retail', label: 'Bảng giá', perm: 'read' },
  { to: '/vita/retail/promotions', label: 'Khuyến mại', perm: 'read' },
  { to: '/vita/retail/pricing', label: 'Tính giá đơn hàng', perm: 'read' },
]

const PRICE_MODE = { percent: 'Giảm theo %', fixed: 'Giá cố định' }
const APPLIES_TO = { all: 'Mọi khách', group: 'Nhóm khách hàng', segment: 'Phân khúc', customer: 'Khách hàng cụ thể' }

/** Bảng giá theo luật (Vita Price Rule). Backend chưa có API tạo/sửa: nhập trên Desk; FE chỉ đọc. */
export const priceRuleConfig: DocConfig = {
  module: 'mod_retail',
  slug: 'retail-rules',
  basePath: '/vita/retail',
  title: 'Bảng giá bán lẻ',
  singular: 'luật giá',
  doctype: 'Vita Price Rule',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Price Rule', emptyText: 'Chưa có luật giá nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'title', label: 'Tên luật' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'price_mode', label: 'Kiểu giá', labels: PRICE_MODE },
    { key: 'min_qty_thung', label: 'Từ (thùng)', format: 'number' },
    { key: 'priority', label: 'Ưu tiên', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['ENABLED', 'DISABLED'],
  searchKeys: ['name', 'title', 'item'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'price_mode', label: 'Kiểu giá', labels: PRICE_MODE },
    { key: 'price', label: 'Giá cố định', format: 'money' },
    { key: 'discount_percent', label: 'Giảm (%)', format: 'number' },
    { key: 'min_qty_thung', label: 'Số lượng tối thiểu (thùng)', format: 'number' },
    { key: 'applies_to', label: 'Áp dụng cho', labels: APPLIES_TO },
    { key: 'target', label: 'Đối tượng' },
    { key: 'priority', label: 'Ưu tiên (nhỏ trước)', format: 'number' },
    { key: 'valid_from', label: 'Từ ngày', format: 'date' },
    { key: 'valid_to', label: 'Đến ngày', format: 'date' },
    { key: 'allow_promotions', label: 'Cho phép khuyến mại', format: 'bool' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  lines: null,
  create: null,
  actions: [],
  linkedApproval: false,
  derive: enabledStatus,
  extraLinks: LINKS.filter((l) => l.to !== '/vita/retail'),
}

/** Khuyến mại phần trăm chồng nhau và bậc tích luỹ theo "Túi". */
export const promotionConfig: DocConfig = {
  module: 'mod_retail',
  slug: 'retail-promotions',
  basePath: '/vita/retail/promotions',
  title: 'Khuyến mại',
  singular: 'khuyến mại',
  doctype: 'Vita Promotion',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Promotion', emptyText: 'Chưa có khuyến mại nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'title', label: 'Tên khuyến mại' },
    { key: 'percent', label: 'Giảm (%)', format: 'number' },
    { key: 'stacking_mode', label: 'Cách chồng', labels: STACKING_LABELS },
    { key: 'priority', label: 'Ưu tiên', format: 'number' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['ENABLED', 'DISABLED'],
  searchKeys: ['name', 'title'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'percent', label: 'Giảm (%)', format: 'number' },
    { key: 'stacking_mode', label: 'Cách chồng khuyến mại', labels: STACKING_LABELS },
    { key: 'priority', label: 'Ưu tiên (nhỏ trước)', format: 'number' },
    { key: 'max_discount_cap', label: 'Trần giảm giá (%)', format: 'number' },
    { key: 'valid_from', label: 'Từ ngày', format: 'date' },
    { key: 'valid_to', label: 'Đến ngày', format: 'date' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  lines: null,
  create: null,
  titleKey: 'title',
  actions: [],
  linkedApproval: false,
  derive: enabledStatus,
  tables: [
    {
      id: 'tiers',
      label: 'Bậc tích luỹ (Túi)',
      columns: [
        { key: 'name', label: 'Bậc' },
        { key: 'min_bags', label: 'Từ (Túi, tính cả mốc)', format: 'number' },
      ],
      rows: (doc) => parseTiers(doc['accumulation_tiers_json']).map((t) => ({ ...t })),
      emptyText: 'Khuyến mại này không có bậc tích luỹ.',
    },
  ],
  notices: ({ doc }) => {
    const out: string[] = []
    const note = STACKING_NOTES[String(doc?.['stacking_mode'] ?? '')]
    if (note !== undefined) out.push(note)
    const items = tierItems(doc?.['accumulation_tiers_json'])
    if (items !== null) out.push(`Tích luỹ chỉ tính cho SKU: ${items.join(', ')}.`)
    return out
  },
  extraLinks: LINKS.filter((l) => l.to !== '/vita/retail/promotions'),
}
