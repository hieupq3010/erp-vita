import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_omnichannel'

export const omnichannelRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/omnichannel',
    component: () => import('./InboxView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Hộp thư đa kênh' },
  },
  {
    path: '/vita/omnichannel/marketing',
    component: () => import('./MarketingView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Kênh và quảng cáo' },
  },
]
