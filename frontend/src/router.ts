import { createRouter, createWebHistory } from 'vue-router'
import { can } from './core/access'
import { NAV } from './core/nav'
import { session } from './core/session'
import ForbiddenView from './core/ForbiddenView.vue'
import PlaceholderView from './core/PlaceholderView.vue'
import ModuleAdmin from './modules/admin/ModuleAdmin.vue'
import RbacMatrix from './modules/admin/RbacMatrix.vue'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    ...NAV.filter((n) => !n.route.startsWith('/admin')).map((n) => ({
      path: n.route,
      component: PlaceholderView,
      meta: { module: n.module, requires: n.requires ?? 'read', title: n.label },
    })),
    { path: '/admin/modules', component: ModuleAdmin, meta: { module: 'mod_core', requires: 'lock_unlock' } },
    { path: '/admin/rbac', component: RbacMatrix, meta: { module: 'mod_core', requires: 'lock_unlock' } },
    { path: '/forbidden', component: ForbiddenView },
    { path: '/:rest(.*)*', redirect: '/forbidden' },
  ],
})

// Guard phản chiếu quyết định server: module tắt hoặc thiếu quyền -> /forbidden (server vẫn trả 403 độc lập).
router.beforeEach((to) => {
  const m = to.meta['module'] as string | undefined
  if (!m) return true
  if (!session.data) return '/forbidden'
  return can(session.data, m, String(to.meta['requires'] ?? 'read')) ? true : '/forbidden'
})
