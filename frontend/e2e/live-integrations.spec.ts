// Tích hợp ngoài (Zalo, Meta, PayOS, Vietinvoice) trên dev-live thật. Không khoá nào được cấu hình trong môi trường dev,
// nên nút "Kiểm tra kết nối" phải trả "Chưa cấu hình" thật (không giả OK, không gọi mạng ra ngoài).
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-integrations
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const ADMIN = 'Administrator'
const SALES = 'sales@vita.local'
const PROVIDERS = ['zalo', 'meta', 'payos', 'vietinvoice'] as const
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]

interface Sess {
  ctx: BrowserContext
  page: Page
  errors: string[]
}
let browser: Browser
const sessions = new Map<string, Sess>()

async function login(user: string): Promise<Sess> {
  const have = sessions.get(user)
  if (have) return have
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text().slice(0, 240)}`)
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e).slice(0, 240)}`))
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { ctx, page, errors }
  sessions.set(user, s)
  return s
}

test.describe.configure({ mode: 'serial' })
test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

test('admin: 4 tích hợp, mỗi nút Kiểm tra kết nối trả trạng thái thật', async () => {
  const s = await login(ADMIN)
  const p = s.page
  await p.goto('/vita/admin/integrations')
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Tích hợp ngoài')
  for (const id of PROVIDERS) await expect(p.getByTestId(`integ-${id}`)).toBeVisible()
  await expect(p.getByTestId('integrations-mode-SANDBOX')).toHaveAttribute('aria-pressed', 'true')

  for (const id of PROVIDERS) {
    await p.getByTestId(`integ-test-${id}`).click()
    const result = p.getByTestId(`integ-result-${id}`)
    await expect(result).toBeVisible()
    // Dev không có khoá: trạng thái phải trung thực, tuyệt đối không "Kết nối được".
    await expect(p.getByTestId(`integ-status-${id}`)).toHaveText(/Chưa cấu hình|Module đang tắt/)
    await expect(result).not.toContainText('Kết nối được')
    await expect(result).toContainText(/_SANDBOX|VITA_|ZALO_|META_|chưa/i)
    await expect(p.getByTestId(`integ-missing-${id}`)).toBeVisible()
  }
  // Bí mật không bao giờ hiện: chỉ tên khoá, không giá trị
  const html = await p.locator('main, body').first().innerText()
  expect(html).not.toMatch(/Bearer |sha256=|secret_key=/i)

  mkdirSync(PROOF_DIR, { recursive: true })
  for (const [w, h] of WIDTHS) {
    await p.setViewportSize({ width: w, height: h })
    await p.waitForTimeout(450)
    await expect(p.getByTestId('integrations-settings')).toBeVisible()
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow, `tràn ngang ở ${w}px`).toBeLessThanOrEqual(0)
    await p.screenshot({ path: join(PROOF_DIR, `settings_integrations_${w}.png`), fullPage: true })
  }
  await p.setViewportSize({ width: 1440, height: 900 })
  expect(s.errors, s.errors.join('\n')).toEqual([])
})

test('admin: chuyển Production phải xác nhận, Hủy giữ nguyên Sandbox', async () => {
  const s = await login(ADMIN)
  const p = s.page
  await p.goto('/vita/admin/integrations')
  await p.getByTestId('integrations-mode-PRODUCTION').click()
  await expect(p.getByTestId('integrations-mode-confirm')).toBeVisible()
  await p.getByTestId('integrations-mode-confirm-no').click()
  await expect(p.getByTestId('integrations-mode-confirm')).toBeHidden()
  await expect(p.getByTestId('integrations-mode-SANDBOX')).toHaveAttribute('aria-pressed', 'true')
  expect(s.errors, s.errors.join('\n')).toEqual([])
})

test('RBAC: nhân viên không gọi được API cấu hình tích hợp, không thấy trang', async () => {
  const s = await login(SALES)
  for (const [method, args] of [
    ['get_integrations', {}],
    ['test_integration_connection', { provider: 'payos' }],
    ['set_integration_mode', { mode: 'PRODUCTION' }],
  ] as const) {
    const r = await s.ctx.request.post(`${BASE}/api/method/vita_erp.vita_core.integration_api.${method}`, { data: args })
    expect(r.status(), method).toBe(403)
  }
  await s.page.goto('/vita/admin/integrations')
  await expect(s.page.getByTestId('integrations-settings')).toHaveCount(0)
  // Chế độ không bị đổi bởi lệnh bị từ chối
  const a = await login(ADMIN)
  const r = await a.ctx.request.get(`${BASE}/api/method/vita_erp.vita_core.integration_api.get_integrations`)
  expect(r.status()).toBe(200)
  const body = (await r.json()) as { message: { mode: string; providers: { id: string; configured: boolean }[] } }
  expect(body.message.mode).toBe('SANDBOX')
  expect(body.message.providers.map((x) => x.id)).toEqual([...PROVIDERS])
  expect(body.message.providers.every((x) => !x.configured)).toBe(true)
})
