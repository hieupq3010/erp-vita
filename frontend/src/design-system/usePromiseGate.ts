import { computed, shallowRef } from 'vue'

/**
 * Cổng hỏi người dùng trước khi lưu (lý do, kết quả...) cho `onMove` của Kanban:
 * `ask()` mở hộp thoại và chờ; `answer(giá trị)` xác nhận, `answer(null)` hủy (thẻ sẽ hoàn tác).
 */
export function usePromiseGate<R>() {
  const pending = shallowRef<((r: R | null) => void) | null>(null)
  const isOpen = computed(() => pending.value !== null)
  function ask(): Promise<R | null> {
    pending.value?.(null)
    return new Promise<R | null>((resolve) => {
      pending.value = resolve
    })
  }
  function answer(r: R | null): void {
    const done = pending.value
    pending.value = null
    done?.(r)
  }
  return { isOpen, ask, answer }
}
