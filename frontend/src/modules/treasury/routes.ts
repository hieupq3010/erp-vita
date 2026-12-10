import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_treasury'

export const treasuryRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/treasury',
    component: () => import('./CashbookView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Sổ quỹ' },
  },
  {
    path: '/vita/treasury/import',
    component: () => import('./ImportWizardView.vue'),
    meta: { module: MODULE, requires: 'create', title: 'Nhập sao kê' },
  },
  {
    path: '/vita/treasury/shift',
    component: () => import('./ShiftView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Quỹ tiền kho theo ca' },
  },
  {
    path: '/vita/treasury/handover',
    component: () => import('./HandoverView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Bàn giao tiền thủ kho' },
  },
  {
    path: '/vita/treasury/vouchers',
    component: () => import('./PaymentsView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Phiếu chi' },
  },
  {
    path: '/vita/treasury/receipts',
    component: () => import('./ReceiptsView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Đối chiếu phiếu thu' },
  },
]
