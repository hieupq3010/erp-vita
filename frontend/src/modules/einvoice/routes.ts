import type { RouteRecordRaw } from 'vue-router'

export const einvoiceRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/einvoice',
    component: () => import('./EInvoiceView.vue'),
    meta: { module: 'mod_einvoice', requires: 'read', title: 'Hóa đơn điện tử' },
  },
]
