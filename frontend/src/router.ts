import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import type { DocConfig } from './core/docConfig'
import { forbiddenLocation, guardRoute } from './core/guard'
import { NAV } from './core/nav'
import { session } from './core/session'
import ForbiddenView from './core/ForbiddenView.vue'
import PlaceholderView from './core/PlaceholderView.vue'
import ModuleAdmin from './modules/admin/ModuleAdmin.vue'
import RbacMatrix from './modules/admin/RbacMatrix.vue'
import { approvalsConfig } from './modules/approvals/config'
import { contractsConfig } from './modules/contracts/config'
import { purchaseConfig } from './modules/purchase/config'
import { salesConfig } from './modules/sales/config'

const CONFIGS: readonly DocConfig[] = [approvalsConfig, purchaseConfig, salesConfig, contractsConfig]
const CONFIG_MODULES = new Set<string>(CONFIGS.map((c) => c.module))

/** Mỗi module nghiệp vụ = một DocConfig dùng chung bộ view lazy (danh sách, tạo, chi tiết). */
function docRoutes(config: DocConfig): RouteRecordRaw[] {
  const meta = (requires: string) => ({ module: config.module, requires, title: config.title })
  const routes: RouteRecordRaw[] = [
    { path: config.basePath, component: () => import('./core/views/DocListView.vue'), props: { config }, meta: meta('read') },
    { path: `${config.basePath}/:name`, component: () => import('./core/views/DocDetailView.vue'), props: { config }, meta: meta('read') },
  ]
  if (config.create) {
    routes.push({ path: `${config.basePath}/new`, component: () => import('./core/views/DocCreateView.vue'), props: { config }, meta: meta('create') })
  }
  return routes
}

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    ...NAV.filter((n) => !n.route.startsWith('/admin') && !CONFIG_MODULES.has(n.module)).map((n) => ({
      path: n.route,
      component: PlaceholderView,
      meta: { module: n.module, requires: n.requires ?? 'read', title: n.label },
    })),
    ...CONFIGS.flatMap(docRoutes),
    {
      path: '/vita/approvals/delegation',
      component: () => import('./modules/approvals/DelegationView.vue'),
      meta: { module: 'mod_approvals', requires: 'create', title: 'Ủy quyền duyệt' },
    },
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
