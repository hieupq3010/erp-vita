/** Đăng ký ứng dụng (rail + AppSwitcher + sidebar ngữ cảnh). Hiển thị luôn lọc theo bootstrap: module bật hiệu lực và quyền. */
import { can, type Bootstrap, type ModuleId } from './access'
import type { IconName } from '../design-system/iconRegistry'

interface MenuItem {
  readonly label: string
  readonly route: string
  readonly icon: IconName
  readonly module: ModuleId
  readonly requires?: string
}

interface MenuGroup {
  readonly title: string
  readonly items: readonly MenuItem[]
}

interface AppDef {
  readonly id: string
  readonly label: string
  readonly desc: string
  readonly category: string
  readonly icon: IconName
  /** Biến token màu biểu tượng trong AppSwitcher. */
  readonly color: string
  /** Module quyết định app có hiện hay không (đủ một mục menu thấy được là hiện). */
  readonly home: string
  readonly prefixes: readonly string[]
  readonly menu: readonly MenuGroup[]
}

const m = (label: string, route: string, icon: IconName, module: ModuleId, requires?: string): MenuItem =>
  requires === undefined ? { label, route, icon, module } : { label, route, icon, module, requires }

const HRM_MENU: readonly MenuGroup[] = [
  {
    title: 'Cá nhân',
    items: [m('Ngày của tôi', '/vita/hrm/my-day', 'sun', 'mod_hrm'), m('Chấm công của tôi', '/vita/hrm/my-timesheet', 'calendarCheck', 'mod_hrm_comp'), m('Hồ sơ của tôi', '/vita/hrm/profile', 'person', 'mod_hrm'), m('Nghỉ phép & Quỹ phép', '/vita/hrm/leave', 'calendar', 'mod_hrm'), m('Đơn từ', '/vita/hrm/leave-requests', 'doc', 'mod_hrm'), m('Phiếu duyệt công tác', '/vita/hrm/requests', 'trip', 'mod_hrm'), m('Thông báo nội bộ', '/vita/hrm/announcements', 'bell', 'mod_hrm_comp')],
  },
  {
    title: 'Tổ chức',
    items: [m('Danh bạ nhân sự', '/vita/hrm/directory', 'people', 'mod_hrm'), m('Sơ đồ tổ chức', '/vita/hrm/org', 'org', 'mod_hrm'), m('Hợp đồng LĐ', '/vita/hrm/contracts', 'contract', 'mod_hrm'), m('Cấu hình chấm công', '/vita/hrm/attendance-config', 'pin', 'mod_hrm', 'manage_config')],
  },
  {
    title: 'Chấm công & lương',
    items: [m('Bảng công tháng', '/vita/hrm/timesheet', 'calendarCheck', 'mod_hrm_comp'), m('Lương & Chính sách', '/vita/hrm/pay', 'coins', 'mod_hrm_comp'), m('Soạn chính sách', '/vita/hrm/policy-admin', 'doc', 'mod_hrm_comp', 'create'), m('Quy tắc lương', '/vita/hrm/pay-rules', 'calculator', 'mod_hrm_comp', 'view_cost_margin')],
  },
]

/**
 * Thứ tự = thứ tự trên rail (cùng `category` đứng liền nhau, rail kẻ vạch giữa các nhóm).
 * Màu `color` là biến token theme của base (không dùng tím), chọn bản `-strong` khi nền sáng cần chữ trắng đủ tương phản.
 */
export const APPS: readonly AppDef[] = [
  { id: 'home', label: 'Tổng quan', desc: 'Trang chủ', category: 'Nền tảng', icon: 'home', color: '--theme-1-primary', home: '/vita/home', prefixes: ['/vita/home'], menu: [{ title: 'Tổng quan', items: [m('Tổng quan', '/vita/home', 'home', 'mod_core')] }] },
  {
    id: 'approvals', label: 'Phê duyệt', desc: 'Hàng đợi và ủy quyền', category: 'Nền tảng', icon: 'clipboardCheck', color: '--theme-3-primary-strong', home: '/vita/approvals', prefixes: ['/vita/approvals'],
    menu: [{ title: 'Phê duyệt', items: [m('Phê duyệt', '/vita/approvals', 'clipboardCheck', 'mod_approvals'), m('Duyệt ngoại lệ', '/vita/approvals/exceptions', 'alert', 'mod_approvals'), m('Ủy quyền duyệt', '/vita/approvals/delegation', 'userCheck', 'mod_approvals', 'create')] }],
  },
  {
    id: 'sales', label: 'Bán hàng', desc: 'Báo giá, CRM, kênh bán', category: 'Kinh doanh', icon: 'cart', color: '--theme-7-primary-strong', home: '/vita/sales',
    prefixes: ['/vita/sales', '/vita/crm', '/vita/omnichannel', '/vita/portal'],
    menu: [
      { title: 'Bán hàng', items: [m('Báo giá và đơn bán', '/vita/sales', 'cart', 'mod_sales')] },
      { title: 'Khách hàng', items: [m('Deal (Kanban)', '/vita/crm', 'kanban', 'mod_crm'), m('Lead', '/vita/crm/leads', 'userPlus', 'mod_crm'), m('Phễu bán hàng', '/vita/crm/funnel', 'funnel', 'mod_crm'), m('Khách hàng', '/vita/crm/customers', 'building', 'mod_crm'), m('Liên hệ', '/vita/crm/contacts', 'people', 'mod_crm'), m('Khách hàng 360', '/vita/crm/customer360', 'person', 'mod_crm'), m('Phiếu kỹ thuật', '/vita/crm/tickets', 'tools', 'mod_crm'), m('Thùng rác CRM', '/vita/crm/trash', 'remove', 'mod_crm', 'delete'), m('Nhập lead', '/vita/crm/import', 'upload', 'mod_crm', 'create'), m('Hộp thư đa kênh', '/vita/omnichannel', 'inbox', 'mod_omnichannel'), m('Kênh và quảng cáo', '/vita/omnichannel/marketing', 'chart', 'mod_omnichannel'),m('Cổng tri thức', '/vita/portal/kb', 'book', 'mod_portal_miniapp'), m('Mini App', '/vita/portal/miniapp', 'smartphone', 'mod_portal_miniapp')] },
    ],
  },
  { id: 'purchase', label: 'Mua hàng', desc: 'Yêu cầu mua hàng', category: 'Kinh doanh', icon: 'purchase', color: '--theme-6-primary-strong', home: '/vita/purchase', prefixes: ['/vita/purchase'], menu: [{ title: 'Mua hàng', items: [m('Yêu cầu mua hàng', '/vita/purchase', 'purchase', 'mod_purchase')] }] },
  { id: 'contracts', label: 'Hợp đồng', desc: 'Hợp đồng thương mại', category: 'Kinh doanh', icon: 'contract', color: '--theme-1-primary-strong', home: '/vita/contracts', prefixes: ['/vita/contracts'], menu: [{ title: 'Hợp đồng', items: [m('Hợp đồng', '/vita/contracts', 'contract', 'mod_contracts')] }] },
  {
    id: 'retail', label: 'Bán lẻ', desc: 'Đơn bán lẻ, CTV, voucher, khuyến mại, bảng giá', category: 'Kinh doanh', icon: 'store', color: '--theme-9-primary-strong', home: '/vita/retail', prefixes: ['/vita/retail'],
    menu: [{ title: 'Bán lẻ', items: [m('Đơn bán lẻ', '/vita/retail/orders', 'cart', 'mod_retail'), m('Cộng tác viên', '/vita/retail/partners', 'people', 'mod_retail'), m('Voucher, thẻ quà tặng', '/vita/retail/vouchers', 'receipt', 'mod_retail'), m('Gói định kỳ', '/vita/retail/subscriptions', 'repeat', 'mod_retail'), m('Sản phẩm, giá niêm yết', '/vita/retail/products', 'tag', 'mod_retail'), m('Bảng giá bán lẻ', '/vita/retail', 'tag', 'mod_retail'), m('Khuyến mại', '/vita/retail/promotions', 'percent', 'mod_retail'), m('Tính giá đơn hàng', '/vita/retail/pricing', 'calculator', 'mod_retail')] }],
  },
  {
    id: 'tender', label: 'Thầu & MOQ', desc: 'Gói thầu, rổ mua chung', category: 'Kinh doanh', icon: 'gavel', color: '--theme-8-primary-strong', home: '/vita/tender/dashboard', prefixes: ['/vita/tender'],
    menu: [{ title: 'Thầu', items: [m('Tháp điều khiển', '/vita/tender/dashboard', 'radar', 'mod_tender_moq'), m('Hợp đồng thầu', '/vita/tender/contracts', 'gavel', 'mod_tender_moq'), m('Đơn gọi hàng', '/vita/tender/call-offs', 'clipboardList', 'mod_tender_moq'), m('Bổ sung hàng', '/vita/tender/replenishment', 'scale', 'mod_tender_moq'), m('Gom hàng MOQ', '/vita/tender/moq-pooling', 'boxes', 'mod_tender_moq'), m('Giữ hàng FEFO', '/vita/tender/fefo', 'hourglass', 'mod_tender_moq'), m('Kanban gói thầu', '/vita/tender/kanban', 'kanban', 'mod_tender_kanban')] }],
  },
  {
    id: 'inventory', label: 'Kho', desc: 'Tồn kho, lô/date, nhập xuất', category: 'Vận hành', icon: 'box', color: '--theme-4-primary-strong', home: '/vita/inventory',
    prefixes: ['/vita/inventory', '/vita/inventory-ops'],
    menu: [
      { title: 'Tồn kho', items: [m('Giữ chỗ tồn kho', '/vita/inventory', 'box', 'mod_inventory'), m('Lô và hạn dùng', '/vita/inventory/batches', 'layers', 'mod_inventory')] },
      { title: 'Vận hành kho', items: [m('Nhập/xuất/điều chuyển', '/vita/inventory-ops', 'warehouse', 'mod_inventory_ops'), m('Kiểm kê', '/vita/inventory-ops/stocktake', 'scan', 'mod_inventory_ops'), m('Việc kho', '/vita/inventory-ops/jobs', 'tasks', 'mod_inventory_ops'), m('Xuất hàng', '/vita/inventory-ops/issue', 'outbound', 'mod_inventory_ops'), m('Nhận hàng', '/vita/inventory-ops/receipt', 'inbound', 'mod_inventory_ops'), m('Điều chuyển kho', '/vita/inventory-ops/transfer', 'transfer', 'mod_inventory_ops'), m('Soạn gộp', '/vita/inventory-ops/wave', 'route', 'mod_inventory_ops'), m('Chuyến tự giao', '/vita/inventory-ops/trips', 'truck', 'mod_inventory_ops'), m('Tiền thủ kho', '/vita/inventory-ops/cash', 'banknote', 'mod_inventory_ops')] },
      { title: 'Cảnh báo và tồn', items: [m('Cảnh báo tồn kho', '/vita/inventory-ops/alerts', 'alert', 'mod_inventory_ops'), m('Tồn theo chủ hàng', '/vita/inventory-ops/stock', 'boxes', 'mod_inventory_ops')] },
    ],
  },
  {
    id: 'accounting', label: 'Kế toán', desc: 'Hóa đơn, sổ quỹ, báo cáo', category: 'Tài chính', icon: 'money', color: '--theme-3-primary', home: '/vita/accounting',
    prefixes: ['/vita/accounting', '/vita/accounting-reports', '/vita/treasury', '/vita/einvoice'],
    menu: [
      { title: 'Kế toán', items: [m('Hoá đơn nháp', '/vita/accounting', 'doc', 'mod_accounting'), m('Phân bổ thanh toán', '/vita/accounting/payments', 'card', 'mod_accounting'), m('Báo cáo kế toán', '/vita/accounting-reports', 'chart', 'mod_accounting_reports')] },
      { title: 'Quỹ & hóa đơn', items: [m('Sổ quỹ', '/vita/treasury', 'landmark', 'mod_treasury'), m('Phiếu chi', '/vita/treasury/vouchers', 'banknote', 'mod_treasury'), m('Đối chiếu phiếu thu', '/vita/treasury/receipts', 'fileCheck', 'mod_treasury'), m('Nhập sao kê', '/vita/treasury/import', 'fileUp', 'mod_treasury', 'create'), m('Ca quỹ kho', '/vita/treasury/shift', 'clock', 'mod_treasury'), m('Bàn giao tiền kho', '/vita/treasury/handover', 'handCoins', 'mod_treasury'), m('Hóa đơn điện tử', '/vita/einvoice', 'receipt', 'mod_einvoice')] },
    ],
  },
  { id: 'hrm', label: 'Nhân sự', desc: 'Chấm công, phép, lương', category: 'Nhân sự', icon: 'people', color: '--theme-4-primary', home: '/vita/hrm/my-day', prefixes: ['/vita/hrm', '/vita/hrm-comp'], menu: HRM_MENU },
  {
    id: 'work', label: 'Công việc', desc: 'Dự án, chat, lịch', category: 'Công việc', icon: 'projects', color: '--theme-7-primary', home: '/vita/projects', prefixes: ['/vita/projects', '/vita/chat', '/vita/meetings', '/vita/calendar', '/vita/knowledge', '/vita/ai'],
    menu: [{ title: 'Công việc', items: [m('Việc của tôi', '/vita/projects/my', 'tasks', 'mod_projects'), m('Việc lặp lại', '/vita/projects/recurring', 'repeat', 'mod_projects'), m('Dự án', '/vita/projects', 'projects', 'mod_projects'), m('Danh mục dự án', '/vita/projects/portfolio', 'layers', 'mod_projects'), m('Bảng việc', '/vita/projects/board', 'kanban', 'mod_projects'), m('Danh sách việc', '/vita/projects/list', 'list', 'mod_projects'), m('Chat', '/vita/chat', 'chat', 'mod_collab'), m('Cuộc họp', '/vita/meetings', 'video', 'mod_collab'), m('Lịch', '/vita/calendar', 'calendarDays', 'mod_collab'), m('Tri thức nội bộ', '/vita/knowledge', 'book', 'mod_collab'),m('Trợ lý AI', '/vita/ai', 'sparkles', 'mod_ai_copilot')] }],
  },
  {
    id: 'admin', label: 'Quản trị', desc: 'Module và phân quyền', category: 'Nền tảng', icon: 'shield', color: '--color-text-secondary', home: '/vita/admin/modules', prefixes: ['/vita/admin'],
    menu: [{ title: 'Quản trị', items: [m('Bật/Tắt module', '/vita/admin/modules', 'settings', 'mod_core', 'lock_unlock'), m('Phân quyền vị trí', '/vita/admin/rbac', 'key', 'mod_core', 'lock_unlock'), m('Menu theo vị trí', '/vita/admin/menu', 'panel', 'mod_core', 'lock_unlock'), m('Tích hợp ngoài', '/vita/admin/integrations', 'link', 'mod_core', 'lock_unlock')] }],
  },
]

export interface MenuConfigItem {
  readonly route: string
  readonly hidden: boolean
}

/**
 * Áp cấu hình menu theo Vị trí lên các mục ĐÃ có quyền: ẩn mục `hidden`, xếp theo thứ tự cấu hình, mục
 * chưa cấu hình giữ nguyên chỗ ở cuối nhóm. Chỉ giao với menu sẵn có nên không thể thêm mục lạ.
 */
export function applyMenuConfig(groups: MenuGroup[], config: readonly MenuConfigItem[]): MenuGroup[] {
  if (config.length === 0) return groups
  const order = new Map(config.map((c, i) => [c.route, i]))
  const hidden = new Set(config.filter((c) => c.hidden).map((c) => c.route))
  return groups
    .map((g) => ({
      title: g.title,
      items: g.items
        .map((it, idx) => ({ it, idx }))
        .filter(({ it }) => !hidden.has(it.route))
        .sort((a, b) => (order.get(a.it.route) ?? 1000 + a.idx) - (order.get(b.it.route) ?? 1000 + b.idx))
        .map(({ it }) => it),
    }))
    .filter((g) => g.items.length > 0)
}

export function visibleMenu(app: AppDef, b: Bootstrap, config: readonly MenuConfigItem[] = []): MenuGroup[] {
  return applyMenuConfig(
    app.menu
      .map((g) => ({ title: g.title, items: g.items.filter((i) => can(b, i.module, i.requires ?? 'read')) }))
      .filter((g) => g.items.length > 0),
    config,
  )
}

/** App hiện được: có ít nhất một mục menu thấy được. Trả về kèm đường vào mục đầu tiên được phép. */
export function visibleApps(b: Bootstrap | null): Array<AppDef & { entry: string }> {
  if (b === null) return []
  const out: Array<AppDef & { entry: string }> = []
  for (const a of APPS) {
    const first = visibleMenu(a, b)[0]?.items[0]
    if (first !== undefined) out.push({ ...a, entry: first.route })
  }
  return out
}

export function appForPath(path: string): AppDef | undefined {
  let best: AppDef | undefined
  let len = -1
  for (const a of APPS) for (const p of a.prefixes) if ((path === p || path.startsWith(`${p}/`)) && p.length > len) { best = a; len = p.length }
  return best
}
