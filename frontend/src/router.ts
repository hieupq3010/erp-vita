import { createRouter, createWebHistory } from 'vue-router'
import { forbiddenLocation, guardRoute } from './core/guard'
import { installScrollMemory } from './core/scrollMemory'
import { session } from './core/session'
import { routes } from './routes'

// Luôn dùng '/': base của asset (/assets/vita_erp/vita/) khác với đường dẫn SPA (/vita/...), và path route đã gồm '/vita'.
export const router = createRouter({ history: createWebHistory('/'), routes })

installScrollMemory(router)

// Guard phản chiếu quyết định server: module tắt -> ERR_MODULE_DISABLED, thiếu quyền -> ERR_PERMISSION_DENIED
// (server vẫn trả 403 độc lập; lỗi 403 từ API cũng hiện cùng màn ForbiddenView).
router.beforeEach((to) => {
  if (session.needsLogin) return true
  const m = to.meta['module'] as string | undefined
  if (!m) return true
  const r = guardRoute(session.data, m, String(to.meta['requires'] ?? 'read'))
  return r.ok ? true : forbiddenLocation(r.code, to.fullPath)
})
