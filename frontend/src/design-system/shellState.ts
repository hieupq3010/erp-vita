import { onBeforeUnmount, ref, shallowRef } from 'vue'

interface PageAction {
  readonly label: string
  readonly run: () => void
}

/** Hành động chính của trang hiện tại (nút xanh "+ ..." ở topbar). Trang đăng ký khi mount, tự gỡ khi unmount. */
export const pageAction = shallowRef<PageAction | null>(null)

export function usePageAction(action: PageAction | null): void {
  pageAction.value = action
  onBeforeUnmount(() => {
    if (pageAction.value === action) pageAction.value = null
  })
}

/** Trang (ví dụ Tổng quan) xin mở bảng Tìm nhanh (Ctrl+K) của khung ứng dụng; khung theo dõi bộ đếm này. */
export const paletteRequest = ref(0)
export function requestPalette(): void {
  paletteRequest.value += 1
}
