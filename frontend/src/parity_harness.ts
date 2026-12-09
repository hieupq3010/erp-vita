/** Entry E2E riêng cho 12 module parity (router gốc chưa nối parity). Không dùng trong build production. */
import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import './design-system/tokens.css'
import './design-system/animations.css'
import './design-system/vita.css'
import './design-system/components.css'
import ForbiddenView from './core/ForbiddenView.vue'
import { forbiddenLocation, guardRoute } from './core/guard'
import { loadSession, session } from './core/session'
import HarnessApp from './parity_harness/HarnessApp.vue'
import ParityModulesSettingsPanel from './modules/settings/ParityModulesSettingsPanel.vue'
import { parityRoutes } from './router/parity_routes'

const router = createRouter({
  history: createWebHistory('/'),
  routes: [
    { path: '/vita', redirect: '/vita/settings/parity' },
    { path: '/vita/settings/parity', component: ParityModulesSettingsPanel, meta: { title: 'Module mở rộng' } },
    { path: '/vita/forbidden', component: ForbiddenView, meta: { title: 'Không có quyền' } },
    ...parityRoutes,
  ],
})

router.beforeEach((to) => {
  const m = to.meta['module'] as string | undefined
  if (!m) return true
  const r = guardRoute(session.data, m, String(to.meta['requires'] ?? 'read'))
  return r.ok ? true : forbiddenLocation(r.code, to.fullPath)
})

void loadSession().then(() => {
  createApp(HarnessApp).use(router).mount('#app')
})
