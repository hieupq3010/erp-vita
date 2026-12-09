/** Logic thuần của màn Phân quyền: chuyển đổi giữa danh sách grant (server) và bản đồ chỉnh sửa. */

export interface Grant {
  module: string
  action: string
  scopes: string[]
}

export type GrantMap = Map<string, Set<string>>

const key = (module: string, action: string): string => `${module}|${action}`

export function fromGrants(grants: readonly Grant[]): GrantMap {
  const m: GrantMap = new Map()
  for (const g of grants) if (g.scopes.length > 0) m.set(key(g.module, g.action), new Set(g.scopes))
  return m
}

/** Danh sách grant gửi server; thứ tự ổn định để so sánh/diff. Ô không scope = không quyền (deny by default). */
export function toGrants(map: GrantMap): Grant[] {
  return [...map.entries()]
    .filter(([, s]) => s.size > 0)
    .map(([k, s]) => {
      const [module = '', action = ''] = k.split('|')
      return { module, action, scopes: [...s].sort() }
    })
    .sort((a, b) => a.module.localeCompare(b.module) || a.action.localeCompare(b.action))
}

export function hasScope(map: GrantMap, module: string, action: string, scope: string): boolean {
  return map.get(key(module, action))?.has(scope) ?? false
}

/** Bật/tắt một scope; trả bản đồ mới (không sửa bản cũ) để Vue theo dõi thay đổi. */
export function toggleScope(map: GrantMap, module: string, action: string, scope: string): GrantMap {
  const next: GrantMap = new Map([...map].map(([k, v]) => [k, new Set(v)]))
  const k = key(module, action)
  const set = next.get(k) ?? new Set<string>()
  if (set.has(scope)) set.delete(scope)
  else set.add(scope)
  if (set.size === 0) next.delete(k)
  else next.set(k, set)
  return next
}

export function moduleGrantCount(map: GrantMap, module: string): number {
  let n = 0
  for (const k of map.keys()) if (k.startsWith(`${module}|`)) n += 1
  return n
}

export function sameGrants(a: GrantMap, b: GrantMap): boolean {
  return JSON.stringify(toGrants(a)) === JSON.stringify(toGrants(b))
}

/** Hành động nhạy cảm cần xác nhận rõ khi cấp ở phạm vi toàn công ty. */
export function isSensitive(action: string, scope: string): boolean {
  return scope === 'COMPANY_ALL' && ['delete', 'approve', 'override_price', 'view_cost_margin', 'lock_unlock', 'manage_config', 'export'].includes(action)
}
