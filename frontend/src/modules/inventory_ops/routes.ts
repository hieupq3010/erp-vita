import type { RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_inventory_ops'

export const inventory_opsRoutes: RouteRecordRaw[] = [
  {
    path: '/vita/inventory-ops',
    component: () => import('./StockMovementView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Nhập, xuất, chuyển kho' },
  },
  {
    path: '/vita/inventory-ops/stocktake',
    component: () => import('./StocktakeView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Kiểm kê kho' },
  },
  {
    path: '/vita/inventory-ops/jobs',
    component: () => import('./JobBoardView.vue'),
    meta: { module: MODULE, requires: 'read', title: 'Việc kho' },
  },
]
