import type { RouteComponent, RouteRecordRaw } from 'vue-router'

const MODULE = 'mod_inventory_ops'

const page = (path: string, component: () => Promise<RouteComponent>, title: string): RouteRecordRaw => ({
  path,
  component,
  meta: { module: MODULE, requires: 'read', title },
})

export const inventory_opsRoutes: RouteRecordRaw[] = [
  page('/vita/inventory-ops', () => import('./StockMovementView.vue'), 'Nhập, xuất, chuyển kho'),
  page('/vita/inventory-ops/stocktake', () => import('./StocktakeView.vue'), 'Kiểm kê kho'),
  page('/vita/inventory-ops/jobs', () => import('./WmsJobsView.vue'), 'Việc kho'),
  page('/vita/inventory-ops/jobs/:name', () => import('./WmsJobDetailView.vue'), 'Chi tiết việc kho'),
  page('/vita/inventory-ops/issue', () => import('./IssueView.vue'), 'Xuất hàng'),
  page('/vita/inventory-ops/issue/:name', () => import('./IssueView.vue'), 'Xuất hàng'),
  page('/vita/inventory-ops/receipt/:name', () => import('./ReceiptView.vue'), 'Nhận hàng'),
  page('/vita/inventory-ops/receipt', () => import('./ReceiptView.vue'), 'Nhận hàng'),
  page('/vita/inventory-ops/transfer', () => import('./TransferView.vue'), 'Điều chuyển kho'),
  page('/vita/inventory-ops/alerts', () => import('./StockAlertsView.vue'), 'Cảnh báo tồn kho'),
  page('/vita/inventory-ops/stock', () => import('./StockByOwnerView.vue'), 'Tồn theo chủ hàng'),
  page('/vita/inventory-ops/wave', () => import('./PickListView.vue'), 'Soạn gộp'),
  page('/vita/inventory-ops/trips', () => import('./TripsView.vue'), 'Chuyến tự giao'),
  page('/vita/inventory-ops/cash', () => import('./HandoverView.vue'), 'Tiền thủ kho'),
]
