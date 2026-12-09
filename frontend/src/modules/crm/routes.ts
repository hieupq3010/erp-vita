import type { RouteRecordRaw } from 'vue-router'

export const crmRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/crm',
    component: () => import('./PipelineView.vue'),
    meta: { module: 'mod_crm', requires: 'read', title: 'CRM: Lead và Deal' },
  },
  {
    path: '/vita/crm/customer360',
    component: () => import('./Customer360View.vue'),
    meta: { module: 'mod_crm', requires: 'read', title: 'Hồ sơ khách hàng 360' },
  },
]
