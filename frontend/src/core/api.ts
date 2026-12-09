import type { Bootstrap } from './access'
import { ApiError, extractCode } from './apiError'
import { MODULES_KEY, USER_KEY } from './mock/keys'
import { csrfFrom, newRequestId } from './requestId'

/** Mock chỉ dùng khi dev/E2E (VITE_MOCK=1). Quyết định thật luôn ở server. */
const MOCK = import.meta.env.VITE_MOCK === '1'
if (MOCK && import.meta.env.PROD) throw new Error('VITE_MOCK must be off in production')

type Filters = Readonly<Record<string, string>>

async function mock(): Promise<typeof import('./mock/server')> {
  return import('./mock/server')
}

/** CSRF token do trang www/vita nhúng vào window.__VITA__; rỗng khi chạy dev/mock. */
function csrf(): string {
  return csrfFrom((window as unknown as { __VITA__?: unknown }).__VITA__)
}

function baseHeaders(extra: Record<string, string> = {}): Record<string, string> {
  return { 'X-Request-ID': newRequestId(), ...extra }
}

async function failFrom(res: Response): Promise<never> {
  const text = await res.text()
  throw new ApiError(res.status, extractCode(text, res.status), text.slice(0, 300), res.headers.get('X-Request-ID') ?? '')
}

export async function fetchBootstrap(): Promise<Bootstrap> {
  if (MOCK) return (await mock()).mockBootstrap()
  const res = await fetch('/api/method/vita_erp.vita_core.frappe_api.bootstrap', {
    headers: baseHeaders(),
    credentials: 'same-origin',
  })
  if (!res.ok) return failFrom(res)
  const body = (await res.json()) as { message: Bootstrap }
  return body.message
}

/** Gọi phương thức whitelisted: path dạng `vita_erp.modules.<mod>.api.<file>.<fn>`. */
export async function callMethod<T>(path: string, args: Record<string, unknown> = {}): Promise<T> {
  if (MOCK) return (await mock()).mockMethod(path, args) as T
  const res = await fetch(`/api/method/${path}`, {
    method: 'POST',
    headers: baseHeaders({ 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf() }),
    credentials: 'same-origin',
    body: JSON.stringify(args),
  })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { message: T }).message
}

/** Danh sách qua REST chuẩn Frappe (/api/resource); permission_query_conditions của server lọc theo scope. */
export async function listDocs<T>(doctype: string, filters: Filters = {}): Promise<T[]> {
  if (MOCK) return (await mock()).mockList(doctype, filters) as T[]
  const f = Object.entries(filters).map(([k, v]) => [k, '=', v])
  const qs = new URLSearchParams({ fields: '["*"]', limit_page_length: '200', filters: JSON.stringify(f) })
  const res = await fetch(`/api/resource/${encodeURIComponent(doctype)}?${qs.toString()}`, { headers: baseHeaders(), credentials: 'same-origin' })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { data: T[] }).data
}

export async function getDoc<T>(doctype: string, name: string): Promise<T> {
  if (MOCK) return (await mock()).mockGet(doctype, name) as T
  const res = await fetch(`/api/resource/${encodeURIComponent(doctype)}/${encodeURIComponent(name)}`, { headers: baseHeaders(), credentials: 'same-origin' })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { data: T }).data
}

export function mockSetModule(module: string, enabled: boolean): void {
  if (!MOCK) throw new Error('mockSetModule only available in mock mode')
  const raw = localStorage.getItem(MODULES_KEY)
  const cur = raw ? (JSON.parse(raw) as Record<string, boolean>) : {}
  localStorage.setItem(MODULES_KEY, JSON.stringify({ ...cur, [module]: enabled }))
}

export function mockSetUser(user: string): void {
  if (!MOCK) throw new Error('mockSetUser only available in mock mode')
  localStorage.setItem(USER_KEY, user)
}

export const isMock = MOCK
