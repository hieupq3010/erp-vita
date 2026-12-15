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
function docRoutes(config: DocConfig, detail?: Loader | string): RouteRecordRaw[] {
  const meta = (requires: string) => ({ module: config.module, requires, title: config.title })
  const detailRoute = (): RouteRecordRaw => {
    if (typeof detail === 'string') return { path: `${config.basePath}/:name`, redirect: (to) => `${detail}/${encodeURIComponent(String(to.params['name'] ?? ''))}` }
    if (detail) return { path: `${config.basePath}/:name`, component: detail, meta: meta('read') }
    return { path: `${config.basePath}/:name`, component: () => import('./core/views/DocDetailView.vue'), props: { config }, meta: meta('read') }
  }
  const routes: RouteRecordRaw[] = [{ path: config.basePath, component: () => import('./core/views/DocListView.vue'), props: { config }, meta: meta('read') }, detailRoute()]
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
  // Bán lẻ/CTV (gap L): màn riêng đặt TRƯỚC route theo mẫu chứng từ để `/vita/retail/promotions` vào trình soạn.
  page('/vita/retail/promotions', 'mod_retail', 'Khuyến mại', () => import('./modules/retail/PromotionsView.vue')),
  page('/vita/retail/orders', 'mod_retail', 'Đơn bán lẻ', () => import('./modules/retail/RetailOrdersView.vue')),
  page('/vita/retail/partners', 'mod_retail', 'Cộng tác viên', () => import('./modules/retail/PartnersView.vue')),
  page('/vita/retail/payouts', 'mod_retail', 'Lô chi hoa hồng', () => import('./modules/retail/PayoutsView.vue'), 'approve'),
  page('/vita/retail/vouchers', 'mod_retail', 'Voucher và thẻ quà tặng', () => import('./modules/retail/VouchersView.vue')),
  page('/vita/retail/subscriptions', 'mod_retail', 'Gói định kỳ', () => import('./modules/retail/SubscriptionsView.vue')),
  page('/vita/retail/products', 'mod_retail', 'Sản phẩm và giá niêm yết', () => import('./modules/retail/ProductPricesView.vue')),
  ...CONFIGS.filter((c) => c !== tenderConfig && c !== callOffConfig).flatMap((c) => docRoutes(c)),
  ...docRoutes(tenderConfig, '/vita/tender/contracts'),
  ...docRoutes(callOffConfig, () => import('./modules/tender/CallOffView.vue')),
  ...docRoutes(poolConfig, '/vita/tender/moq-pooling'),
  page('/vita/approvals/exceptions', 'mod_approvals', 'Duyệt ngoại lệ', () => import('./modules/approvals/ExceptionsView.vue')),
  page('/vita/approvals/delegation', 'mod_approvals', 'Ủy quyền duyệt', () => import('./modules/approvals/DelegationView.vue'), 'create'),
  page('/vita/accounting/payments', 'mod_accounting', 'Phân bổ thanh toán', () => import('./modules/accounting/PaymentAllocationView.vue')),
  page('/vita/retail/pricing', 'mod_retail', 'Tính giá đơn hàng', () => import('./modules/retail/PricingView.vue')),
  ...hrmRoutes,
  { path: '/vita/hrm/trip', redirect: '/vita/hrm/requests?new=1' },
  page('/vita/tender/fefo', 'mod_tender_moq', 'Giữ hàng FEFO', () => import('./modules/tender/FefoSimView.vue')),
  page('/vita/tender/dashboard', 'mod_tender_moq', 'Tháp điều khiển thầu', () => import('./modules/tender/TenderDashboardView.vue')),
  page('/vita/tender/contracts', 'mod_tender_moq', 'Hợp đồng thầu', () => import('./modules/tender/ContractsListView.vue')),
  page('/vita/tender/contracts/:name', 'mod_tender_moq', 'Chi tiết hợp đồng thầu', () => import('./modules/tender/ContractDetailView.vue')),
  page('/vita/tender/replenishment', 'mod_tender_moq', 'Bổ sung hàng', () => import('./modules/tender/ReplenishmentView.vue')),
  page('/vita/tender/moq-pooling', 'mod_tender_moq', 'Gom hàng MOQ', () => import('./modules/tender/MoqPoolingView.vue')),
  page('/vita/tender/moq-pooling/:batchId', 'mod_tender_moq', 'Chi tiết rổ gom MOQ', () => import('./modules/tender/PoolDetailView.vue')),
  // Đường dẫn cũ (trước G072) chuyển sang màn mới để liên kết đã lưu vẫn dùng được.
  { path: '/vita/tender/control-tower', redirect: '/vita/tender/dashboard' },
  { path: '/vita/tender/workspace', redirect: '/vita/tender/call-offs' },
  { path: '/vita/tender/minmax', redirect: '/vita/tender/replenishment' },
  { path: '/vita/tender/baskets', redirect: '/vita/tender/moq-pooling' },
  { path: '/vita/admin/modules', component: ModuleAdmin, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Bật/Tắt module' } },
  // Tài khoản: mọi người dùng đăng nhập đều có, không phụ thuộc ma trận module.
  { path: '/vita/account', component: () => import('./core/views/AccountView.vue'), meta: { title: 'Tài khoản của tôi' } },
  page('/vita/admin/integrations', 'mod_core', 'Tích hợp ngoài', () => import('./modules/admin/IntegrationsSettingsPanel.vue'), 'lock_unlock'),
  page('/vita/admin/menu', 'mod_core', 'Menu theo vị trí', () => import('./modules/admin/MenuConfigView.vue'), 'lock_unlock'),
  { path: '/vita/admin/rbac', component: RbacMatrix, meta: { module: 'mod_core', requires: 'lock_unlock', title: 'Phân quyền vị trí' } },
  ...parityRoutes,
  { path: '/vita/forbidden', component: ForbiddenView, meta: { title: 'Không có quyền' } },
  { path: '/:rest(.*)*', redirect: '/vita/forbidden' },
]
