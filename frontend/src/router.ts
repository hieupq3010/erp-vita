import { createRouter, createWebHistory, type RouteRecordRaw, type RouteRecordSingleView } from 'vue-router'
import type { DocConfig } from './core/docConfig'
import { forbiddenLocation, guardRoute } from './core/guard'
import { session } from './core/session'
import ForbiddenView from './core/ForbiddenView.vue'
import ModuleAdmin from './modules/admin/ModuleAdmin.vue'
import RbacMatrix from './modules/admin/RbacMatrix.vue'
import { accountingConfig } from './modules/accounting/config'
import { approvalsConfig } from './modules/approvals/config'
import { contractsConfig } from './modules/contracts/config'
import { leaveConfig } from './modules/hrm/config'
import { batchConfig, inventoryConfig } from './modules/inventory/config'
import { purchaseConfig } from './modules/purchase/config'
import { priceRuleConfig, promotionConfig } from './modules/retail/config'
import { salesConfig } from './modules/sales/config'
import { callOffConfig, poolConfig, tenderConfig } from './modules/tender/config'

type Loader = NonNullable<RouteRecordSingleView['component']>

const CONFIGS: readonly DocConfig[] = [
  approvalsConfig,
  purchaseConfig,
  salesConfig,
  contractsConfig,
  inventoryConfig,
  batchConfig,
  accountingConfig,
  priceRuleConfig,
  promotionConfig,
  leaveConfig,
  tenderConfig,
  callOffConfig,
]

/** Mỗi chứng từ = một DocConfig dùng chung bộ view lazy (danh sách, tạo, chi tiết); `detail` thay màn chi tiết riêng. */
function docRoutes(config: DocConfig, detail?: Loader): RouteRecordRaw[] {
  const meta = (requires: string) => ({ module: config.module, requires, title: config.title })
  const routes: RouteRecordRaw[] = [
    { path: config.basePath, component: () => import('./core/views/DocListView.vue'), props: { config }, meta: meta('read') },
    detail
      ? { path: `${config.basePath}/:name`, component: detail, meta: meta('read') }
      : { path: `${config.basePath}/:name`, component: () => import('./core/views/DocDetailView.vue'), props: { config }, meta: meta('read') },
  ]
  if (config.create) {
    routes.push({ path: `${config.basePath}/new`, component: () => import('./core/views/DocCreateView.vue'), props: { config }, meta: meta('create') })
  }
  return routes
}

/** Màn riêng của module (không theo mẫu chứng từ). */
function page(path: string, module: string, title: string, component: Loader, requires = 'read'): RouteRecordRaw {
  return { path, component, meta: { module, requires, title } }
}

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    page('/', 'mod_core', 'Tổng quan', () => import('./core/views/HomeView.vue')),
    ...CONFIGS.flatMap((c) => docRoutes(c)),
    ...docRoutes(poolConfig, () => import('./modules/tender/PoolDetailView.vue')),
    page('/vita/approvals/delegation', 'mod_approvals', 'Ủy quyền duyệt', () => import('./modules/approvals/DelegationView.vue'), 'create'),
    page('/vita/accounting/payments', 'mod_accounting', 'Phân bổ thanh toán', () => import('./modules/accounting/PaymentAllocationView.vue')),
    page('/vita/retail/pricing', 'mod_retail', 'Tính giá đơn hàng', () => import('./modules/retail/PricingView.vue')),
    page('/vita/hrm', 'mod_hrm', 'Ngày làm việc của tôi', () => import('./modules/hrm/MyDayView.vue')),
    page('/vita/hrm/trip', 'mod_approvals', 'Xin đi công tác', () => import('./modules/hrm/TripRequestView.vue'), 'create'),
    page('/vita/tender/fefo', 'mod_tender_moq', 'Giữ hàng FEFO', () => import('./modules/tender/FefoSimView.vue')),
    { path: '/admin/modules', component: ModuleAdmin, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Bật/Tắt module' } },
    { path: '/admin/rbac', component: RbacMatrix, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Phân quyền vị trí' } },
    { path: '/forbidden', component: ForbiddenView, meta: { title: 'Không có quyền' } },
    { path: '/:rest(.*)*', redirect: '/forbidden' },
  ],
})

// Guard phản chiếu quyết định server: module tắt -> ERR_MODULE_DISABLED, thiếu quyền -> ERR_PERMISSION_DENIED
// (server vẫn trả 403 độc lập; lỗi 403 từ API cũng hiện cùng màn ForbiddenView).
router.beforeEach((to) => {
  const m = to.meta['module'] as string | undefined
  if (!m) return true
  const r = guardRoute(session.data, m, String(to.meta['requires'] ?? 'read'))
  return r.ok ? true : forbiddenLocation(r.code, to.fullPath)
})
