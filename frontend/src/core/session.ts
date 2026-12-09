import { reactive } from 'vue'
import type { Bootstrap } from './access'
import { ApiError } from './apiError'
import { fetchBootstrap } from './api'

export const session = reactive<{ ready: boolean; data: Bootstrap | null; error: string | null; needsLogin: boolean }>({
  ready: false,
  data: null,
  error: null,
  needsLogin: false,
})

export async function loadSession(): Promise<void> {
  try {
    session.data = await fetchBootstrap()
    session.error = null
    session.needsLogin = false
  } catch (e) {
    session.data = null
    // Khách chưa đăng nhập: Frappe trả 401/403 cho bootstrap -> hiện màn đăng nhập.
    session.needsLogin = e instanceof ApiError && (e.status === 401 || e.status === 403)
    session.error = session.needsLogin ? null : e instanceof Error ? e.message : 'unknown'
  } finally {
    session.ready = true
  }
}
