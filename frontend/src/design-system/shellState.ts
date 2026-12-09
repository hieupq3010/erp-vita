import { onBeforeUnmount, shallowRef } from 'vue'

export interface PageAction {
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
