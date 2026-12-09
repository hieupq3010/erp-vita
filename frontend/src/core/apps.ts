/** Đăng ký ứng dụng (rail + AppSwitcher + sidebar ngữ cảnh). Hiển thị luôn lọc theo bootstrap: module bật hiệu lực và quyền. */
import { can, type Bootstrap, type ModuleId } from './access'
import type { IconName } from '../design-system/icons'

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
    items: [m('Ngày của tôi', '/vita/hrm/my-day', 'sun', 'mod_hrm'), m('Hồ sơ của tôi', '/vita/hrm/profile', 'people', 'mod_hrm'), m('Nghỉ phép & Quỹ phép', '/vita/hrm/leave', 'calendar', 'mod_hrm'), m('Đơn từ', '/vita/hrm/leave-requests', 'doc', 'mod_hrm'), m('Phiếu duyệt công tác', '/vita/hrm/requests', 'trip', 'mod_hrm')],
  },
  {
    title: 'Tổ chức',
    items: [m('Danh bạ nhân sự', '/vita/hrm/directory', 'people', 'mod_hrm'), m('Sơ đồ tổ chức', '/vita/hrm/org', 'org', 'mod_hrm'), m('Hợp đồng LĐ', '/vita/hrm/contracts', 'doc', 'mod_hrm'), m('Cấu hình chấm công', '/vita/hrm/attendance-config', 'clock', 'mod_hrm', 'manage_config')],
  },
  {
    title: 'Chấm công & lương',
    items: [m('Bảng công tháng', '/vita/hrm/timesheet', 'clock', 'mod_hrm_comp'), m('Lương & Chính sách', '/vita/hrm/pay', 'money', 'mod_hrm_comp')],
  },
]

export const APPS: readonly AppDef[] = [
  { id: 'home', label: 'Tổng quan', desc: 'Trang chủ', category: 'Nền tảng', icon: 'home', color: '--theme-1-primary', home: '/vita/home', prefixes: ['/vita/home'], menu: [{ title: 'Tổng quan', items: [m('Tổng quan', '/vita/home', 'home', 'mod_core')] }] },
  { id: 'hrm', label: 'Nhân sự', desc: 'Chấm công, phép, lương', category: 'Nhân sự', icon: 'people', color: '--theme-3-primary', home: '/vita/hrm/my-day', prefixes: ['/vita/hrm', '/vita/hrm-comp'], menu: HRM_MENU },
  {
    id: 'sales', label: 'Bán hàng', desc: 'Báo giá, CRM, kênh bán', category: 'Kinh doanh', icon: 'cart', color: '--theme-7-primary', home: '/vita/sales',
    prefixes: ['/vita/sales', '/vita/crm', '/vita/omnichannel', '/vita/portal'],
    menu: [
      { title: 'Bán hàng', items: [m('Báo giá và đơn bán', '/vita/sales', 'cart', 'mod_sales')] },
      { title: 'Khách hàng', items: [m('Deal (Kanban)', '/vita/crm', 'people', 'mod_crm'), m('Lead', '/vita/crm/leads', 'person', 'mod_crm'), m('Phễu bán hàng', '/vita/crm/funnel', 'chart', 'mod_crm'), m('Khách hàng', '/vita/crm/customers', 'org', 'mod_crm'), m('Liên hệ', '/vita/crm/contacts', 'people', 'mod_crm'), m('Khách hàng 360', '/vita/crm/customer360', 'person', 'mod_crm'), m('Thùng rác CRM', '/vita/crm/trash', 'close', 'mod_crm', 'delete'), m('Nhập lead', '/vita/crm/import', 'doc', 'mod_crm', 'create'), m('Hộp thư đa kênh', '/vita/omnichannel', 'chat', 'mod_omnichannel'), m('Cổng tri thức', '/vita/portal/kb', 'doc', 'mod_portal_miniapp'), m('Mini App', '/vita/portal/miniapp', 'apps', 'mod_portal_miniapp')] },
    ],
  },
  { id: 'purchase', label: 'Mua hàng', desc: 'Yêu cầu mua hàng', category: 'Kinh doanh', icon: 'tag', color: '--theme-6-primary', home: '/vita/purchase', prefixes: ['/vita/purchase'], menu: [{ title: 'Mua hàng', items: [m('Yêu cầu mua hàng', '/vita/purchase', 'tag', 'mod_purchase')] }] },
  { id: 'contracts', label: 'Hợp đồng', desc: 'Hợp đồng thương mại', category: 'Kinh doanh', icon: 'doc', color: '--theme-5-primary', home: '/vita/contracts', prefixes: ['/vita/contracts'], menu: [{ title: 'Hợp đồng', items: [m('Hợp đồng', '/vita/contracts', 'doc', 'mod_contracts')] }] },
  {
    id: 'inventory', label: 'Kho', desc: 'Tồn kho, lô/date, nhập xuất', category: 'Vận hành', icon: 'box', color: '--theme-4-primary', home: '/vita/inventory',
    prefixes: ['/vita/inventory', '/vita/inventory-ops'],
    menu: [
      { title: 'Tồn kho', items: [m('Giữ chỗ tồn kho', '/vita/inventory', 'box', 'mod_inventory'), m('Lô và hạn dùng', '/vita/inventory/batches', 'tag', 'mod_inventory')] },
      { title: 'Vận hành kho', items: [m('Nhập/xuất/điều chuyển', '/vita/inventory-ops', 'list', 'mod_inventory_ops'), m('Kiểm kê', '/vita/inventory-ops/stocktake', 'check', 'mod_inventory_ops'), m('Việc kho', '/vita/inventory-ops/jobs', 'list', 'mod_inventory_ops'), m('Xuất hàng', '/vita/inventory-ops/issue', 'list', 'mod_inventory_ops'), m('Nhận hàng', '/vita/inventory-ops/receipt', 'list', 'mod_inventory_ops'), m('Điều chuyển kho', '/vita/inventory-ops/transfer', 'list', 'mod_inventory_ops'), m('Soạn gộp', '/vita/inventory-ops/wave', 'list', 'mod_inventory_ops'), m('Chuyến tự giao', '/vita/inventory-ops/trips', 'list', 'mod_inventory_ops'), m('Tiền thủ kho', '/vita/inventory-ops/cash', 'list', 'mod_inventory_ops')] },
      { title: 'Cảnh báo và tồn', items: [m('Cảnh báo tồn kho', '/vita/inventory-ops/alerts', 'tag', 'mod_inventory_ops'), m('Tồn theo chủ hàng', '/vita/inventory-ops/stock', 'box', 'mod_inventory_ops')] },
    ],
  },
  {
    id: 'accounting', label: 'Kế toán', desc: 'Hóa đơn, sổ quỹ, báo cáo', category: 'Tài chính', icon: 'money', color: '--theme-8-primary', home: '/vita/accounting',
    prefixes: ['/vita/accounting', '/vita/accounting-reports', '/vita/treasury', '/vita/einvoice'],
    menu: [
      { title: 'Kế toán', items: [m('Hoá đơn nháp', '/vita/accounting', 'doc', 'mod_accounting'), m('Phân bổ thanh toán', '/vita/accounting/payments', 'money', 'mod_accounting'), m('Báo cáo kế toán', '/vita/accounting-reports', 'chart', 'mod_accounting_reports')] },
      { title: 'Quỹ & hóa đơn', items: [m('Sổ quỹ', '/vita/treasury', 'money', 'mod_treasury'), m('Ca quỹ kho', '/vita/treasury/shift', 'clock', 'mod_treasury'), m('Bàn giao tiền kho', '/vita/treasury/handover', 'money', 'mod_treasury'), m('Hóa đơn điện tử', '/vita/einvoice', 'doc', 'mod_einvoice')] },
    ],
  },
  {
    id: 'retail', label: 'Bán lẻ', desc: 'Bảng giá, khuyến mại', category: 'Kinh doanh', icon: 'tag', color: '--theme-2-primary', home: '/vita/retail', prefixes: ['/vita/retail'],
    menu: [{ title: 'Bán lẻ', items: [m('Bảng giá bán lẻ', '/vita/retail', 'tag', 'mod_retail'), m('Khuyến mại', '/vita/retail/promotions', 'tag', 'mod_retail'), m('Tính giá đơn hàng', '/vita/retail/pricing', 'money', 'mod_retail')] }],
  },
  {
    id: 'tender', label: 'Thầu & MOQ', desc: 'Gói thầu, rổ mua chung', category: 'Kinh doanh', icon: 'doc', color: '--theme-1-primary', home: '/vita/tender', prefixes: ['/vita/tender'],
    menu: [{ title: 'Thầu', items: [m('Tháp điều khiển', '/vita/tender/control-tower', 'doc', 'mod_tender_moq'), m('Gói thầu', '/vita/tender', 'doc', 'mod_tender_moq'), m('Rổ gom MOQ', '/vita/tender/baskets', 'box', 'mod_tender_moq'), m('Đơn gọi hàng', '/vita/tender/workspace', 'list', 'mod_tender_moq'), m('Nối kho Min/Max', '/vita/tender/minmax', 'box', 'mod_tender_moq'), m('Giữ hàng FEFO', '/vita/tender/fefo', 'box', 'mod_tender_moq'), m('Kanban gói thầu', '/vita/tender/kanban', 'list', 'mod_tender_kanban')] }],
  },
  {
    id: 'approvals', label: 'Phê duyệt', desc: 'Hàng đợi và ủy quyền', category: 'Nền tảng', icon: 'check', color: '--theme-3-primary', home: '/vita/approvals', prefixes: ['/vita/approvals'],
    menu: [{ title: 'Phê duyệt', items: [m('Phê duyệt', '/vita/approvals', 'check', 'mod_approvals'), m('Ủy quyền duyệt', '/vita/approvals/delegation', 'person', 'mod_approvals', 'create')] }],
  },
  {
    id: 'work', label: 'Công việc', desc: 'Dự án, chat, lịch', category: 'Công việc', icon: 'list', color: '--theme-5-primary', home: '/vita/projects', prefixes: ['/vita/projects', '/vita/chat', '/vita/meetings', '/vita/calendar', '/vita/ai'],
    menu: [{ title: 'Công việc', items: [m('Việc của tôi', '/vita/projects/my', 'check', 'mod_projects'), m('Việc lặp lại', '/vita/projects/recurring', 'calendar', 'mod_projects'), m('Dự án', '/vita/projects', 'list', 'mod_projects'), m('Danh mục dự án', '/vita/projects/portfolio', 'list', 'mod_projects'), m('Bảng việc', '/vita/projects/board', 'list', 'mod_projects'), m('Danh sách việc', '/vita/projects/list', 'list', 'mod_projects'), m('Chat', '/vita/chat', 'chat', 'mod_collab'), m('Cuộc họp', '/vita/meetings', 'people', 'mod_collab'), m('Lịch', '/vita/calendar', 'calendar', 'mod_collab'), m('Trợ lý AI', '/vita/ai', 'sun', 'mod_ai_copilot')] }],
  },
  {
    id: 'admin', label: 'Quản trị', desc: 'Module và phân quyền', category: 'Nền tảng', icon: 'shield', color: '--theme-8-sidebar', home: '/vita/admin/modules', prefixes: ['/vita/admin'],
    menu: [{ title: 'Quản trị', items: [m('Bật/Tắt module', '/vita/admin/modules', 'settings', 'mod_core', 'lock_unlock'), m('Phân quyền vị trí', '/vita/admin/rbac', 'lock', 'mod_core', 'lock_unlock'), m('Menu theo vị trí', '/vita/admin/menu', 'list', 'mod_core', 'lock_unlock')] }],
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
