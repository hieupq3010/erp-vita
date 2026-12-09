import { reactive } from 'vue'
import type { MenuConfigItem } from './apps'
import { myMenuConfig } from './shellApi'

/** Cấu hình menu của Vị trí người dùng (server). Lỗi/không có = menu mặc định, không chặn app. */
export const menuConfig = reactive<{ items: MenuConfigItem[]; mobilePins: string[] }>({ items: [], mobilePins: [] })

export async function reloadMenuConfig(): Promise<void> {
  try {
    const c = await myMenuConfig()
    menuConfig.items = c.items
    menuConfig.mobilePins = c.mobile_pins
  } catch {
    menuConfig.items = []
    menuConfig.mobilePins = []
  }
}
