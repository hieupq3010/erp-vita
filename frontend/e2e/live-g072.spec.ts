// G072 trên dev-live thật (API 8010 + Vite 5210): 5 màn Thầu/MOQ, thao tác chính, F5 giữ dữ liệu, RBAC, module tắt,
// 0 console.error / HTTP >= 400 trên các màn, ảnh chụp 1440/768/390 vào reports/live_visual_proof/.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-g072
// Ghi dữ liệu thật vào SQLite dev; dữ liệu mới dựng bằng API thật dưới đúng người dùng và gắn nhãn TAG riêng nên chạy lại được.
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

function localIso(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}


const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `G72${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const ADMIN = 'Administrator'
const SMGR = 'sales.mgr@vita.local'
const KEEPER = 'keeper@vita.local'
const CEO = 'ceo@vita.local'
const INTERN = 'intern@vita.local'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any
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
  page.on('response', (r) => {
    if (r.status() >= 400 && r.url().startsWith(BASE)) errors.push(`HTTP ${r.status()}: ${r.url().slice(BASE.length, BASE.length + 120)}`)
  })
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { ctx, page, errors }
  sessions.set(user, s)
  return s
}

async function raw(s: Sess, method: string, args: Record<string, unknown> = {}, verb: 'GET' | 'POST' = 'POST'): Promise<{ status: number; msg: Json; text: string }> {
  const url = `${BASE}/api/method/${method}`
  const r = verb === 'POST' ? await s.ctx.request.post(url, { data: args }) : await s.ctx.request.get(url, { params: args as Record<string, string> })
  const text = await r.text()
  let msg: Json
  try {
    msg = (JSON.parse(text) as { message?: Json }).message
  } catch {
    msg = undefined
  }
  return { status: r.status(), msg, text }
}
const M = 'vita_erp.modules.tender_moq.api.'
const read = (s: Sess, fn: string, args: Record<string, unknown> = {}) => raw(s, M + fn, args, 'GET')
const write = (s: Sess, fn: string, args: Record<string, unknown> = {}) => raw(s, M + fn, args, 'POST')
async function ok(s: Sess, fn: string, args: Record<string, unknown> = {}, verb: 'GET' | 'POST' = 'POST'): Promise<Json> {
  const r = await raw(s, M + fn, args, verb)
  expect(r.status, `${fn}: ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}

async function shots(page: Page, name: string): Promise<void> {
  mkdirSync(PROOF_DIR, { recursive: true })
  await page.waitForFunction(() => (document.querySelector('.btoasts')?.children.length ?? 0) === 0, null, { timeout: 15_000 }).catch(() => undefined)
  for (const [w, h] of WIDTHS) {
    await page.setViewportSize({ width: w, height: h })
    await page.waitForTimeout(450)
    await page.screenshot({ path: join(PROOF_DIR, `${name}_${w}.png`) })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(250)
}

const iso = (days: number): string => localIso(new Date(Date.now() + days * 86_400_000))
const stamp = (hours: number): string => new Date(Date.now() + hours * 3_600_000).toISOString().slice(0, 16).replace('T', ' ')
const num = (v: unknown): number => Number(v)
const toast = (p: Page, re: RegExp) => expect(p.getByRole('status').getByText(re).first()).toBeVisible()
const noOverflow = (p: Page) => p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

async function open(s: Sess, path: string, testId: string): Promise<void> {
  s.errors.length = 0
  await s.page.goto(path)
  await expect(s.page.getByTestId(testId)).toBeVisible({ timeout: 15_000 })
}
const clean = (s: Sess, what: string): void => expect(s.errors, `${what}: console.error / HTTP >= 400`).toEqual([])

// dữ liệu dùng chung giữa các test (serial)
const ctx: { contract: string; callOffShot: string; poolShot: string; item: string; tender: string; shortCo: string; demand: string; flagAi: boolean } = {
  contract: '',
  callOffShot: '',
  poolShot: '',
  item: '',
  tender: '',
  shortCo: '',
  demand: '',
  flagAi: false,
}

test.describe.configure({ mode: 'serial' })
test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

test('chuẩn bị: dữ liệu seed G072 có đủ cho 5 màn và AI Copilot tắt mặc định', async () => {
  const s = await login(SMGR)
  const boot = (await raw(s, 'vita_erp.vita_core.frappe_api.bootstrap', {}, 'GET')).msg as Json
  ctx.flagAi = boot.modules.mod_ai_copilot === true
  const list = await ok(s, 'control.contract_list', {}, 'GET')
  expect(list.rows.length).toBeGreaterThanOrEqual(3)
  const a = list.rows.find((r: Json) => String(r.bid_decision_no ?? '').includes('G072')) ?? list.rows[0]
  ctx.contract = a.name
  const detail = await ok(s, 'control.contract_detail', { tender: ctx.contract }, 'GET')
  expect(detail.items.length).toBeGreaterThan(0)
  expect(detail.call_offs.length).toBeGreaterThan(0)
  const withGrid = detail.call_offs.find((c: Json) => c.allocation_status !== 'RECEIVED') ?? detail.call_offs[0]
  ctx.callOffShot = withGrid.name
  const board = await ok(s, 'hub.pool_board', {}, 'GET')
  expect(board.pools.length).toBeGreaterThanOrEqual(3)
  ctx.poolShot = (board.pools.find((p: Json) => String(p.title).startsWith('Rổ G072') && p.pool_type === 'CO_PURCHASE' && !p.locked) ?? board.pools.find((p: Json) => !p.locked) ?? board.pools[0]).name
  const rules = await ok(s, 'replenish.rules_board', {}, 'GET')
  expect(rules.rules.length).toBeGreaterThan(0)
})

test('crawl 5 màn dưới Trưởng phòng KD: 0 console.error / HTTP >= 400, chụp 1440/768/390', async () => {
  const s = await login(SMGR)
  await open(s, '/vita/tender/dashboard', 'tender-dashboard')
  for (const id of ['kpi-contract', 'kpi-calloffs', 'kpi-pools', 'kpi-lots']) await expect(s.page.getByTestId(id)).toBeVisible()
  await expect(s.page.getByTestId('action-queue')).toBeVisible()
  clean(s, 'dashboard')
  await shots(s.page, 'tender_dashboard')

  await open(s, '/vita/tender/contracts', 'contracts-list')
  await expect(s.page.locator('table.btable tbody tr').first()).toBeVisible()
  clean(s, 'contracts list')
  await open(s, `/vita/tender/contracts/${ctx.contract}`, 'contract-detail')
  await expect(s.page.getByTestId('contract-header')).toBeVisible()
  await expect(s.page.getByTestId('badge-standard')).toBeVisible()
  await expect(s.page.getByTestId('badge-sla')).toBeVisible()
  await expect(s.page.getByRole('tab')).toHaveCount(4)
  for (const name of ['Danh mục hàng trúng thầu', 'Đơn gọi hàng', 'Phụ lục và hồ sơ pháp lý', 'Theo dõi giao hàng và công nợ thầu']) {
    await s.page.getByRole('tab', { name }).click()
    await expect(s.page.getByRole('tab', { name })).toHaveAttribute('aria-selected', 'true')
  }
  await s.page.getByRole('tab', { name: 'Danh mục hàng trúng thầu' }).click()
  clean(s, 'contract detail')
  await shots(s.page, 'tender_contract')

  await open(s, `/vita/tender/call-offs/${ctx.callOffShot}`, 'call-off-view')
  await expect(s.page.getByTestId('allocation-grid')).toBeVisible()
  await expect(s.page.getByTestId('co-footer')).toBeVisible()
  await expect(s.page.getByTestId('confirm-allocation')).toBeVisible()
  clean(s, 'call-off detail')
  await s.page.locator('[data-testid="allocation-grid"] tbody tr').first().click()
  await expect(s.page.getByTestId('lot-inspector')).toBeVisible()
  clean(s, 'lot inspector')
  await s.page.keyboard.press('Escape')
  await shots(s.page, 'tender_calloff')

  await open(s, '/vita/tender/replenishment', 'replenishment')
  await expect(s.page.getByRole('tab')).toHaveCount(2)
  await s.page.getByRole('tab', { name: 'Cấu hình Min/Max và Lead time' }).click()
  await expect(s.page.getByTestId('rules-table')).toBeVisible()
  clean(s, 'replenishment')
  await shots(s.page, 'tender_replenishment')

  await open(s, '/vita/tender/moq-pooling', 'moq-board')
  await expect(s.page.getByTestId('kanban')).toBeVisible()
  expect(await s.page.getByTestId('kanban-card').count()).toBeGreaterThanOrEqual(3)
  await expect(s.page.getByTestId('seg-bar').first()).toBeVisible()
  await expect(s.page.getByTestId('pool-countdown').first()).toBeVisible()
  clean(s, 'moq board')
  await open(s, `/vita/tender/moq-pooling/${ctx.poolShot}`, 'pool-detail')
  await expect(s.page.getByTestId('decision-card')).toBeVisible()
  await expect(s.page.getByTestId('copurchase-ledger')).toBeVisible()
  await expect(s.page.getByTestId('pool-footer')).toBeVisible()
  clean(s, 'pool detail')
  await shots(s.page, 'tender_moq')
  await open(s, '/vita/tender/moq-pooling', 'moq-board')
  await shots(s.page, 'tender_moq_board')
})

test('responsive: 390 và 768 không tràn ngang trên mọi màn', async () => {
  const s = await login(SMGR)
  const routes: [string, string][] = [
    ['/vita/tender/dashboard', 'tender-dashboard'],
    ['/vita/tender/contracts', 'contracts-list'],
    [`/vita/tender/contracts/${ctx.contract}`, 'contract-detail'],
    [`/vita/tender/call-offs/${ctx.callOffShot}`, 'call-off-view'],
    ['/vita/tender/replenishment', 'replenishment'],
    ['/vita/tender/moq-pooling', 'moq-board'],
    [`/vita/tender/moq-pooling/${ctx.poolShot}`, 'pool-detail'],
  ]
  for (const w of [390, 768]) {
    await s.page.setViewportSize({ width: w, height: 900 })
    for (const [path, id] of routes) {
      await s.page.goto(path)
      await expect(s.page.getByTestId(id)).toBeVisible({ timeout: 15_000 })
      expect(await noOverflow(s.page), `${path} @${w}`).toBeLessThanOrEqual(0)
    }
  }
  await s.page.setViewportSize({ width: 1440, height: 900 })
})

async function setModule(module: string, enabled: boolean): Promise<void> {
  const admin = await login(ADMIN)
  const r = await raw(admin, 'vita_erp.vita_core.frappe_api.set_module', { module, enabled: enabled ? 1 : 0 })
  expect(r.status, `set_module ${module}`).toBe(200)
}

test('AI Copilot bật: panel Copilot thu gọn được; không gọi API AI cho tới khi bấm tóm tắt', async () => {
  test.skip(!ctx.flagAi, 'AI Copilot đang tắt trên site này (đã kiểm ở test kế tiếp)')
  const s = await login(SMGR)
  const calls: string[] = []
  const hook = (r: { url: () => string }): void => {
    if (r.url().includes('/api/method/') && /ai_briefing|ai_extract|ai_parse/.test(r.url())) calls.push(r.url())
  }
  s.page.on('request', hook)
  await open(s, '/vita/tender/dashboard', 'tender-dashboard')
  await expect(s.page.getByTestId('copilot-toggle')).toBeVisible()
  expect(calls, 'mở màn không gọi AI').toEqual([])
  await expect(s.page.getByTestId('copilot-panel')).toBeVisible()
  expect(calls, 'panel mở sẵn nhưng chưa gọi AI').toEqual([])
  await s.page.getByTestId('copilot-toggle').click()
  await expect(s.page.getByTestId('copilot-panel')).toHaveCount(0)
  await s.page.getByTestId('copilot-toggle').click()
  await expect(s.page.getByTestId('copilot-panel')).toBeVisible()
  await open(s, `/vita/tender/contracts/${ctx.contract}`, 'contract-detail')
  await expect(s.page.getByTestId('ai-read-pdf')).toBeVisible()
  s.page.off('request', hook)
})

test('AI Copilot tắt: không panel Copilot, không nút Đọc PDF/Bóc tách, không gọi API AI, API AI trả 409', async () => {
  const s = await login(SMGR)
  const was = ctx.flagAi
  if (was) await setModule('mod_ai_copilot', false)
  try {
    const calls: string[] = []
    const hook = (r: { url: () => string }): void => {
      if (r.url().includes('/api/method/') && /ai_briefing|ai_extract|ai_parse|ai_copilot/.test(r.url())) calls.push(r.url())
    }
    s.page.on('request', hook)
    await open(s, '/vita/tender/dashboard', 'tender-dashboard')
    await expect(s.page.getByTestId('copilot-toggle')).toHaveCount(0)
    await expect(s.page.getByTestId('copilot-panel')).toHaveCount(0)
    await open(s, `/vita/tender/contracts/${ctx.contract}`, 'contract-detail')
    await expect(s.page.getByTestId('ai-read-pdf')).toHaveCount(0)
    await open(s, `/vita/tender/call-offs/${ctx.callOffShot}`, 'call-off-view')
    await expect(s.page.getByTestId('ai-parse')).toHaveCount(0)
    clean(s, 'AI off')
    expect(calls).toEqual([])
    s.page.off('request', hook)
    const r = await write(s, 'control.ai_briefing')
    expect(r.status).toBe(409)
    expect(r.text).toContain('ERR_AI_UNAVAILABLE')
    const ov = await ok(s, 'control.overview', {}, 'GET')
    expect(ov.ai.module_on).toBe(false)
  } finally {
    if (was) await setModule('mod_ai_copilot', true)
  }
})

test('Đơn gọi hàng: giữ chỗ FEFO qua UI, phần thiếu thành nhu cầu mua, F5 giữ nguyên, bấm lại bị từ chối', async () => {
  const s = await login(SMGR)
  // chọn mặt hàng mà SL cần = tồn đạt chuẩn + 7 vẫn còn trong hạn mức => chắc chắn có phần thiếu
  const list = await ok(s, 'control.contract_list', {}, 'GET')
  // chỉ dùng mặt hàng của Kho Tổng HCM: Thủ kho seed thuộc kho này (scope kho), nhu cầu kho khác họ không thấy
  const hcm = new Set<string>(((await ok(s, 'replenish.rules_board', {}, 'GET')).rules as Json[]).filter((r) => r.warehouse === 'Kho Tổng HCM').map((r) => r.item))
  let pick: { tender: string; item: string; qty: number } | null = null
  let full: { tender: string; item: string; eligible: number } | null = null
  for (const row of list.rows as Json[]) {
    if (row.status !== 'Active' && row.status !== 'Open') continue
    const d = await ok(s, 'control.contract_detail', { tender: row.name }, 'GET')
    for (const it of (d.items as Json[]).filter((i) => hcm.has(i.item))) {
      const want = Math.ceil(num(it.eligible)) + 7
      if (num(it.remaining) >= want && (!pick || want < pick.qty)) pick = { tender: row.name, item: it.item, qty: want }
      if (num(it.eligible) >= 50 && num(it.remaining) >= 5 && (!full || num(it.eligible) > full.eligible)) full = { tender: row.name, item: it.item, eligible: num(it.eligible) }
    }
  }
  expect(pick, 'có một mặt hàng thầu đủ hạn mức để dựng đơn thiếu hàng').not.toBeNull()
  const p = pick as { tender: string; item: string; qty: number }
  ctx.tender = p.tender
  ctx.item = p.item
  const made = await ok(s, 'tender_moq.create_call_off', { tender: p.tender, delivery_date: iso(30), hospital_doc_ref: `${TAG}-CV`, dispatch_text: `Công văn ${TAG}`, lines: JSON.stringify([{ item: p.item, qty: p.qty }]) })
  ctx.shortCo = made.name

  await open(s, `/vita/tender/call-offs/${ctx.shortCo}`, 'call-off-view')
  await expect(s.page.getByTestId('co-allocation')).toContainText(/Mới nhận|Chờ/i)
  const btn = s.page.getByTestId('confirm-allocation')
  await expect(btn).toBeEnabled()
  await btn.click()
  await s.page.getByRole('alertdialog').getByRole('button', { name: 'Xác nhận giữ chỗ' }).click()
  await toast(s.page, /Đã giữ .*nhu cầu mua mới/)
  await expect(btn).toBeDisabled()
  clean(s, 'confirm allocation')

  const after = await ok(s, 'control.call_off_detail', { call_off: ctx.shortCo }, 'GET')
  expect(['PARTIALLY_ALLOCATED', 'SHORTAGE']).toContain(after.allocation_status)
  const g = after.grid[0]
  expect(num(g.shortage)).toBeGreaterThanOrEqual(7)
  expect(num(g.allocatable)).toBeLessThanOrEqual(num(g.eligible)) // reserved <= eligible_on_hand
  expect(num(g.allocatable) + num(g.shortage)).toBe(num(g.need))
  expect(after.demands.length).toBe(1)
  ctx.demand = after.demands[0].name

  await s.page.reload()
  await expect(s.page.getByTestId('call-off-view')).toBeVisible()
  await expect(s.page.getByTestId('confirm-allocation')).toBeDisabled()
  await expect(s.page.getByTestId('co-demands')).toContainText(/\d/)
  const again = await write(s, 'control.confirm_allocation', { call_off: ctx.shortCo })
  expect(again.status).toBe(409)
  expect(again.text).toContain('ERR_ALREADY_ALLOCATED')
  await shots(s.page, 'tender_calloff_after_reserve')

  // đơn đủ hàng: giữ chỗ FEFO 100%, 0 nhu cầu mua, tồn đạt chuẩn của mặt hàng giảm đúng số đã giữ (reserved <= eligible)
  const f = full as { tender: string; item: string; eligible: number } | null
  expect(f, 'có mặt hàng đủ tồn đạt chuẩn để giữ chỗ đủ').not.toBeNull()
  const fe = f as { tender: string; item: string; eligible: number }
  const eligibleOf = async (): Promise<number> => num(((await ok(s, 'control.contract_detail', { tender: fe.tender }, 'GET')).items as Json[]).find((i) => i.item === fe.item)?.eligible)
  const e0 = await eligibleOf()
  const okCo = await ok(s, 'tender_moq.create_call_off', { tender: fe.tender, delivery_date: iso(30), hospital_doc_ref: `${TAG}-FULL`, lines: JSON.stringify([{ item: fe.item, qty: 5 }]) })
  await open(s, `/vita/tender/call-offs/${okCo.name}`, 'call-off-view')
  await s.page.getByTestId('confirm-allocation').click()
  await s.page.getByRole('alertdialog').getByRole('button', { name: 'Xác nhận giữ chỗ' }).click()
  await expect(s.page.getByTestId('confirm-allocation')).toBeDisabled()
  const full1 = await ok(s, 'control.call_off_detail', { call_off: okCo.name }, 'GET')
  expect(full1.allocation_status).toBe('FULLY_ALLOCATED')
  expect(full1.demands).toEqual([])
  expect(num(full1.grid[0].shortage)).toBe(0)
  expect(await eligibleOf()).toBe(e0 - 5)
})

test('Bổ sung hàng: Thủ kho chỉ xác nhận tồn, người mua mới tạo PO/vào rổ; nhu cầu hiện cả hai nguồn', async () => {
  const keeper = await login(KEEPER)
  const buyer = await login(SMGR)
  const kq = await ok(keeper, 'replenish.demand_queue', {}, 'GET')
  expect(kq.caps.warehouse).toBe(true)
  expect(kq.caps.buyer).toBe(false)
  // scope kho: Thủ kho chỉ thấy nhu cầu của kho mình, và không xác nhận được nhu cầu kho khác
  expect((kq.rows as Json[]).every((r) => r.warehouse === 'Kho Tổng HCM')).toBe(true)
  const other = ((await ok(buyer, 'replenish.demand_queue', {}, 'GET')).rows as Json[]).find((r) => r.warehouse !== 'Kho Tổng HCM' && r.status === 'OPEN')
  if (other) expect((await write(keeper, 'replenish.verify_stock', { demand: other.name })).status).toBeGreaterThanOrEqual(403)
  const bq = await ok(buyer, 'replenish.demand_queue', {}, 'GET')
  expect(bq.caps.buyer).toBe(true)
  expect(new Set((bq.rows as Json[]).map((r) => r.source))).toContain('CALL_OFF_SHORTAGE')

  // Thủ kho: UI chỉ có nút Xác nhận tồn, không có nút của người mua
  await open(keeper, '/vita/tender/replenishment', 'replenishment')
  const row = keeper.page.locator(`tr:has(a[href$="/call-offs/${ctx.shortCo}"])`)
  await expect(row).toBeVisible()
  await expect(row.locator('[data-action="VERIFY_STOCK"]')).toBeVisible()
  for (const a of ['CREATE_PO', 'ADD_TO_POOL', 'SUBMIT_AIR']) await expect(row.locator(`[data-action="${a}"]`)).toHaveCount(0)
  clean(keeper, 'keeper replenishment')
  // người mua chưa thấy việc nào cho nhu cầu còn OPEN (chờ Thủ kho)
  await open(buyer, '/vita/tender/replenishment', 'replenishment')
  const brow = buyer.page.locator(`tr:has(a[href$="/call-offs/${ctx.shortCo}"])`)
  await expect(brow.locator('[data-action="CREATE_PO"], [data-action="ADD_TO_POOL"]')).toHaveCount(0)
  await expect(brow.getByTestId('waiting')).toBeVisible()
  // người mua gọi thẳng API khi chưa xác nhận tồn: bị từ chối
  const early = await write(buyer, 'replenish.create_po', { demand: ctx.demand })
  expect(early.status).toBeGreaterThanOrEqual(400)

  // Thủ kho xác nhận qua UI
  await row.locator('input').fill('0')
  await row.locator('[data-action="VERIFY_STOCK"]').click()
  await expect(row.locator('[data-action="VERIFY_STOCK"]')).toHaveCount(0)
  const kq2 = await ok(keeper, 'replenish.demand_queue', {}, 'GET')
  expect((kq2.rows as Json[]).find((r) => r.name === ctx.demand)?.status).toBe('VERIFIED')

  // người mua giờ có việc: tạo PO hoặc đưa vào rổ tuỳ MOQ
  await buyer.page.reload()
  const brow2 = buyer.page.locator(`tr:has(a[href$="/call-offs/${ctx.shortCo}"])`)
  const act = brow2.locator('[data-action="CREATE_PO"], [data-action="ADD_TO_POOL"], [data-action="SUBMIT_AIR"]').first()
  await expect(act).toBeVisible()
  await act.click()
  await expect.poll(async () => ((await ok(buyer, 'replenish.demand_queue', {}, 'GET')).rows as Json[]).find((r) => r.name === ctx.demand)?.status, { timeout: 10_000 }).not.toBe('VERIFIED')
  clean(buyer, 'buyer replenishment')
  await buyer.page.reload()
  await expect(buyer.page.getByTestId('replenishment')).toBeVisible()
})

test('Min/Max: áp dụng gợi ý qua UI cập nhật quy tắc, F5 giữ nguyên; người không có quyền bị server từ chối', async () => {
  const s = await login(SMGR)
  const board = await ok(s, 'replenish.rules_board', {}, 'GET')
  const rule = (board.rules as Json[]).find((r) => r.suggestion && r.can_write && r.strategy === 'MTS_MIN_MAX')
  expect(rule, 'có quy tắc Min/Max đủ lịch sử để gợi ý').toBeTruthy()
  // đưa Min/Max lệch khỏi gợi ý để nút Áp dụng bật
  await ok(s, 'tower.save_rule', {
    item: rule.item, warehouse: rule.warehouse, strategy: rule.strategy, reorder_level: 11, max_qty: 22,
    lead_production: rule.lead.production, lead_transit_sea: rule.lead.transit_sea, lead_transit_air: rule.lead.transit_air,
    lead_customs_qc: rule.lead.customs_qc, lead_buffer: rule.lead.buffer, required_date: rule.required_date ?? '', moq_qty: rule.moq_qty,
    supplier: rule.supplier, service_level_z: rule.service_level_z,
  })
  const before = (await ok(s, 'replenish.rules_board', {}, 'GET')).rules.find((r: Json) => r.name === rule.name)
  expect(before.suggestion.changed).toBe(true)
  const want = { min: num(before.suggestion.min_qty), max: num(before.suggestion.max_qty) }

  await open(s, '/vita/tender/replenishment', 'replenishment')
  await s.page.getByRole('tab', { name: 'Cấu hình Min/Max và Lead time' }).click()
  const row = s.page.locator(`[data-testid="rules-table"] tr[data-item="${rule.item}"]`).first()
  await row.locator(`[data-apply="${rule.item}"]`).click()
  await s.page.getByRole('alertdialog').getByRole('button').last().click()
  await toast(s.page, /Min|Max|gợi ý|áp dụng/i).catch(() => undefined)
  const after = (await ok(s, 'replenish.rules_board', {}, 'GET')).rules.find((r: Json) => r.name === rule.name)
  expect(num(after.min_qty)).toBe(want.min)
  expect(num(after.max_qty)).toBe(want.max)
  clean(s, 'apply min/max')

  await s.page.reload()
  await s.page.getByRole('tab', { name: 'Cấu hình Min/Max và Lead time' }).click()
  const row2 = s.page.locator(`[data-testid="rules-table"] tr[data-item="${rule.item}"]`).first()
  await expect(row2).toContainText(String(want.min).replace(/\B(?=(\d{3})+(?!\d))/g, '.'))
  await expect(row2.locator(`[data-apply="${rule.item}"]`)).toBeDisabled() // đã khớp gợi ý

  // người không có quyền module thầu: không áp dụng, không lưu quy tắc (server từ chối, không chỉ ẩn nút)
  const intern = await login(INTERN)
  expect((await write(intern, 'replenish.apply_suggestion', { rule: rule.name })).status).toBe(403)
  expect((await write(intern, 'tower.save_rule', { item: rule.item, warehouse: rule.warehouse, reorder_level: 1, max_qty: 2 })).status).toBe(403)
  const still = (await ok(s, 'replenish.rules_board', {}, 'GET')).rules.find((r: Json) => r.name === rule.name)
  expect(num(still.min_qty)).toBe(want.min)
})

test('Gom hàng MOQ: rổ chưa đủ điều kiện bị khoá kèm lý do; đủ điều kiện thì Khóa rổ và Sinh PO tổng, F5 giữ nguyên', async () => {
  const s = await login(SMGR)
  const item = ctx.item || 'NVM-GT-NIT'
  const mk = async (suffix: string, moq: number): Promise<string> =>
    (
      await ok(s, 'hub.create_pool', {
        title: `Rổ ${TAG} ${suffix}`, pool_type: 'CO_PURCHASE', supplier: 'Novamed Import', item, shipping_mode: 'SEA',
        importer_entity_name: `Công ty NK ${TAG}`, loa_holder_ref: `LOA-${TAG}`, deadline: stamp(240), moq_qty: moq, mov_amount: 1000,
        monthly_demand_qty: 40, shelf_life_months: 24, unit_fob_price: 50000,
      })
    ).name
  const blocked = await mk('chưa đủ', 100000)
  const ready = await mk('đủ điều kiện', 10)
  const pending = await ok(s, 'hub.add_partner', { pool: ready, participant: `Long Châu ${TAG}`, qty: 25, fob_value: 1500000, status: 'PROPOSED' })
  await ok(s, 'hub.add_partner', { pool: blocked, participant: `Đối tác ${TAG}`, qty: 5, fob_value: 100000, status: 'PROPOSED' })

  // chưa đủ: nút khoá bị vô hiệu kèm lý do bằng tiếng Việt, gọi thẳng API bị 409 ERR_POOL_STATE
  await open(s, `/vita/tender/moq-pooling/${blocked}`, 'pool-detail')
  await expect(s.page.getByTestId('lock-and-po')).toBeDisabled()
  await expect(s.page.getByTestId('lock-reason')).toContainText(/MOQ|đối tác|xác nhận/i)
  const no = await write(s, 'hub.lock_and_create_po', { pool: blocked })
  expect(no.status).toBe(409)
  expect(no.text).toContain('ERR_POOL_STATE')

  // đối tác chưa xác nhận: vẫn bị khoá; xác nhận trong UI thì mở khoá
  await open(s, `/vita/tender/moq-pooling/${ready}`, 'pool-detail')
  await expect(s.page.getByTestId('lock-and-po')).toBeDisabled()
  const line = s.page.locator('[data-testid="copurchase-ledger"] select').first()
  await line.selectOption('CONFIRMED')
  await expect(s.page.getByTestId('lock-and-po')).toBeEnabled({ timeout: 10_000 })
  void pending
  const d = await ok(s, 'hub.pool_detail', { pool: ready }, 'GET')
  expect(d.can_lock).toBe(true)

  await s.page.getByTestId('lock-and-po').click()
  await s.page.getByRole('alertdialog').getByRole('button').last().click()
  await toast(s.page, /Đã khoá rổ và sinh PO tổng/)
  await expect(s.page.getByTestId('lock-and-po')).toBeDisabled()
  const done = await ok(s, 'hub.pool_detail', { pool: ready }, 'GET')
  expect(done.locked).toBe(true)
  expect(done.po_reference).toBeTruthy()
  expect(done.status).toBe('PO_ISSUED')
  clean(s, 'lock pool')

  await s.page.reload()
  await expect(s.page.getByTestId('pool-status')).toContainText(/PO|khoá/i)
  await expect(s.page.getByTestId('lock-and-po')).toBeDisabled()
  const again = await ok(s, 'hub.lock_and_create_po', { pool: ready })
  expect(again.existing).toBe(true)
  expect(again.po).toBe(done.po_reference)

  // thẻ nằm đúng cột cuối của bảng kanban sau khi tải lại
  await open(s, '/vita/tender/moq-pooling', 'moq-board')
  await expect(s.page.locator(`[data-pool="${ready}"]`)).toHaveAttribute('data-status', 'PO_ISSUED')
  await expect(s.page.locator(`[data-pool="${blocked}"]`)).not.toHaveAttribute('data-status', 'PO_ISSUED')
})

test('RBAC: Thủ kho không khoá được rổ; thực tập bị 403 ở mọi API và route; CEO đọc được bảng rổ', async () => {
  const keeper = await login(KEEPER)
  const board = await ok(keeper, 'hub.pool_board', {}, 'GET')
  const target = (board.pools as Json[]).find((p) => !p.locked)
  expect(target).toBeTruthy()
  const lock = await write(keeper, 'hub.lock_and_create_po', { pool: target.name })
  expect([403, 409]).toContain(lock.status)
  if (lock.status === 403) expect(lock.text).toContain('ERR_PERMISSION_DENIED')
  await open(keeper, `/vita/tender/moq-pooling/${target.name}`, 'pool-detail')
  await expect(keeper.page.getByTestId('lock-and-po')).toBeDisabled()

  const intern = await login(INTERN)
  for (const [fn, verb] of [['control.overview', 'GET'], ['control.contract_list', 'GET'], ['replenish.demand_queue', 'GET'], ['hub.pool_board', 'GET']] as const) {
    const r = await raw(intern, M + fn, {}, verb)
    expect(r.status, fn).toBe(403)
  }
  intern.errors.length = 0
  await intern.page.goto('/vita/tender/dashboard')
  await expect(intern.page.getByTestId('forbidden-code')).toBeVisible({ timeout: 15_000 })
  await expect(intern.page.getByTestId('tender-dashboard')).toHaveCount(0)

  const ceo = await login(CEO)
  const poolsOnCeo = await read(ceo, 'hub.pool_board')
  expect(poolsOnCeo.status).toBe(200)
})

test('Module Thầu tắt: API 403 ERR_MODULE_DISABLED, route bị chặn, dữ liệu còn nguyên; bật lại thì dùng được', async () => {
  const admin = await login(ADMIN)
  const smgr = await login(SMGR)
  const flags = async (): Promise<Record<string, boolean>> => ((await raw(admin, 'vita_erp.vita_core.frappe_api.bootstrap', {}, 'GET')).msg as Json).modules as Record<string, boolean>
  const before = await flags()
  const countBefore = (await ok(smgr, 'hub.pool_board', {}, 'GET')).pools.length
  try {
    // phụ thuộc cứng: module Kanban gói thầu phải tắt trước, rồi mới tắt được mod_tender_moq
    if (before['mod_tender_kanban']) expect((await raw(admin, 'vita_erp.vita_core.frappe_api.set_module', { module: 'mod_tender_kanban', enabled: 0 })).status).toBe(200)
    expect((await raw(admin, 'vita_erp.vita_core.frappe_api.set_module', { module: 'mod_tender_moq', enabled: 0 })).status).toBe(200)
    for (const fn of ['control.overview', 'control.contract_list', 'replenish.demand_queue', 'replenish.rules_board', 'hub.pool_board']) {
      const r = await raw(smgr, M + fn, {}, 'GET')
      expect(r.status, fn).toBe(403)
      expect(r.text, fn).toContain('ERR_MODULE_DISABLED')
    }
    for (const fn of ['hub.lock_and_create_po', 'control.confirm_allocation']) {
      const r = await raw(smgr, M + fn, { pool: 'x', call_off: 'x' }, 'POST')
      expect(r.status, fn).toBe(403)
    }
    for (const path of ['/vita/tender/dashboard', '/vita/tender/contracts', '/vita/tender/replenishment', '/vita/tender/moq-pooling']) {
      await smgr.page.goto(path)
      await expect(smgr.page.getByTestId('forbidden-code')).toContainText('ERR_MODULE_DISABLED', { timeout: 15_000 })
    }
  } finally {
    // bật lại đúng những module đã bật trước đó (phụ thuộc cứng bật theo thứ tự)
    for (const m of ['mod_tender_moq', 'mod_tender_kanban']) if (before[m]) await raw(admin, 'vita_erp.vita_core.frappe_api.set_module', { module: m, enabled: 1 })
  }
  const after = await flags()
  expect(after['mod_tender_moq']).toBe(true)
  expect((await ok(smgr, 'hub.pool_board', {}, 'GET')).pools.length).toBe(countBefore)
  await open(smgr, '/vita/tender/dashboard', 'tender-dashboard')
})
