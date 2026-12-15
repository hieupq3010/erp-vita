import type { Router } from 'vue-router'

/**
 * Khôi phục vị trí cuộn khi quay lui/tiến (nút Back của trình duyệt), như app Novamed:
 * vùng cuộn là `<main id="main">` của khung ứng dụng chứ không phải window.
 */
const saved = new Map<string, number>()
let popped = false

const mainEl = (): HTMLElement | null => document.getElementById('main')

function restore(top: number, tries = 20): void {
  const el = mainEl()
  if (el === null) return
  el.scrollTop = top
  // Nội dung tải bất đồng bộ: thử lại vài lần cho tới khi đủ cao để cuộn tới đúng chỗ.
  if (Math.abs(el.scrollTop - top) > 1 && tries > 0) setTimeout(() => restore(top, tries - 1), 100)
}

export function installScrollMemory(router: Router): void {
  // Bộ lắng nghe của history chạy trước bộ của router (đăng ký sớm hơn) nên cờ `popped` đã có khi afterEach chạy.
  router.options.history.listen(() => {
    popped = true
  })
  router.beforeEach((_to, from) => {
    const el = mainEl()
    if (el !== null && from.fullPath !== '') saved.set(from.fullPath, el.scrollTop)
  })
  router.afterEach((to) => {
    const back = popped
    popped = false
    setTimeout(() => {
      if (back) restore(saved.get(to.fullPath) ?? 0)
      else if (mainEl() !== null) mainEl()!.scrollTop = 0
    }, 0)
  })
}
