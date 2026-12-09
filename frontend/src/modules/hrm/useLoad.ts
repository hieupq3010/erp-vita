import { ref, type Ref } from 'vue'
import { describeError, isForbidden } from '../../core/apiError'

export interface Loader<T> {
  readonly data: Ref<T | null>
  readonly loading: Ref<boolean>
  readonly error: Ref<string | null>
  readonly forbidden: Ref<string | null>
  readonly reload: () => Promise<void>
}

/** Tải dữ liệu thật qua API: trạng thái loading/error/forbidden dùng chung cho mọi màn HRM. */
export function useLoad<T>(fn: () => Promise<T>, fallback: string): Loader<T> {
  const data = ref<T | null>(null) as Ref<T | null>
  const loading = ref(true)
  const error = ref<string | null>(null)
  const forbidden = ref<string | null>(null)
  async function reload(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      data.value = await fn()
    } catch (e) {
      if (isForbidden(e)) forbidden.value = e.code
      else error.value = describeError(e, fallback)
    } finally {
      loading.value = false
    }
  }
  void reload()
  return { data, loading, error, forbidden, reload }
}
