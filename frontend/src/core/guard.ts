import { can, isModuleEnabled, type Bootstrap } from './access'

export const ERR_MODULE_DISABLED = 'ERR_MODULE_DISABLED'
export const ERR_PERMISSION_DENIED = 'ERR_PERMISSION_DENIED'

type GuardResult = { readonly ok: true } | { readonly ok: false; readonly code: string }

/** Guard route: phản chiếu quyết định server (module tắt -> ERR_MODULE_DISABLED, thiếu quyền -> ERR_PERMISSION_DENIED). */
export function guardRoute(b: Bootstrap | null, module: string, requires: string): GuardResult {
  if (b === null) return { ok: false, code: ERR_PERMISSION_DENIED }
  if (!isModuleEnabled(b, module)) return { ok: false, code: ERR_MODULE_DISABLED }
  return can(b, module, requires) ? { ok: true } : { ok: false, code: ERR_PERMISSION_DENIED }
}

export function forbiddenLocation(code: string, from: string): { path: string; query: Record<string, string> } {
  return { path: '/vita/forbidden', query: { code, from } }
}

export function forbiddenText(code: string): string {
  if (code === ERR_MODULE_DISABLED) return 'Module đang tắt. Dữ liệu vẫn được giữ nguyên, chỉ không truy cập được cho tới khi bật lại.'
  if (code === ERR_PERMISSION_DENIED) return 'Vị trí của bạn chưa được cấp quyền cho chức năng này.'
  return 'Module đang tắt hoặc vị trí của bạn chưa được cấp quyền. Liên hệ quản trị để được hỗ trợ.'
}
