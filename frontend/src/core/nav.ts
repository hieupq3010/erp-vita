import type { NavItem } from './access'
import { PARITY_NAV } from '../router/parity_routes'

export const NAV: readonly NavItem[] = [
  { id: 'home', label: 'Tổng quan', module: 'mod_core', route: '/vita/home' },
  { id: 'approvals', label: 'Phê duyệt', module: 'mod_approvals', route: '/vita/approvals' },
  { id: 'purchase', label: 'Mua hàng', module: 'mod_purchase', route: '/vita/purchase' },
  { id: 'sales', label: 'Bán hàng', module: 'mod_sales', route: '/vita/sales' },
  { id: 'contracts', label: 'Hợp đồng', module: 'mod_contracts', route: '/vita/contracts' },
  { id: 'inventory', label: 'Kho & Lô/Date', module: 'mod_inventory', route: '/vita/inventory' },
  { id: 'accounting', label: 'Kế toán', module: 'mod_accounting', route: '/vita/accounting' },
  { id: 'retail', label: 'Bán lẻ', module: 'mod_retail', route: '/vita/retail' },
  { id: 'hrm', label: 'Nhân sự', module: 'mod_hrm', route: '/vita/hrm' },
  { id: 'tender', label: 'Thầu & MOQ', module: 'mod_tender_moq', route: '/vita/tender' },
  ...PARITY_NAV,
  { id: 'admin-modules', label: 'Bật/Tắt module', module: 'mod_core', route: '/vita/admin/modules', requires: 'lock_unlock' },
  { id: 'admin-rbac', label: 'Phân quyền vị trí', module: 'mod_core', route: '/vita/admin/rbac', requires: 'lock_unlock' },
]
