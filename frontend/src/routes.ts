import type { RouteRecordRaw, RouteRecordSingleView } from 'vue-router'
import type { DocConfig } from './core/docConfig'
import ForbiddenView from './core/ForbiddenView.vue'
import { parityRoutes } from './router/parity_routes'
import ModuleAdmin from './modules/admin/ModuleAdmin.vue'
import RbacMatrix from './modules/admin/RbacMatrix.vue'
import { accountingConfig } from './modules/accounting/config'
import { approvalsConfig } from './modules/approvals/config'
import { contractsConfig } from './modules/contracts/config'
import { hrmRoutes } from './router/hrm_routes'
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

const HOME_PATH = '/vita/home'

/** Toàn bộ route của SPA; tách khỏi router để kiểm thử không cần DOM/history. */
export const routes: RouteRecordRaw[] = [
  // Frappe chỉ chuyển /vita và /vita/<path> vào SPA nên mọi route phải nằm dưới /vita (tải lại trang vẫn hoạt động).
  { path: '/vita', redirect: HOME_PATH },
  { path: '/vita/', redirect: HOME_PATH },
  page(HOME_PATH, 'mod_core', 'Tổng quan', () => import('./core/views/HomeView.vue')),
  ...CONFIGS.filter((c) => c !== tenderConfig).flatMap((c) => docRoutes(c)),
  ...docRoutes(tenderConfig, () => import('./modules/tender/ContractView.vue')),
  ...docRoutes(poolConfig, () => import('./modules/tender/PoolBasketView.vue')),
  page('/vita/approvals/delegation', 'mod_approvals', 'Ủy quyền duyệt', () => import('./modules/approvals/DelegationView.vue'), 'create'),
  page('/vita/accounting/payments', 'mod_accounting', 'Phân bổ thanh toán', () => import('./modules/accounting/PaymentAllocationView.vue')),
  page('/vita/retail/pricing', 'mod_retail', 'Tính giá đơn hàng', () => import('./modules/retail/PricingView.vue')),
  ...hrmRoutes,
  { path: '/vita/hrm/trip', redirect: '/vita/hrm/requests?new=1' },
  page('/vita/tender/fefo', 'mod_tender_moq', 'Giữ hàng FEFO', () => import('./modules/tender/FefoSimView.vue')),
  page('/vita/tender/control-tower', 'mod_tender_moq', 'Tháp điều khiển thầu', () => import('./modules/tender/ControlTowerView.vue')),
  page('/vita/tender/workspace', 'mod_tender_moq', 'Đơn gọi hàng (kiểm tra lô)', () => import('./modules/tender/CallOffWorkspaceView.vue')),
  page('/vita/tender/minmax', 'mod_tender_moq', 'Nối kho Min/Max', () => import('./modules/tender/MinMaxView.vue')),
  page('/vita/tender/baskets', 'mod_tender_moq', 'Rổ gom MOQ', () => import('./modules/tender/PoolsBoardView.vue')),
  { path: '/vita/admin/modules', component: ModuleAdmin, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Bật/Tắt module' } },
  // Tài khoản: mọi người dùng đăng nhập đều có, không phụ thuộc ma trận module.
  { path: '/vita/account', component: () => import('./core/views/AccountView.vue'), meta: { title: 'Tài khoản của tôi' } },
  page('/vita/admin/menu', 'mod_core', 'Menu theo vị trí', () => import('./modules/admin/MenuConfigView.vue'), 'lock_unlock'),
  { path: '/vita/admin/rbac', component: RbacMatrix, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Phân quyền vị trí' } },
  ...parityRoutes,
  { path: '/vita/forbidden', component: ForbiddenView, meta: { title: 'Không có quyền' } },
  { path: '/:rest(.*)*', redirect: '/vita/forbidden' },
]
