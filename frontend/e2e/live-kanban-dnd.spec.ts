// Kanban kéo-thả bằng chuột thật trên dev-live (API 8010 + Vite 5210): Thầu, CRM Deal, Bảng việc.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-kanban-dnd
// Ghi dữ liệu thật vào SQLite dev: mỗi lần chạy dùng nhãn TAG riêng nên chạy lại được.
// Ca "server từ chối": dữ liệu trên màn hình cũ (stale) vì người khác đã đổi trạng thái qua API; server từ chối bước đi
// không còn hợp lệ -> thẻ phải hoàn tác về cột cũ và toast nêu lý do của server.
import { expect, test, type Browser, type BrowserContext, type Locator, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `KB${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const SMGR = 'sales.mgr@vita.local'
const SALES = 'sales@vita.local'

type Json = any // eslint-disable-line @typescript-eslint/no-explicit-any
interface Sess { ctx: BrowserContext; page: Page; errors: string[] }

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

async function call(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<{ status: number; msg: Json; text: string }> {
  const r = await s.ctx.request.post(`${BASE}/api/method/vita_erp.modules.${path}`, { data: args })
  const text = await r.text()
  let msg: Json
  try { msg = (JSON.parse(text) as { message?: Json }).message } catch { msg = undefined }
  return { status: r.status(), msg, text }
}
async function ok(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await call(s, path, args)
  expect(r.status, `${path} -> ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}

/** Kéo bằng chuột thật: nhấn, nhích vài bước để khởi động drag, rồi di chuyển nhiều bước tới tâm đích và thả. */
async function drag(page: Page, card: Locator, target: Locator, offsetY = 0): Promise<void> {
  await card.scrollIntoViewIfNeeded()
  const a = await card.boundingBox()
  expect(a, 'thẻ phải thấy được').not.toBeNull()
  const sx = a!.x + a!.width / 2
  const sy = a!.y + Math.min(a!.height / 2, 24)
  await page.mouse.move(sx, sy)
  await page.mouse.down()
  await page.mouse.move(sx + 8, sy + 8, { steps: 4 })
  await target.scrollIntoViewIfNeeded()
  const b = await target.boundingBox()
  expect(b, 'đích phải thấy được').not.toBeNull()
  const tx = b!.x + b!.width / 2
  const ty = b!.y + Math.min(b!.height / 2, 160) + offsetY
  await page.mouse.move(tx, ty, { steps: 24 })
  await page.mouse.move(tx + 1, ty + 1, { steps: 3 })
  await page.mouse.up()
}

const col = (page: Page, key: string): Locator => page.locator(`[data-column="${key}"]`)
const cardIn = (page: Page, key: string, text: string): Locator => col(page, key).locator('[data-testid="kanban-card"]', { hasText: text })

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close().catch(() => undefined)
})

test('Thầu: kéo thẻ vào cột rỗng bằng chuột, API 200, F5 vẫn ở cột mới, 0 console.error', async () => {
  const smgr = await login(SMGR)
  const p = smgr.page
  const name = `${TAG} gói thầu DnD`
  const pk = await ok(smgr, 'tender_kanban.api.package.create_package', { fields: JSON.stringify({ tender_name: name, customer: 'Bệnh viện Chợ Rẫy' }) })
  smgr.errors.length = 0
  await p.goto('/vita/tender/kanban', { waitUntil: 'networkidle' })
  // lọc theo TAG: mọi cột khác rỗng -> kéo vào cột rỗng
  await p.getByLabel('Tìm kiếm').fill(name)
  await p.getByRole('button', { name: 'Lọc', exact: true }).click()
  await expect(cardIn(p, 'thong_bao', name)).toBeVisible()
  await expect(col(p, 'chuan_bi').locator('[data-testid="kanban-card"]')).toHaveCount(0)
  const moved = p.waitForResponse((r) => r.url().includes('tender_kanban.api.tender_kanban.move') && r.request().method() === 'POST')
  await drag(p, cardIn(p, 'thong_bao', name), col(p, 'chuan_bi'))
  expect((await moved).status()).toBe(200)
  await expect(cardIn(p, 'chuan_bi', name)).toBeVisible()
  await expect(cardIn(p, 'thong_bao', name)).toHaveCount(0)
  expect((await ok(smgr, 'tender_kanban.api.package.package_detail', { name: pk.name })).column).toBe('chuan_bi')
  await p.getByLabel('Tìm kiếm').fill(name)
  await p.reload({ waitUntil: 'networkidle' })
  await p.getByLabel('Tìm kiếm').fill(name)
  await p.getByRole('button', { name: 'Lọc', exact: true }).click()
  await expect(cardIn(p, 'chuan_bi', name)).toBeVisible()
  expect(smgr.errors).toEqual([])
})

test('Thầu: bấm thẻ vẫn mở hồ sơ (phân biệt bấm và kéo)', async () => {
  const smgr = await login(SMGR)
  const p = smgr.page
  const name = `${TAG} gói thầu DnD`
  await p.goto('/vita/tender/kanban', { waitUntil: 'networkidle' })
  await p.getByLabel('Tìm kiếm').fill(name)
  await p.getByRole('button', { name: 'Lọc', exact: true }).click()
  await cardIn(p, 'chuan_bi', name).locator('.bk-body').click()
  await expect(p).toHaveURL(/\/vita\/tender\/kanban\/.+/)
})

test('CRM Deal: kéo sang bước khác, API 200, F5 vẫn ở bước mới', async () => {
  const sales = await login(SALES)
  const p = sales.page
  const title = `${TAG} Deal DnD`
  const deal = await ok(sales, 'crm.api.crm.create_deal', { title, customer: 'Bệnh viện Chợ Rẫy', pipeline: 'Bệnh viện - Vật tư tiêu hao', lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 10, rate: 190000 }]) })
  const info = await ok(sales, 'crm.api.workspace.get_deal', { name: deal.name })
  const from: string = info.stage ?? info.deal?.stage
  const board = await ok(sales, 'crm.api.crm.deal_board', { pipeline: 'Bệnh viện - Vật tư tiêu hao' })
  const mine = board.columns.flatMap((c: Json) => c.deals).find((d: Json) => d.name === deal.name)
  const to: string = mine.reachable.find((s: string) => s !== 'Thua')
  expect(to, 'deal mới phải có ít nhất một bước kéo tới được').toBeTruthy()
  sales.errors.length = 0
  await p.goto('/vita/crm', { waitUntil: 'networkidle' })
  await p.getByLabel('Luồng').selectOption('Bệnh viện - Vật tư tiêu hao')
  await p.getByPlaceholder('Tìm tên deal, khách hàng…').fill(title)
  await expect(cardIn(p, from, title)).toBeVisible()
  const moved = p.waitForResponse((r) => r.url().includes('crm.api.crm.move_deal') && r.request().method() === 'POST')
  await drag(p, cardIn(p, from, title), col(p, to))
  expect((await moved).status()).toBe(200)
  await expect(cardIn(p, to, title)).toBeVisible()
  await expect(cardIn(p, from, title)).toHaveCount(0)
  const after = await ok(sales, 'crm.api.workspace.get_deal', { name: deal.name })
  expect(after.stage ?? after.deal?.stage).toBe(to)
  await p.reload({ waitUntil: 'networkidle' })
  await p.getByLabel('Luồng').selectOption('Bệnh viện - Vật tư tiêu hao')
  await p.getByPlaceholder('Tìm tên deal, khách hàng…').fill(title)
  await expect(cardIn(p, to, title)).toBeVisible()
  expect(sales.errors).toEqual([])
})

test('Bảng việc: kéo việc Mở -> Đang làm, API 200, F5 vẫn ở cột mới', async () => {
  const smgr = await login(SMGR)
  const p = smgr.page
  const title = `${TAG} Việc DnD`
  const proj = await ok(smgr, 'projects.api.projects.create_project', { title: `${TAG} Dự án DnD`, manager: SMGR })
  const item = await ok(smgr, 'projects.api.projects.create_item', { project: proj.name, title, assignee: SALES })
  const board = await ok(smgr, 'projects.api.projects.board', { project: proj.name })
  const mine = board.items.find((i: Json) => i.name === item.name)
  expect(mine.reachable, 'người giao phải kéo được sang Đang làm').toContain('dang_lam')
  smgr.errors.length = 0
  await p.goto('/vita/projects/board', { waitUntil: 'networkidle' })
  await expect(cardIn(p, 'mo', title)).toBeVisible()
  const moved = p.waitForResponse((r) => r.url().includes('projects.api.projects.move_item') && r.request().method() === 'POST')
  await drag(p, cardIn(p, 'mo', title), col(p, 'dang_lam'))
  expect((await moved).status()).toBe(200)
  await expect(cardIn(p, 'dang_lam', title)).toBeVisible()
  await expect(cardIn(p, 'mo', title)).toHaveCount(0)
  await p.reload({ waitUntil: 'networkidle' })
  await expect(cardIn(p, 'dang_lam', title)).toBeVisible()
  expect(smgr.errors).toEqual([])
})

test('Kéo trong cùng cột đổi thứ tự (chỉ trong phiên), không gọi API đổi trạng thái', async () => {
  const smgr = await login(SMGR)
  const p = smgr.page
  const proj = await ok(smgr, 'projects.api.projects.create_project', { title: `${TAG} Dự án thứ tự`, manager: SMGR })
  const t1 = `${TAG} Việc thứ tự A`
  const t2 = `${TAG} Việc thứ tự B`
  await ok(smgr, 'projects.api.projects.create_item', { project: proj.name, title: t1, assignee: SALES })
  await ok(smgr, 'projects.api.projects.create_item', { project: proj.name, title: t2, assignee: SALES })
  await p.goto('/vita/projects/board', { waitUntil: 'networkidle' })
  const cards = col(p, 'mo').locator('[data-testid="kanban-card"]')
  const order = async (): Promise<string[]> => (await cards.allInnerTexts()).filter((t) => t.includes(`${TAG} Việc thứ tự`)).map((t) => (t.includes('thứ tự A') ? 'A' : 'B'))
  const before = await order()
  expect(before.length).toBe(2)
  const posts: string[] = []
  p.on('request', (r) => {
    if (r.method() === 'POST' && r.url().includes('move_item')) posts.push(r.url())
  })
  const first = cardIn(p, 'mo', before[0] === 'A' ? t1 : t2)
  const second = cardIn(p, 'mo', before[0] === 'A' ? t2 : t1)
  await drag(p, first, second, 20) // thả vào nửa dưới của thẻ thứ hai
  await expect.poll(order).toEqual([before[1], before[0]])
  expect(posts).toEqual([])
})

test('Server từ chối (dữ liệu cũ): CRM Deal hoàn tác về cột cũ + toast lý do', async () => {
  const sales = await login(SALES)
  const p = sales.page
  const title = `${TAG} Deal bị từ chối`
  const deal = await ok(sales, 'crm.api.crm.create_deal', { title, customer: 'Bệnh viện Chợ Rẫy', pipeline: 'Bệnh viện - Vật tư tiêu hao', lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 5, rate: 190000 }]) })
  const board = await ok(sales, 'crm.api.crm.deal_board', { pipeline: 'Bệnh viện - Vật tư tiêu hao' })
  const mine = board.columns.flatMap((c: Json) => c.deals).find((d: Json) => d.name === deal.name)
  const from: string = mine.stage
  const to: string = mine.reachable.find((s: string) => s !== 'Thua')
  await p.goto('/vita/crm', { waitUntil: 'networkidle' })
  await p.getByLabel('Luồng').selectOption('Bệnh viện - Vật tư tiêu hao')
  await p.getByPlaceholder('Tìm tên deal, khách hàng…').fill(title)
  await expect(cardIn(p, from, title)).toBeVisible()
  // người khác đóng deal (Thua) qua API sau khi màn hình đã tải -> bước kéo không còn hợp lệ
  await ok(sales, 'crm.api.crm.move_deal', { name: deal.name, stage: 'Thua', lost_reason: 'Khách đổi nhà cung cấp' })
  const moved = p.waitForResponse((r) => r.url().includes('crm.api.crm.move_deal') && r.request().method() === 'POST')
  await drag(p, cardIn(p, from, title), col(p, to))
  expect((await moved).status()).toBeGreaterThanOrEqual(400)
  await expect(p.locator('.btoast.error')).toBeVisible()
  await expect(p.locator('.btoast.error')).toContainText(/ERR_/)
  await expect(cardIn(p, from, title)).toBeVisible()
  await expect(cardIn(p, to, title)).toHaveCount(0)
})

test('Server từ chối (dữ liệu cũ): Bảng việc hoàn tác về cột cũ + toast lý do', async () => {
  const smgr = await login(SMGR)
  const sales = await login(SALES)
  const p = smgr.page
  const title = `${TAG} Việc bị từ chối`
  const proj = await ok(smgr, 'projects.api.projects.create_project', { title: `${TAG} Dự án từ chối`, manager: SMGR })
  const item = await ok(smgr, 'projects.api.projects.create_item', { project: proj.name, title, assignee: SALES })
  await p.goto('/vita/projects/board', { waitUntil: 'networkidle' })
  await expect(cardIn(p, 'mo', title)).toBeVisible()
  // người làm đã nhận việc và nộp chờ duyệt: từ "Chờ duyệt" về "Đang làm" bắt buộc lý do, kéo từ màn hình cũ sẽ bị server từ chối
  await ok(sales, 'projects.api.tasks.move_task', { name: item.name, target: 'dang_lam' })
  await ok(sales, 'projects.api.tasks.move_task', { name: item.name, target: 'cho_duyet' })
  const moved = p.waitForResponse((r) => r.url().includes('projects.api.projects.move_item') && r.request().method() === 'POST')
  await drag(p, cardIn(p, 'mo', title), col(p, 'dang_lam'))
  expect((await moved).status()).toBeGreaterThanOrEqual(400)
  await expect(p.locator('.btoast.error')).toBeVisible()
  await expect(cardIn(p, 'mo', title)).toBeVisible()
  await expect(cardIn(p, 'dang_lam', title)).toHaveCount(0)
})

test('Server từ chối vì quyền (403 thật): Thầu hoàn tác về cột cũ + toast ERR_PERMISSION_DENIED', async () => {
  const smgr = await login(SMGR)
  const tender = await login('tender@vita.local') // vị trí không có quyền ghi kanban thầu
  const p = smgr.page
  const name = `${TAG} gói thầu không quyền`
  const pk = await ok(smgr, 'tender_kanban.api.package.create_package', { fields: JSON.stringify({ tender_name: name, customer: 'Bệnh viện Chợ Rẫy' }) })
  await p.goto('/vita/tender/kanban', { waitUntil: 'networkidle' })
  await p.getByLabel('Tìm kiếm').fill(name)
  await p.getByRole('button', { name: 'Lọc', exact: true }).click()
  await expect(cardIn(p, 'thong_bao', name)).toBeVisible()
  // Không có tài khoản nào vừa thấy thẻ vừa bị chặn ghi, nên chuyển đúng yêu cầu kéo thả sang phiên của người không quyền:
  // quyết định 403 là của server thật (RBAC), trình duyệt chỉ nhận lại phản hồi đó.
  await p.route(/tender_kanban.api.tender_kanban.move/, async (route) => {
    const req = route.request()
    const res = await tender.ctx.request.post(req.url(), { data: req.postDataJSON() as Record<string, unknown> })
    await route.fulfill({ status: res.status(), headers: res.headers(), body: await res.body() })
  })
  const moved = p.waitForResponse((r) => r.url().includes('tender_kanban.api.tender_kanban.move') && r.request().method() === 'POST')
  await drag(p, cardIn(p, 'thong_bao', name), col(p, 'chuan_bi'))
  expect((await moved).status()).toBe(403)
  await expect(p.locator('.btoast.error')).toContainText('ERR_PERMISSION_DENIED')
  await expect(cardIn(p, 'thong_bao', name)).toBeVisible()
  await expect(cardIn(p, 'chuan_bi', name)).toHaveCount(0)
  await p.unroute(/tender_kanban.api.tender_kanban.move/)
  expect((await ok(smgr, 'tender_kanban.api.package.package_detail', { name: pk.name })).column).toBe('thong_bao')
})

test('Ảnh bằng chứng: Kanban Thầu, CRM Deal, Bảng việc ở 1440/768/390', async () => {
  const smgr = await login(SMGR)
  const p = smgr.page
  mkdirSync(PROOF_DIR, { recursive: true })
  const pages: [string, string, string][] = [
    ['tender_kanban', '/vita/tender/kanban', '[data-testid="kanban"]'],
    ['crm_deals', '/vita/crm', '[data-testid="kanban"]'],
    ['projects_board', '/vita/projects/board', '[data-testid="work-board"]'],
  ]
  for (const w of [1440, 768, 390]) {
    await p.setViewportSize({ width: w, height: w === 390 ? 844 : 900 })
    for (const [file, url, sel] of pages) {
      await p.goto(url, { waitUntil: 'networkidle' })
      await expect(p.locator(sel).first()).toBeVisible()
      await p.waitForTimeout(300)
      await p.screenshot({ path: resolve(PROOF_DIR, `${file}_${w}.png`) })
    }
  }
})
