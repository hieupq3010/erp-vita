import { reactive } from 'vue'
import { getPins, setPins } from './shellApi'

/** Ứng dụng người dùng đã ghim: dùng chung giữa Trang chủ (ghim/bỏ ghim) và thanh điều hướng dưới trên điện thoại. */
export const pinsStore = reactive<{ ids: string[]; loaded: boolean }>({ ids: [], loaded: false })

export async function loadPins(): Promise<void> {
  try {
    pinsStore.ids = (await getPins()).pinned
  } catch {
    pinsStore.ids = []
  } finally {
    pinsStore.loaded = true
  }
}

export async function savePins(next: string[]): Promise<void> {
  pinsStore.ids = (await setPins(next)).pinned
}
