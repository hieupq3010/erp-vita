import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_portal_miniapp'

export const portal_miniappRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/portal/kb',
    component: () => import('./KbPublicView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Kho tri thức công khai' },
  },
  {
    path: '/vita/portal/miniapp',
    component: () => import('./MiniAppGatewaySettingsView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Cổng Mini App' },
  },
]
