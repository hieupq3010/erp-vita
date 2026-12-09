import type { Bootstrap } from './access'
import { ApiError, extractCode } from './apiError'
import { csrfFrom, newRequestId } from './requestId'

/** Mock chỉ bật khi chủ động đặt VITE_E2E_MOCK=1 (test cũ). Mặc định luôn gọi API thật; quyết định thật ở server. */
const MOCK = import.meta.env['VITE_E2E_MOCK'] === '1'
if (MOCK && import.meta.env.PROD) throw new Error('VITE_E2E_MOCK must be off in production')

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
    credentials: 'include',
  })
  if (!res.ok) return failFrom(res)
  const body = (await res.json()) as { message: Bootstrap | { guest: true } }
  // Chưa có phiên: server trả 200 {guest:true}; báo như 401 để loadSession hiện màn đăng nhập (không có lỗi mạng).
  if ('guest' in body.message) throw new ApiError(401, 'ERR_LOGIN_REQUIRED', 'login required', '')
  return body.message
}

/** Gọi phương thức whitelisted: path dạng `vita_erp.modules.<mod>.api.<file>.<fn>`. */
export async function callMethod<T>(path: string, args: Record<string, unknown> = {}): Promise<T> {
  if (MOCK) return (await mock()).mockMethod(path, args) as T
  const res = await fetch(`/api/method/${path}`, {
    method: 'POST',
    headers: baseHeaders({ 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf() }),
    credentials: 'include',
    body: JSON.stringify(args),
  })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { message: T }).message
}

/** Danh sách qua REST chuẩn Frappe (/api/resource); permission_query_conditions của server lọc theo scope. */
export async function listDocs<T>(doctype: string, filters: Filters = {}, opts: { fields?: readonly string[]; limit?: number; orderBy?: string } = {}): Promise<T[]> {
  if (MOCK) return (await mock()).mockList(doctype, filters) as T[]
  const f = Object.entries(filters).map(([k, v]) => [k, '=', v])
  const qs = new URLSearchParams({ fields: JSON.stringify(opts.fields ?? ['*']), limit_page_length: String(opts.limit ?? 200), filters: JSON.stringify(f) })
  if (opts.orderBy !== undefined) qs.set('order_by', opts.orderBy)
  const res = await fetch(`/api/resource/${encodeURIComponent(doctype)}?${qs.toString()}`, { headers: baseHeaders(), credentials: 'include' })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { data: T[] }).data
}

export async function getDoc<T>(doctype: string, name: string): Promise<T> {
  if (MOCK) return (await mock()).mockGet(doctype, name) as T
  const res = await fetch(`/api/resource/${encodeURIComponent(doctype)}/${encodeURIComponent(name)}`, { headers: baseHeaders(), credentials: 'include' })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { data: T }).data
}

/** Đọc (GET) phương thức whitelisted: không cần CSRF. */
export async function callRead<T>(path: string, args: Record<string, unknown> = {}): Promise<T> {
  if (MOCK) return (await mock()).mockMethod(path, args) as T
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(args)) if (v !== undefined && v !== null) qs.set(k, typeof v === 'string' ? v : JSON.stringify(v))
  const res = await fetch(`/api/method/${path}?${qs.toString()}`, { headers: baseHeaders(), credentials: 'include' })
  if (!res.ok) return failFrom(res)
  return ((await res.json()) as { message: T }).message
}

/** Đăng nhập Frappe: thông tin do người dùng gõ, không lưu ở FE. */
export async function login(usr: string, pwd: string): Promise<void> {
  const res = await fetch('/api/method/login', {
    method: 'POST',
    headers: baseHeaders({ 'Content-Type': 'application/json' }),
    credentials: 'include',
    body: JSON.stringify({ usr, pwd }),
  })
  if (!res.ok) return failFrom(res)
}

export async function logout(): Promise<void> {
  await fetch('/api/method/logout', { method: 'POST', headers: baseHeaders(), credentials: 'include' })
}

