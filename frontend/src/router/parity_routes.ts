/**
 * Gộp route + menu của 12 module parity. File này là điểm nối (composition root) cho router gốc.
 * Lọc theo module bật HIỆU LỰC (bootstrap do server tính) để route/menu ẩn ngay khi tắt.
 */
import type { RouteRecordRaw } from 'vue-router'
import { can, isModuleEnabled, type Bootstrap } from '../core/access'
import { accounting_reportsRoutes } from '../modules/accounting_reports/routes'
import { ai_copilotRoutes } from '../modules/ai_copilot/routes'
import { collabRoutes } from '../modules/collab/routes'
import { crmRoutes } from '../modules/crm/routes'
import { einvoiceRoutes } from '../modules/einvoice/routes'
import { hrm_compRoutes } from '../modules/hrm_comp/routes'
import { inventory_opsRoutes } from '../modules/inventory_ops/routes'
import { omnichannelRoutes } from '../modules/omnichannel/routes'
import { portal_miniappRoutes } from '../modules/portal_miniapp/routes'
import { projectsRoutes } from '../modules/projects/routes'
import { tender_kanbanRoutes } from '../modules/tender_kanban/routes'
import { treasuryRoutes } from '../modules/treasury/routes'
import { PARITY_CATEGORIES } from '../modules/admin/parity_settings'

export const PARITY_MODULE_IDS = [
  'mod_crm',
  'mod_omnichannel',
  'mod_portal_miniapp',
  'mod_treasury',
  'mod_einvoice',
  'mod_accounting_reports',
  'mod_inventory_ops',
  'mod_tender_kanban',
  'mod_hrm_comp',
  'mod_projects',
  'mod_collab',
  'mod_ai_copilot',
] as const
type ParityModuleId = (typeof PARITY_MODULE_IDS)[number]

export const parityRoutes: RouteRecordRaw[] = [
  ...crmRoutes,
  ...omnichannelRoutes,
  ...portal_miniappRoutes,
  ...treasuryRoutes,
  ...einvoiceRoutes,
  ...accounting_reportsRoutes,
  ...inventory_opsRoutes,
  ...tender_kanbanRoutes,
  ...hrm_compRoutes,
  ...projectsRoutes,
  ...collabRoutes,
  ...ai_copilotRoutes,
]

interface ParityNavItem {
  readonly id: string
  readonly label: string
  readonly module: ParityModuleId
  readonly route: string
  readonly category: (typeof PARITY_CATEGORIES)[number]
  readonly requires?: string
}

const [KD, TC, VH, NS] = PARITY_CATEGORIES

/** Mục menu theo 4 nhóm; mỗi mục trỏ tới một route có thật trong `parityRoutes`. */
export const PARITY_NAV: readonly ParityNavItem[] = [
  { id: 'crm', label: 'CRM', module: 'mod_crm', route: '/vita/crm', category: KD },
  { id: 'crm-leads', label: 'Lead', module: 'mod_crm', route: '/vita/crm/leads', category: KD },
  { id: 'crm-funnel', label: 'Phễu bán hàng', module: 'mod_crm', route: '/vita/crm/funnel', category: KD },
  { id: 'crm-customers', label: 'Khách hàng', module: 'mod_crm', route: '/vita/crm/customers', category: KD },
  { id: 'crm-contacts', label: 'Liên hệ', module: 'mod_crm', route: '/vita/crm/contacts', category: KD },
  { id: 'crm-trash', label: 'Thùng rác CRM', module: 'mod_crm', route: '/vita/crm/trash', category: KD, requires: 'delete' },
  { id: 'crm-import', label: 'Nhập lead', module: 'mod_crm', route: '/vita/crm/import', category: KD, requires: 'create' },
  { id: 'crm-360', label: 'Khách hàng 360', module: 'mod_crm', route: '/vita/crm/customer360', category: KD },
  { id: 'omnichannel', label: 'Hộp thư đa kênh', module: 'mod_omnichannel', route: '/vita/omnichannel', category: KD },
  { id: 'portal-kb', label: 'Cổng tri thức', module: 'mod_portal_miniapp', route: '/vita/portal/kb', category: KD },
  { id: 'portal-miniapp', label: 'Mini App', module: 'mod_portal_miniapp', route: '/vita/portal/miniapp', category: KD },
  { id: 'treasury', label: 'Sổ quỹ', module: 'mod_treasury', route: '/vita/treasury', category: TC },
  { id: 'treasury-shift', label: 'Ca quỹ kho', module: 'mod_treasury', route: '/vita/treasury/shift', category: TC },
  { id: 'treasury-handover', label: 'Bàn giao tiền kho', module: 'mod_treasury', route: '/vita/treasury/handover', category: TC },
  { id: 'einvoice', label: 'Hóa đơn điện tử', module: 'mod_einvoice', route: '/vita/einvoice', category: TC },
  { id: 'accounting-reports', label: 'Báo cáo kế toán', module: 'mod_accounting_reports', route: '/vita/accounting-reports', category: TC },
  { id: 'inventory-ops', label: 'Nhập/xuất/điều chuyển', module: 'mod_inventory_ops', route: '/vita/inventory-ops', category: VH },
  { id: 'inventory-ops-stocktake', label: 'Kiểm kê', module: 'mod_inventory_ops', route: '/vita/inventory-ops/stocktake', category: VH },
  { id: 'inventory-ops-jobs', label: 'Việc kho', module: 'mod_inventory_ops', route: '/vita/inventory-ops/jobs', category: VH },
  { id: 'tender-kanban', label: 'Kanban gói thầu', module: 'mod_tender_kanban', route: '/vita/tender/kanban', category: VH },
  { id: 'hrm-timesheet', label: 'Bảng công', module: 'mod_hrm_comp', route: '/vita/hrm-comp/timesheet', category: NS },
  { id: 'hrm-comp', label: 'Lương thưởng', module: 'mod_hrm_comp', route: '/vita/hrm-comp/comp', category: NS },
  { id: 'hrm-policy', label: 'Chính sách', module: 'mod_hrm_comp', route: '/vita/hrm-comp/policy', category: NS },
  { id: 'projects', label: 'Dự án', module: 'mod_projects', route: '/vita/projects', category: NS },
  { id: 'projects-list', label: 'Danh sách việc', module: 'mod_projects', route: '/vita/projects/list', category: NS },
  { id: 'chat', label: 'Chat', module: 'mod_collab', route: '/vita/chat', category: NS },
  { id: 'meetings', label: 'Cuộc họp', module: 'mod_collab', route: '/vita/meetings', category: NS },
  { id: 'calendar', label: 'Lịch', module: 'mod_collab', route: '/vita/calendar', category: NS },
  { id: 'ai', label: 'Trợ lý AI', module: 'mod_ai_copilot', route: '/vita/ai', category: NS },
]

function moduleOf(r: RouteRecordRaw): string | undefined {
  const m = r.meta?.['module']
  return typeof m === 'string' ? m : undefined
}

/** Giữ route có module bật hiệu lực (route không khai báo module thì giữ). */
export function filterParityRoutes(routes: readonly RouteRecordRaw[], b: Bootstrap | null): RouteRecordRaw[] {
  if (b === null) return []
  return routes.filter((r) => {
    const m = moduleOf(r)
    return m === undefined || isModuleEnabled(b, m)
  })
}

/** Menu thấy được: module bật hiệu lực VÀ có quyền `requires` (mặc định read). */
export function filterParityNav(items: readonly ParityNavItem[], b: Bootstrap | null): ParityNavItem[] {
  if (b === null) return []
  return items.filter((i) => can(b, i.module, i.requires ?? 'read'))
}

/** Gom menu đã lọc theo nhóm, bỏ nhóm rỗng. */
export function groupParityNav(items: readonly ParityNavItem[]): Array<{ category: string; items: ParityNavItem[] }> {
  return PARITY_CATEGORIES.map((category) => ({ category, items: items.filter((i) => i.category === category) })).filter((g) => g.items.length > 0)
}
