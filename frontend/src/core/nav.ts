import type { NavItem } from './access'

export const NAV: readonly NavItem[] = [
  { id: 'home', label: 'Tổng quan', module: 'mod_core', route: '/' },
  { id: 'approvals', label: 'Phê duyệt', module: 'mod_approvals', route: '/approvals' },
  { id: 'purchase', label: 'Mua hàng', module: 'mod_purchase', route: '/purchase' },
  { id: 'sales', label: 'Bán hàng', module: 'mod_sales', route: '/sales' },
  { id: 'contracts', label: 'Hợp đồng', module: 'mod_contracts', route: '/contracts' },
  { id: 'inventory', label: 'Kho & Lô/Date', module: 'mod_inventory', route: '/inventory' },
  { id: 'accounting', label: 'Kế toán', module: 'mod_accounting', route: '/accounting' },
  { id: 'retail', label: 'Bán lẻ', module: 'mod_retail', route: '/retail' },
  { id: 'hrm', label: 'Nhân sự', module: 'mod_hrm', route: '/hrm' },
  { id: 'tender', label: 'Thầu & MOQ', module: 'mod_tender_moq', route: '/tender' },
  { id: 'admin-modules', label: 'Bật/Tắt module', module: 'mod_core', route: '/admin/modules', requires: 'lock_unlock' },
  { id: 'admin-rbac', label: 'Phân quyền vị trí', module: 'mod_core', route: '/admin/rbac', requires: 'lock_unlock' },
]
