import { reactive } from 'vue'
import type { Bootstrap } from './access'
import { fetchBootstrap } from './api'

export const session = reactive<{ ready: boolean; data: Bootstrap | null; error: string | null }>({
  ready: false,
  data: null,
  error: null,
})

export async function loadSession(): Promise<void> {
  try {
    session.data = await fetchBootstrap()
    session.error = null
  } catch (e) {
    session.data = null
    session.error = e instanceof Error ? e.message : 'unknown'
  } finally {
    session.ready = true
  }
}
