import type { DocConfig } from '../../core/docConfig'
import { lotStatus } from './lot'

/** mod_inventory: giữ chỗ tồn FEFO (RESERVED -> CONSUMED | RELEASED). Giải phóng gọi `reservation.release`. */
export const inventoryConfig: DocConfig = {
  module: 'mod_inventory',
  slug: 'inventory',
  basePath: '/vita/inventory',
  title: 'Giữ chỗ tồn kho',
  singular: 'giữ chỗ',
  doctype: 'Vita Stock Reservation',
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Vita Stock Reservation', emptyText: 'Chưa có giữ chỗ tồn kho nào.' }],
  columns: [
    { key: 'name', label: 'Mã' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'lot_id', label: 'Lô' },
    { key: 'qty', label: 'Số lượng', format: 'number' },
    { key: 'expiry_date', label: 'Hạn dùng', format: 'date' },
    { key: 'reserved_for', label: 'Giữ cho chứng từ' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
  ],
  statusFilters: ['RESERVED', 'CONSUMED', 'RELEASED'],
  searchKeys: ['name', 'item', 'lot_id', 'reserved_for'],
  fields: [
    { key: 'name', label: 'Mã' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'warehouse', label: 'Kho' },
    { key: 'lot_id', label: 'Lô' },
    { key: 'qty', label: 'Số lượng', format: 'number' },
    { key: 'expiry_date', label: 'Hạn dùng', format: 'date' },
    { key: 'reserved_for', label: 'Giữ cho chứng từ' },
    { key: 'status', label: 'Trạng thái', format: 'status' },
    { key: 'released_at', label: 'Giải phóng lúc', format: 'datetime' },
    { key: 'release_reason', label: 'Lý do giải phóng' },
    { key: 'owner', label: 'Người tạo' },
    { key: 'creation', label: 'Ngày tạo', format: 'datetime' },
  ],
  lines: null,
  create: null,
  titleKey: 'item',
  actions: [
    {
      id: 'release',
      label: 'Giải phóng giữ chỗ',
      perm: 'write',
      statuses: ['RESERVED'],
      tone: 'danger',
      method: 'reservation.release',
      args: (doc) => ({ reserved_for: String(doc['reserved_for'] ?? ''), reason: 'MANUAL' }),
      confirm: 'Giải phóng mọi giữ chỗ đang RESERVED của cùng chứng từ nguồn và trả 100% về tồn khả dụng. Giải phóng lại không có tác dụng thêm. Tiếp tục?',
      successMessage: 'Đã giải phóng giữ chỗ',
    },
  ],
  linkedApproval: false,
  notices: ({ doc }) => {
    const status = String(doc?.['status'] ?? '')
    if (status === 'RESERVED') return ['Đang giữ chỗ: số lượng này đã bị trừ khỏi tồn khả dụng.']
    if (status === 'RELEASED') return ['Đã giải phóng: tồn khả dụng đã được trả lại.']
    if (status === 'CONSUMED') return ['Hàng đã xuất kho: giữ chỗ không còn tính vào tồn khả dụng.']
    return []
  },
  extraLinks: [{ to: '/vita/inventory/batches', label: 'Lô và hạn dùng', perm: 'read' }],
}

/** Danh mục lô (Batch của ERPNext) kèm hạn dùng và hồ sơ CO/CQ do mod_tender_moq quản lý. */
export const batchConfig: DocConfig = {
  module: 'mod_inventory',
  slug: 'batches',
  basePath: '/vita/inventory/batches',
  title: 'Lô và hạn dùng',
  singular: 'lô',
  doctype: 'Batch',
  notes: false,
  sources: [{ id: 'all', label: 'Tất cả', doctype: 'Batch', emptyText: 'Chưa có lô nào.' }],
  columns: [
    { key: 'name', label: 'Mã lô' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'expiry_date', label: 'Hạn dùng', format: 'dateExpiry' },
    { key: 'custom_co_status', label: 'CO', format: 'cocq' },
    { key: 'custom_cq_status', label: 'CQ', format: 'cocq' },
    { key: 'custom_registration_number', label: 'Số đăng ký' },
    { key: 'status', label: 'Điều kiện xuất', format: 'status' },
  ],
  statusFilters: ['LOT_READY', 'LOT_NEAR_EXPIRY', 'LOT_NOT_READY', 'LOT_EXPIRED'],
  searchKeys: ['name', 'item', 'custom_registration_number'],
  fields: [
    { key: 'name', label: 'Mã lô' },
    { key: 'item', label: 'Mặt hàng' },
    { key: 'manufacturing_date', label: 'Ngày sản xuất', format: 'date' },
    { key: 'expiry_date', label: 'Hạn dùng', format: 'dateExpiry' },
    { key: 'custom_co_status', label: 'CO (xuất xứ)', format: 'cocq' },
    { key: 'custom_cq_status', label: 'CQ (chất lượng)', format: 'cocq' },
    { key: 'custom_registration_number', label: 'Số đăng ký' },
    { key: 'custom_compliance_ready', label: 'Đủ hồ sơ', format: 'bool' },
    { key: 'status', label: 'Điều kiện xuất', format: 'status' },
  ],
  lines: null,
  create: null,
  actions: [],
  linkedApproval: false,
  derive: (row) => ({ status: lotStatus(row, new Date()) }),
  notices: ({ doc }) => (doc?.['status'] === 'LOT_NOT_READY' ? ['Lô chưa đủ CO, CQ đã xác minh và số đăng ký: không được giữ chỗ cho thầu có yêu cầu hồ sơ đầy đủ.'] : []),
  extraLinks: [{ to: '/vita/inventory', label: 'Giữ chỗ tồn kho', perm: 'read' }],
}
