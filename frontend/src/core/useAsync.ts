import { ref, type Ref } from 'vue'
import { describeError, isForbidden } from './apiError'

interface Loader<T> {
  readonly data: Ref<T | null>
  readonly loading: Ref<boolean>
  readonly error: Ref<string | null>
  readonly forbidden: Ref<string | null>
  readonly reload: () => Promise<void>
}

/** Tải dữ liệu thật qua API: trạng thái loading/error/forbidden dùng chung cho các màn nghiệp vụ. */
export function useAsync<T>(fn: () => Promise<T>, fallback: string): Loader<T> {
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

/** Chạy một thao tác ghi: trả `true` nếu thành công; lỗi hiển thị qua `onError`. */
export async function runAction(fn: () => Promise<unknown>, onError: (msg: string) => void, fallback = 'Thao tác không thành công.'): Promise<boolean> {
  try {
    await fn()
    return true
  } catch (e) {
    onError(describeError(e, fallback))
    return false
  }
}
