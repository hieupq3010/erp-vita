// Gap K trên dev-live thật (API 8010 + Vite 5210): 4 báo cáo kế toán (B-185..188), phiếu chi (B-180),
// đối chiếu phiếu thu + phần dư (B-171..173), webhook SePay/Casso (B-175).
// Mỗi phần: thao tác CRUD, F5 giữ dữ liệu, 0 console.error / HTTP >= 400, RBAC server-side, ảnh 1440/768/390.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-gapK --workers=4 --reporter=dot
// Dữ liệu mới gắn TAG riêng nên chạy lại được. Khóa webhook là khóa thử của dev-live (scripts/dev_live/boot.py).
import { createHmac } from 'node:crypto'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { expect, request as pwRequest, test, type Browser, type BrowserContext, type Page } from '@playwright/test'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `K${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const ACC = 'acc@vita.local'
const CEO = 'ceo@vita.local'
const INTERN = 'intern@vita.local'
const COMPANY = 'Công ty CP Novamed'
const SEPAY_KEY = 'dev-sepay-key'
const CASSO_SECRET = 'dev-casso-secret'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]
const PAY = 'vita_erp.modules.treasury.api.payments.'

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

const noOverflow = (p: Page): Promise<number> => p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
const toast = (p: Page, re: RegExp) => expect(p.getByRole('status').getByText(re).first()).toBeVisible()

async function open(s: Sess, path: string, testId: string): Promise<void> {
  s.errors.length = 0
  await s.page.goto(path)
  await expect(s.page.getByTestId(testId)).toBeVisible({ timeout: 15_000 })
}
const clean = (s: Sess, what: string): void => expect(s.errors, `${what}: console.error / HTTP >= 400`).toEqual([])

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

// ---------------------------------------------------------------------------------------------
// #2 Báo cáo kế toán
// ---------------------------------------------------------------------------------------------
test('báo cáo: 4 báo cáo mới chạy, lọc dòng, xuất CSV/Excel, F5, RBAC', async () => {
  const s = await login(ACC)
  await open(s, '/vita/accounting-reports', 'reports')
  const p = s.page
  await p.getByLabel('Công ty').fill(COMPANY)
  await p.getByLabel('Từ ngày').fill('2026-11-01')
  await p.getByLabel('Đến ngày').fill('2026-12-31')

  const run = async (label: string): Promise<void> => {
    await p.getByLabel('Báo cáo', { exact: true }).selectOption({ label })
    await p.getByRole('button', { name: 'Xem báo cáo' }).click()
    await expect(p.getByTestId('report-result').getByRole('heading', { name: label })).toBeVisible()
  }

  await run('Công nợ phải trả')
  await expect(p.getByTestId('report-totals')).toContainText('Tổng')
  await expect(p.getByTestId('report-result').getByRole('row').filter({ hasText: 'Á Châu' })).toBeVisible()
  await p.getByPlaceholder('Lọc dòng trong báo cáo…').fill('tin nghia')
  await expect(p.getByTestId('report-result').getByRole('row').filter({ hasText: 'Á Châu' })).toHaveCount(0)
  await expect(p.getByTestId('report-result').getByRole('row').filter({ hasText: 'Tín Nghĩa' })).toBeVisible()
  await shots(p, 'gapK-report-payable')

  await run('Bảng kê hóa đơn bán ra')
  await expect(p.getByTestId('report-result')).toContainText('Chưa xuất')
  await expect(p.getByTestId('report-result')).toContainText('Trả hàng')

  await run('Doanh thu bán hàng')
  await p.getByLabel('Gộp').selectOption({ label: 'Theo ngày' })
  await p.getByRole('button', { name: 'Xem báo cáo' }).click()
  await expect(p.getByTestId('report-result').getByRole('columnheader', { name: 'Số hóa đơn' })).toBeVisible()
  await expect(p.getByTestId('report-result').getByRole('columnheader', { name: 'Ngày', exact: true })).toBeVisible()
  await p.getByLabel('Gộp').selectOption({ label: 'Theo kênh' })
  await p.getByRole('button', { name: 'Xem báo cáo' }).click()
  await expect(p.getByTestId('report-result').getByRole('columnheader', { name: 'Nguồn / kênh' })).toBeVisible()
  await expect(p.getByTestId('report-result')).toContainText('Zalo')

  await run('Nhập - xuất - tồn')
  await expect(p.getByTestId('report-result')).toContainText('Kho Tổng HCM')
  await shots(p, 'gapK-report-stock')

  const [dl] = await Promise.all([p.waitForEvent('download'), p.getByTestId('report-export-xlsx').click()])
  expect(dl.suggestedFilename()).toBe('stock_movement.xlsx')
  const [dl2] = await Promise.all([p.waitForEvent('download'), p.getByTestId('report-export').click()])
  expect(dl2.suggestedFilename()).toBe('stock_movement.csv')

  await p.reload()
  await expect(p.getByTestId('reports')).toBeVisible()
  expect(await noOverflow(p)).toBeLessThanOrEqual(0)
  clean(s, 'báo cáo')

  // RBAC server-side: thực tập không có mod_accounting_reports; tham số lạ bị từ chối
  const i = await login(INTERN)
  const denied = await raw(i, 'vita_erp.modules.accounting_reports.api.reports.run_report', { name: 'payable', company: COMPANY, start: '2026-11-01', end: '2026-12-31' }, 'GET')
  expect(denied.status).toBe(403)
  const bad = await raw(s, 'vita_erp.modules.accounting_reports.api.reports.run_report', { name: 'sales_summary', company: COMPANY, start: '2026-11-01', end: '2026-12-31', group: 'bogus' }, 'GET')
  expect(bad.status).toBeGreaterThanOrEqual(400)
  expect(bad.status).toBeLessThan(500)
})

// ---------------------------------------------------------------------------------------------
// #7 Phiếu chi
// ---------------------------------------------------------------------------------------------
test('phiếu chi: lập -> gửi -> chi ngay (dưới ngưỡng), chờ duyệt, người khác duyệt, từ chối, huỷ, F5, RBAC', async () => {
  const acc = await login(ACC)
  const ceo = await login(CEO)
  const small = `NCC nhỏ ${TAG}`
  const big = `NCC lớn ${TAG}`
  const rej = `NCC từ chối ${TAG}`
  const gone = `NCC huỷ ${TAG}`

  await open(acc, '/vita/treasury/vouchers', 'payments-view')
  const p = acc.page
  const create = async (payee: string, amount: string): Promise<void> => {
    await p.getByTestId('voucher-new').click()
    const dlg = p.getByRole('dialog', { name: 'Lập phiếu chi' })
    await dlg.getByLabel('Người nhận').fill(payee)
    await dlg.getByLabel('Số tiền').fill(amount)
    await dlg.getByLabel('Nội dung chi').fill(`Kiểm thử ${TAG}`)
    await dlg.getByTestId('voucher-save').click()
    await toast(p, /Đã lập phiếu/)
    await expect(p.getByRole('row').filter({ hasText: payee })).toBeVisible()
  }
  const rowOf = (pg: Page, payee: string) => pg.getByRole('row').filter({ hasText: payee })

  // validate: số tiền 0 bị chặn ngay ở form
  await p.getByTestId('voucher-new').click()
  await p.getByRole('dialog').getByLabel('Người nhận').fill('x')
  await p.getByTestId('voucher-save').click()
  await expect(p.getByRole('alert').filter({ hasText: 'Nhập số tiền' })).toBeVisible()
  await p.getByRole('button', { name: 'Đóng' }).first().click()

  await create(small, '2000000')
  await create(big, '7000000')
  await create(rej, '8000000')
  await create(gone, '1000000')

  // dưới ngưỡng: gửi là chi ngay
  await rowOf(p, small).getByTestId('voucher-submit').click()
  await expect(rowOf(p, small)).toContainText('Đã chi')
  // từ ngưỡng: chờ duyệt, người lập không có nút Duyệt
  await rowOf(p, big).getByTestId('voucher-submit').click()
  await expect(rowOf(p, big)).toContainText('Chờ duyệt')
  await expect(rowOf(p, big).getByTestId('voucher-approve')).toHaveCount(0)
  await rowOf(p, rej).getByTestId('voucher-submit').click()
  await expect(rowOf(p, rej)).toContainText('Chờ duyệt')
  // huỷ phiếu nháp
  await rowOf(p, gone).getByTestId('voucher-cancel').click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Huỷ phiếu' }).click()
  await expect(rowOf(p, gone)).toContainText('Đã huỷ')

  // F5 giữ dữ liệu
  await p.reload()
  await expect(p.getByTestId('payments-view')).toBeVisible()
  await expect(rowOf(p, small)).toContainText('Đã chi')
  await expect(rowOf(p, big)).toContainText('Chờ duyệt')
  await shots(p, 'gapK-vouchers')
  expect(await noOverflow(p)).toBeLessThanOrEqual(0)
  clean(acc, 'phiếu chi (kế toán)')

  // API: tự duyệt phiếu của mình bị chặn ở server; trùng idempotency_key không tạo phiếu thứ hai
  const list = (await raw(acc, PAY + 'voucher_list', {}, 'GET')).msg
  const bigRow = list.items.find((r: Json) => r.payee === big)
  const self = await raw(acc, PAY + 'voucher_decide', { name: bigRow.name, approve: true, note: '' })
  expect(self.status).toBe(403)
  const k1 = await raw(acc, PAY + 'voucher_create', { book: 'QT-HCM', payee: `Idem ${TAG}`, amount: '1000', idempotency_key: `idem-${TAG}` })
  const k2 = await raw(acc, PAY + 'voucher_create', { book: 'QT-HCM', payee: `Idem ${TAG}`, amount: '1000', idempotency_key: `idem-${TAG}` })
  expect(k1.status, k1.text.slice(0, 400)).toBe(200)
  expect(k2.status, k2.text.slice(0, 600)).toBe(200)
  expect(k1.msg.name).toBe(k2.msg.name)
  expect(k2.msg.duplicate).toBe(true)
  const sub = await raw(acc, PAY + 'voucher_submit', { name: k1.msg.name })
  expect(sub.msg.status).toBe('PAID')
  const sub2 = await raw(acc, PAY + 'voucher_submit', { name: k1.msg.name })
  expect(sub2.status).toBe(409) // không chi hai lần

  // CEO duyệt: sổ quỹ ghi đúng một dòng chi
  const before = (await raw(ceo, 'vita_erp.modules.treasury.api.treasury.book_summary', { code: bigRow.book }, 'GET')).msg
  await open(ceo, '/vita/treasury/vouchers', 'payments-view')
  const c = ceo.page
  await rowOf(c, big).getByTestId('voucher-approve').click()
  await expect(rowOf(c, big)).toContainText('Đã chi')
  const after = (await raw(ceo, 'vita_erp.modules.treasury.api.treasury.book_summary', { code: bigRow.book }, 'GET')).msg
  expect(Number(before.total_out) + 7_000_000).toBe(Number(after.total_out))
  // từ chối cần lý do
  await rowOf(c, rej).getByTestId('voucher-reject').click()
  await expect(c.getByTestId('voucher-reject-confirm')).toBeDisabled()
  await c.getByLabel('Lý do từ chối').fill('Thiếu báo giá')
  await c.getByTestId('voucher-reject-confirm').click()
  await expect(rowOf(c, rej)).toContainText('Từ chối')
  await c.reload()
  await expect(rowOf(c, rej)).toContainText('Từ chối')
  await shots(c, 'gapK-vouchers-approver')
  clean(ceo, 'phiếu chi (CEO)')

  // RBAC: thực tập không đọc/lập được phiếu chi
  const i = await login(INTERN)
  expect((await raw(i, PAY + 'voucher_list', {}, 'GET')).status).toBe(403)
  expect((await raw(i, PAY + 'voucher_create', { book: 'QT-HCM', payee: 'x', amount: '1' })).status).toBe(403)
})

// ---------------------------------------------------------------------------------------------
// #8 Webhook SePay/Casso + #7 đối chiếu phiếu thu / phần dư
// ---------------------------------------------------------------------------------------------
test('webhook SePay/Casso: xác thực trước khi ghi, idempotent, tiền ra bị bỏ', async () => {
  const api = await pwRequest.newContext({ baseURL: BASE })
  const sepay = `${BASE}/api/method/${PAY}sepay_webhook`
  const casso = `${BASE}/api/method/${PAY}casso_webhook`
  const sid = Number(`9${Date.now().toString().slice(-8)}`)
  const body = { id: sid, gateway: 'Vietcombank', transactionDate: '2026-12-10 10:00:00', accountNumber: '0071000123456', content: `Thanh toan ${TAG}`, transferType: 'in', transferAmount: 3_000_000 }
  const headers = { Authorization: `Apikey ${SEPAY_KEY}`, 'Content-Type': 'application/json' }

  expect((await api.post(sepay, { data: body })).status()).toBe(400) // thiếu khóa
  expect((await api.post(sepay, { data: body, headers: { ...headers, Authorization: 'Apikey sai' } })).status()).toBe(400)
  const a = (await (await api.post(sepay, { data: body, headers })).json()).message
  expect(a).toMatchObject({ success: true, recorded: 1, duplicate: 0 })
  const b = (await (await api.post(sepay, { data: body, headers })).json()).message
  expect(b).toMatchObject({ recorded: 0, duplicate: 1 })
  const out = (await (await api.post(sepay, { data: { ...body, id: sid + 1, transferType: 'out' }, headers })).json()).message
  expect(out).toMatchObject({ received: 0 })

  const data = { id: sid, description: `Casso ${TAG}`, amount: 1_250_000, accountNumber: '0071000123456', bankAbbreviation: 'VCB', transactionDateTime: '2026-12-10 11:00:00' }
  const sign = (t: string, d: object): string =>
    createHmac('sha512', CASSO_SECRET).update(`${t}.${JSON.stringify(Object.fromEntries(Object.entries(d).sort(([x], [y]) => (x < y ? -1 : 1))))}`).digest('hex')
  const t = String(Math.floor(Date.now() / 1000))
  const cbody = { error: 0, data }
  const good = { 'X-Casso-Signature': `t=${t},v1=${sign(t, data)}`, 'Content-Type': 'application/json' }
  const old = String(Number(t) - 4000)
  expect((await api.post(casso, { data: cbody })).status()).toBe(400)
  expect((await api.post(casso, { data: { ...cbody, data: { ...data, amount: 9_999_999 } }, headers: good })).status()).toBe(400) // sửa số tiền: sai chữ ký
  expect((await api.post(casso, { data: cbody, headers: { 'X-Casso-Signature': `t=${old},v1=${sign(old, data)}`, 'Content-Type': 'application/json' } })).status()).toBe(400) // chữ ký đúng nhưng quá hạn
  const c1 = (await (await api.post(casso, { data: cbody, headers: good })).json()).message
  expect(c1).toMatchObject({ error: 0, recorded: 1 })
  const c2 = (await (await api.post(casso, { data: cbody, headers: good })).json()).message
  expect(c2).toMatchObject({ recorded: 0, duplicate: 1 })

  // sổ ghi đúng một lần mỗi giao dịch
  const s = await login(ACC)
  const events = (await raw(s, PAY + 'bank_event_list', { limit: 500 }, 'GET')).msg as { name: string }[]
  expect(events.filter((e) => e.name === `sepay-${sid}`)).toHaveLength(1)
  expect(events.filter((e) => e.name === `casso-${sid}`)).toHaveLength(1)
  await api.dispose()
})

test('đối chiếu phiếu thu: đối chiếu từng phần, sửa, bỏ, giữ phần dư, bỏ phần dư, F5, RBAC', async () => {
  // tạo phiếu thu mới qua webhook (đi đường thật), rồi đối chiếu bằng giao diện
  const api = await pwRequest.newContext({ baseURL: BASE })
  const rid = Number(`8${Date.now().toString().slice(-8)}`)
  const w = await api.post(`${BASE}/api/method/${PAY}sepay_webhook`, {
    data: { id: rid, gateway: 'Vietcombank', transactionDate: '2026-12-10 12:00:00', accountNumber: '0071000123456', content: `Khach ${TAG}`, transferType: 'in', transferAmount: 10_000_000 },
    headers: { Authorization: `Apikey ${SEPAY_KEY}`, 'Content-Type': 'application/json' },
  })
  expect(w.status()).toBe(200)
  await api.dispose()
  const name = `sepay-${rid}`

  const acc = await login(ACC)
  await open(acc, '/vita/treasury/receipts', 'receipts-view')
  const p = acc.page
  const row = p.getByRole('row').filter({ hasText: 'sepay-' }).filter({ hasText: '10.000.000' })
  await expect(row.first()).toBeVisible()
  // mở đúng phiếu vừa tạo: danh sách mới nhất trước, nên dòng đầu 10.000.000 ₫ chưa đối chiếu là phiếu này
  await row.first().getByTestId('receipt-open').click()
  const dlg = p.getByRole('dialog', { name: 'Đối chiếu phiếu thu' })
  await expect(dlg.getByTestId('receipt-remaining')).toContainText('10.000.000')

  const cand = dlg.getByRole('group', { name: 'Gợi ý hóa đơn còn nợ' }).getByRole('button').first()
  await cand.click()
  await dlg.getByLabel('Số tiền đối chiếu').fill('1000000')
  await dlg.getByTestId('alloc-add').click()
  await toast(p, /Đã đối chiếu/)
  await expect(dlg.getByTestId('receipt-remaining')).toContainText('9.000.000')
  await expect(dlg.getByTestId('alloc-row')).toHaveCount(1)

  await shots(p, 'gapK-receipt-drawer')

  // vượt số tiền còn lại bị chặn
  await cand.click()
  await dlg.getByLabel('Số tiền đối chiếu').fill('9500000')
  await dlg.getByTestId('alloc-add').click()
  await expect(dlg.getByRole('alert').filter({ hasText: 'vượt phần còn lại' })).toBeVisible()

  // sửa rồi bỏ đối chiếu
  await dlg.getByTestId('alloc-edit').click()
  await dlg.getByLabel('Số tiền mới').fill('2000000')
  await dlg.getByTestId('alloc-save').click()
  await expect(dlg.getByTestId('receipt-remaining')).toContainText('8.000.000')

  // giữ phần dư làm cọc: còn lại về 0, không đối chiếu thêm được
  await dlg.getByLabel('Xử lý phần còn lại').selectOption('DEPOSIT')
  await dlg.getByLabel('Ghi chú').fill(`Cọc ${TAG}`)
  await dlg.getByTestId('residual-hold').click()
  await expect(dlg.getByTestId('receipt-remaining')).toContainText('0 ₫')
  await expect(dlg.getByTestId('alloc-add')).toHaveCount(0)

  // F5 giữ trạng thái
  await p.reload()
  await expect(p.getByTestId('receipts-view')).toBeVisible()
  const again = (await raw(acc, PAY + 'receipt_list', {}, 'GET')).msg.items.find((r: Json) => r.name === name)
  expect(again.status).toBe('PARTIAL')
  expect(again.residual_status).toBe('DEPOSIT')
  expect(again.allocations).toHaveLength(1)
  await shots(p, 'gapK-receipts')

  // bỏ phần dư rồi bỏ đối chiếu: về chưa đối chiếu
  await raw(acc, PAY + 'receipt_release_remainder', { entry: name })
  const un = await raw(acc, PAY + 'receipt_unallocate', { name: again.allocations[0].name })
  expect(un.msg.status).toBe('UNRECONCILED')
  expect((await raw(acc, PAY + 'receipt_unallocate', { name: again.allocations[0].name })).status).toBe(409) // bỏ hai lần

  // tab webhook
  await p.getByTestId('tab-events').click()
  await expect(p.getByTestId('webhook-info')).toContainText('sepay_webhook')
  await expect(p.getByRole('row').filter({ hasText: `Khach ${TAG}` })).toBeVisible()
  await shots(p, 'gapK-bank-events')
  expect(await noOverflow(p)).toBeLessThanOrEqual(0)
  clean(acc, 'đối chiếu phiếu thu')

  // RBAC: thực tập không đọc/đối chiếu được; chứng từ không tồn tại bị từ chối
  const i = await login(INTERN)
  expect((await raw(i, PAY + 'receipt_list', {}, 'GET')).status).toBe(403)
  expect((await raw(i, PAY + 'receipt_allocate', { entry: name, ref_doctype: 'Sales Invoice', ref_name: 'X', amount: '1' })).status).toBe(403)
  const nf = await raw(acc, PAY + 'receipt_allocate', { entry: name, ref_doctype: 'Sales Invoice', ref_name: 'KHONG-CO', amount: '1000' })
  expect(nf.status).toBe(404)
  const kind = await raw(acc, PAY + 'receipt_allocate', { entry: name, ref_doctype: 'User', ref_name: 'Administrator', amount: '1000' })
  expect(kind.status).toBe(400)
})
