import type { GatewayRule } from './types'

export const QUERY_MAX = 200
export const PAGE_SIZE_MAX = 50
export const PAGE_MAX = 1000

/** Cắt q <= 200 ký tự, kẹp page/page_size đúng giới hạn backend. */
export function kbParams(q: string, page: number, pageSize: number): { q: string; page: number; page_size: number } {
  const clamp = (n: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, Number.isFinite(n) ? Math.trunc(n) : lo))
  return { q: q.trim().slice(0, QUERY_MAX), page: clamp(page, 1, PAGE_MAX), page_size: clamp(pageSize, 1, PAGE_SIZE_MAX) }
}

export function totalPages(total: number, pageSize: number): number {
  return pageSize <= 0 ? 0 : Math.ceil(Math.max(0, total) / pageSize)
}

/** Bảng whitelist (chỉ hiển thị, nguồn chân lý là backend is_allowed). Mặc định từ chối. */
export const WHITELIST: readonly GatewayRule[] = [
  { scope: 'kb:read', doctype: 'Vita KB Article', actions: ['read', 'list'] },
  { scope: 'miniapp:customer', doctype: 'Vita Portal Catalog Item', actions: ['read', 'list'] },
  { scope: 'miniapp:customer', doctype: 'Vita Portal Order', actions: ['create', 'read', 'list'] },
]

export function isAllowedView(scopes: readonly string[], doctype: string, action: string): boolean {
  return WHITELIST.some((r) => scopes.includes(r.scope) && r.doctype === doctype && r.actions.includes(action))
}

export function tokenExpired(expiresAtSec: number, nowSec: number): boolean {
  return !(expiresAtSec > nowSec)
}
