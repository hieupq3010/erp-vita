import { MODULE_IDS, type Bootstrap } from './access'

const ADMIN_ACTIONS = ['read', 'lock_unlock']
const STORE_KEY = 'vita_mock_modules'

/** Mock chỉ dùng khi dev/E2E (VITE_MOCK=1). Quyết định thật luôn ở server. */
const MOCK = import.meta.env['VITE_MOCK'] === '1'
if (MOCK && import.meta.env.PROD) throw new Error('VITE_MOCK must be off in production')

function requestedModules(): Record<string, boolean> {
  const raw = localStorage.getItem(STORE_KEY)
  return raw ? (JSON.parse(raw) as Record<string, boolean>) : {}
}

function mockModules(): Record<string, boolean> {
  const saved = requestedModules()
  const out: Record<string, boolean> = {}
  for (const m of MODULE_IDS) out[m] = m === 'mod_core' || saved[m] === true
  // mô phỏng phụ thuộc cứng phía server (trạng thái hiệu lực; trạng thái yêu cầu vẫn được giữ)
  for (const m of ['mod_retail', 'mod_tender_moq']) out[m] = out[m] === true && out['mod_inventory'] === true
  return out
}

export async function fetchBootstrap(): Promise<Bootstrap> {
  if (MOCK) {
    const modules = mockModules()
    const permissions: Record<string, string[]> = {}
    for (const m of MODULE_IDS) permissions[m] = m === 'mod_core' ? ADMIN_ACTIONS : ['read']
    return { user: 'demo@vita', modules, permissions }
  }
  const res = await fetch('/api/method/vita_erp.vita_core.frappe_api.bootstrap', {
    headers: { 'X-Request-ID': crypto.randomUUID() },
    credentials: 'same-origin',
  })
  if (!res.ok) throw new Error(`bootstrap ${res.status}`)
  const body = (await res.json()) as { message: Bootstrap }
  return body.message
}

export function mockSetModule(module: string, enabled: boolean): void {
  if (!MOCK) throw new Error('mockSetModule only available in mock mode')
  const next = { ...requestedModules(), [module]: enabled }
  localStorage.setItem(STORE_KEY, JSON.stringify(next))
}

export const isMock = MOCK
