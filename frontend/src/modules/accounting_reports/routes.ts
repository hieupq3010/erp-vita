import type { RouteRecordRaw } from 'vue-router'

export const accounting_reportsRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/accounting-reports',
    component: () => import('./ReportsView.vue'),
    meta: { module: 'mod_accounting_reports', requires: 'read', title: 'Báo cáo kế toán' },
  },
]
