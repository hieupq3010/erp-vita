// Gap L trên dev-live thật: đơn bán lẻ theo giai đoạn, CTV/Partner + lô chi, voucher/thẻ quà tặng/sinh nhật, gói định kỳ,
// trình soạn khuyến mại, giá niêm yết. CRUD + F5 + 0 console.error + RBAC + ảnh 1440/768/390 vào reports/live_visual_proof/.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-gapL --workers=4 --reporter=dot
// Dữ liệu ghi vào SQLite dev; mọi bản ghi mới gắn TAG riêng nên chạy lại được.
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

function localIso(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}


const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `GL${Date.now().toString(36).toUpperCase()}`
const CODE_TAG = TAG.slice(0, 8) // tiền tố mã voucher bị cắt còn 8 ký tự
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const CEO = 'ceo@vita.local'
const SMGR = 'sales.mgr@vita.local'
const INTERN = 'intern@vita.local'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]
const R = 'vita_erp.modules.retail.api.retail_ops.'
const ITEM = 'NVM-NK-DT'
const MOBILE = `09${String(Date.now()).slice(-8)}`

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
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { ctx, page, errors }
  sessions.set(user, s)
  return s
}
async function raw(s: Sess, fn: string, args: Record<string, unknown> = {}): Promise<{ status: number; msg: Json; text: string }> {
  const r = await s.ctx.request.post(`${BASE}/api/method/${R}${fn}`, { data: args })
  const text = await r.text()
  let msg: Json
  try {
    msg = (JSON.parse(text) as { message?: Json }).message
  } catch {
    msg = undefined
  }
  return { status: r.status(), msg, text }
}
async function ok(s: Sess, fn: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await raw(s, fn, args)
  expect(r.status, `${fn}: ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}
async function shots(page: Page, name: string): Promise<void> {
  mkdirSync(PROOF_DIR, { recursive: true })
  await page.waitForFunction(() => (document.querySelector('.btoasts')?.children.length ?? 0) === 0, null, { timeout: 15_000 }).catch(() => undefined)
  for (const [w, h] of WIDTHS) {
    await page.setViewportSize({ width: w, height: h })
    await page.waitForTimeout(250)
    await page.screenshot({ path: join(PROOF_DIR, `gapL_${name}_${w}.png`), fullPage: false })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
}
async function customer(s: Sess): Promise<string> {
  const r = await s.ctx.request.get(`${BASE}/api/resource/Customer`, { params: { limit_page_length: '1' } })
  return ((await r.json()) as { data: { name: string }[] }).data[0]!.name
}
async function clean(s: Sess, what: string): Promise<void> {
  const own = s.errors.filter((e) => !/favicon|Failed to load resource: the server responded with a status of (401|403|404|409|422)/.test(e))
  expect(own, `${what}: lỗi console`).toEqual([])
  s.errors.length = 0
}
const L = [{ item: ITEM, qty_tui: '60' }]

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

test('1 đơn bán lẻ: lên đơn, giai đoạn, giao COD thiếu tiền thành công nợ, thu nợ, hủy và lên lại, F5', async () => {
  const s = await login(CEO)
  const { page } = s
  const cust = await customer(s)
  await page.goto('/vita/retail/orders')
  await expect(page.getByTestId('retail-orders')).toBeVisible()
  await page.getByRole('button', { name: 'Lên đơn' }).first().click()
  await page.locator('[data-field=customer]').fill(cust)
  await page.locator('[data-line-item]').first().fill(ITEM)
  await page.locator('[data-line-qty]').first().fill('0') // sai: số Túi 0
  await page.getByRole('button', { name: 'Tính thử' }).click()
  await expect(page.getByTestId('order-error')).toContainText('lớn hơn 0')
  await page.locator('[data-line-qty]').first().fill('4')
  await page.getByRole('button', { name: 'Tính thử' }).click()
  await expect(page.getByTestId('order-sim')).toContainText('Tổng')
  await shots(page, 'orders_create')
  await page.getByRole('button', { name: 'Tạo đơn' }).click()
  await expect(page.getByText(/Đã tạo đơn/)).toBeVisible()
  // mở đơn mới nhất (đầu danh sách), chuyển giai đoạn
  await page.locator('tbody tr').first().click()
  await expect(page.getByTestId('order-detail')).toContainText('Mới')
  for (const label of ['Đã xác nhận', 'Đang đóng gói', 'Đang giao']) {
    await page.getByTestId('advance').click()
    await expect(page.getByTestId('order-detail')).toContainText(label)
  }
  await page.getByTestId('deliver').click()
  await page.locator('[data-field=collected]').fill('100000')
  await page.getByTestId('deliver-confirm').click()
  await expect(page.getByTestId('order-detail')).toContainText('Đã giao')
  await expect(page.getByTestId('order-debt')).not.toContainText('Công nợ 0')
  await shots(page, 'orders_detail')
  await page.getByTestId('debt-pay').click()
  await page.locator('[data-field=debt-amount]').fill('1')
  await page.getByTestId('debt-confirm').click()
  await expect(page.getByText('Đã ghi nhận thu nợ')).toBeVisible()
  // F5 giữ dữ liệu; lọc công nợ
  await page.reload()
  await page.getByTestId('debt-filter').click()
  await expect(page.locator('tbody tr').first()).toBeVisible()
  await shots(page, 'orders_list')
  // hủy và lên đơn lại (qua UI) trên một đơn tạo bằng API
  const o = await ok(s, 'create_order', { customer: cust, lines: JSON.stringify(L), payment_mode: 'COD', shipping_fee: '0', voucher_code: '', partner_ref: '' })
  await page.goto('/vita/retail/orders')
  await page.getByRole('searchbox').or(page.getByPlaceholder(/Tìm/)).first().fill(o.name)
  await page.locator('tbody tr').first().click()
  await page.getByTestId('cancel-order').click()
  await page.locator('[data-field=reason]').selectOption('OUT_OF_STOCK')
  await page.locator('[data-field=reorder]').check()
  await page.getByTestId('cancel-confirm').click()
  await expect(page.getByText(/Đã hủy và lên đơn lại/)).toBeVisible()
  await expect(page.getByTestId('order-detail')).toContainText(`thay cho đơn ${o.name}`)
  const old = await ok(s, 'get_order', { name: o.name })
  expect(old.stage).toBe('CANCELLED')
  expect(old.replaced_by).toBeTruthy()
  // sửa đơn đã xác nhận phải qua duyệt; người đề nghị không tự duyệt
  const e = await ok(s, 'create_order', { customer: cust, lines: JSON.stringify(L), payment_mode: 'COD', shipping_fee: '0', voucher_code: '', partner_ref: '' })
  await ok(s, 'advance_order', { name: e.name, to: 'CONFIRMED' })
  const req = await ok(s, 'request_order_edit', { name: e.name, lines: JSON.stringify([{ item: ITEM, qty_tui: '5' }]), shipping_fee: '', reason: `${TAG} đổi số lượng` })
  expect(req.mode).toBe('APPROVAL')
  const self = await raw(s, 'decide_order_edit', { name: e.name, approve: 1, note: '' })
  expect(self.status).toBe(403)
  await clean(s, 'đơn bán lẻ')
})

test('2 CTV: đăng ký OTP công khai, duyệt khác người tạo, ví hoa hồng, lô chi tuần, thuế TNCN', async () => {
  const guest = await browser.newContext({ baseURL: BASE })
  const g = { ctx: guest, page: await guest.newPage(), errors: [] as string[] }
  const otp = await ok(g, 'partner_request_otp', { mobile: MOBILE })
  expect(otp.dev_code).toMatch(/^\d{6}$/)
  const bad = await raw(g, 'partner_register', { full_name: `CTV ${TAG}`, mobile: MOBILE, otp: '000000', agreed: 1 })
  expect(bad.status).toBe(422)
  const noTerms = await raw(g, 'partner_register', { full_name: `CTV ${TAG}`, mobile: MOBILE, otp: otp.dev_code, agreed: 0 })
  expect(noTerms.status).toBe(422)
  const reg = await ok(g, 'partner_register', { full_name: `CTV ${TAG}`, mobile: MOBILE, otp: otp.dev_code, agreed: 1 })
  expect(reg.status).toBe('PENDING')
  const dup = await raw(g, 'partner_register', { full_name: `CTV ${TAG}`, mobile: MOBILE, otp: otp.dev_code, agreed: 1 })
  expect([409, 422]).toContain(dup.status) // OTP đã dùng
  expect((await raw(g, 'list_partners')).status).toBe(403) // khách vãng lai không đọc được hồ sơ
  await guest.close()

  const s = await login(CEO)
  const { page } = s
  await page.goto('/vita/retail/partners')
  await page.getByPlaceholder(/Tìm/).first().fill(TAG)
  await page.locator('tbody tr').first().click()
  await expect(page.getByTestId('partner-detail')).toContainText('Chờ duyệt')
  await shots(page, 'partners')
  await page.getByTestId('partner-approve').click()
  await expect(page.getByTestId('partner-detail')).toContainText('Đang hoạt động')
  // hồ sơ ngân hàng + cam kết mẫu 08
  await page.getByLabel(/Ngân hàng/).fill('Techcombank')
  await page.getByLabel(/Số tài khoản/).fill('19031234567890')
  await page.getByLabel(/Chủ tài khoản/).fill('NGUYEN VAN A')
  await page.getByTestId('partner-save').click()
  await expect(page.getByText('Đã lưu hồ sơ')).toBeVisible()
  // đơn có CTV giao đủ -> hoa hồng vào ví
  const code = (await ok(s, 'list_partners', { search: TAG }))[0].referral_code as string
  const cust = await customer(s)
  const o = await ok(s, 'create_order', { customer: cust, lines: JSON.stringify(L), payment_mode: 'COD', shipping_fee: '0', voucher_code: '', partner_ref: code })
  for (const to of ['CONFIRMED', 'PACKING', 'SHIPPING']) await ok(s, 'advance_order', { name: o.name, to })
  const del = await ok(s, 'confirm_delivery', { name: o.name, collected: '' })
  expect(del.commission_entries).toBeGreaterThan(0)
  const again = await raw(s, 'confirm_delivery', { name: o.name, collected: '' })
  expect(again.status).toBe(409) // không giao hai lần, không ghi hoa hồng hai lần
  await page.reload()
  await page.getByPlaceholder(/Tìm/).first().fill(TAG)
  await page.locator('tbody tr').first().click()
  await expect(page.getByTestId('wallet-summary')).toContainText('Chờ chi')
  // lô chi: tạo (tới hôm nay), người tạo không tự duyệt, người khác duyệt rồi chi
  const today = localIso(new Date())
  const b = await ok(s, 'create_payout_batch', { batch_type: 'WEEKLY', period_to: today })
  expect(b.name).toBeTruthy()
  const detail = await ok(s, 'get_payout_batch', { name: b.name })
  const mine = detail.lines.find((l: Json) => String(l.full_name).includes(TAG))
  expect(mine, 'CTV mới nằm trong lô').toBeTruthy()
  expect(Number(mine.gross)).toBe(Number(mine.pit) + Number(mine.net))
  if (Number(mine.gross) >= 5_000_000) expect(Number(mine.pit)).toBe(Math.round(Number(mine.gross) / 10))
  const self = await raw(s, 'payout_batch_action', { name: b.name, action: 'approve' })
  expect(self.status).toBe(403)
  const s2 = await login('hr@vita.local')
  expect((await raw(s2, 'payout_batch_action', { name: b.name, action: 'approve' })).status).toBe(403) // HR không có quyền duyệt retail
  const admin = await login('Administrator')
  await ok(admin, 'payout_batch_action', { name: b.name, action: 'approve' })
  await page.goto('/vita/retail/payouts')
  await expect(page.getByTestId('payouts')).toBeVisible()
  await page.locator('tbody tr', { hasText: b.name }).click()
  await expect(page.getByTestId('batch-detail')).toContainText('Đã duyệt')
  await shots(page, 'payouts')
  await page.getByTestId('batch-pay').click()
  await expect(page.getByTestId('batch-detail')).toContainText('Đã chi')
  await clean(s, 'CTV')
})

test('3 voucher, thẻ quà tặng, sinh nhật', async () => {
  const s = await login(CEO)
  const { page } = s
  const cust = await customer(s)
  await page.goto('/vita/retail/vouchers')
  await page.getByTestId('gen-open').click()
  await page.locator('[data-field=prefix]').fill(CODE_TAG)
  await page.locator('[data-field=count]').fill('0')
  await page.getByTestId('voucher-save').click()
  await expect(page.getByTestId('voucher-error')).toBeVisible()
  await page.locator('[data-field=count]').fill('3')
  await page.locator('[data-field=value]').fill('10')
  await page.getByTestId('voucher-save').click()
  await expect(page.getByText('Đã sinh 3 voucher')).toBeVisible()
  await page.getByPlaceholder(/Tìm/).first().fill(CODE_TAG)
  await expect(page.locator('tbody tr')).toHaveCount(3)
  await shots(page, 'vouchers')
  // dùng voucher trên đơn: giảm đúng, dùng xong hết lượt, hủy đơn hoàn lại
  const list = await ok(s, 'list_vouchers', { search: CODE_TAG })
  const code = list[0].code as string
  const o = await ok(s, 'create_order', { customer: cust, lines: JSON.stringify(L), payment_mode: 'COD', shipping_fee: '0', voucher_code: code, partner_ref: '' })
  expect(Number(o.voucher_amount)).toBeGreaterThan(0)
  expect((await ok(s, 'list_vouchers', { search: code }))[0].status).toBe('USED')
  const reuse = await raw(s, 'create_order', { customer: cust, lines: JSON.stringify(L), payment_mode: 'COD', shipping_fee: '0', voucher_code: code, partner_ref: '' })
  expect(reuse.status).toBe(422)
  await ok(s, 'cancel_order', { name: o.name, reason: 'WRONG_ORDER', note: '', reorder: 0 })
  expect((await ok(s, 'list_vouchers', { search: code }))[0].status).toBe('ACTIVE')
  // thẻ quà tặng: số dư trừ dần
  await page.locator('[data-tab=GIFT_CARD]').click()
  await page.getByTestId('gift-open').click()
  await page.locator('[data-field=gift-value]').fill('300000')
  await page.getByTestId('voucher-save').click()
  await expect(page.getByText(/Đã tạo thẻ quà tặng/)).toBeVisible()
  const gcs = (await ok(s, 'list_vouchers', { kind: 'GIFT_CARD' })).filter((v: Json) => Number(v.balance) === 300000)
  const gc = await ok(s, 'create_order', { customer: cust, lines: JSON.stringify([{ item: ITEM, qty_tui: '1' }]), payment_mode: 'COD', shipping_fee: '0', voucher_code: gcs[0].code, partner_ref: '' })
  expect(Number(gc.voucher_amount)).toBeLessThanOrEqual(300000)
  // sinh nhật: ghi ngày, phát voucher đến hạn (idempotent trong năm)
  await page.locator('[data-tab=DOB]').click()
  await page.getByTestId('dob-open').click()
  await page.locator('[data-field=dob-customer]').fill(cust)
  const d = new Date(Date.now() + 2 * 864e5)
  await page.locator('[data-field=dob]').fill(`1990-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  await page.getByTestId('voucher-save').click()
  await expect(page.getByText('Đã lưu sinh nhật')).toBeVisible()
  await page.getByTestId('issue-bd').click()
  await expect(page.getByTestId('voucher-info')).toContainText('Đã phát')
  const second = await ok(s, 'issue_birthday_vouchers')
  expect(second.issued).toBe(0)
  await page.reload()
  await page.locator('[data-tab=BIRTHDAY]').click()
  await expect(page.locator('tbody tr').first()).toBeVisible()
  await clean(s, 'voucher')
})

test('4 gói định kỳ: tạo, bỏ qua kỳ, chạy đến hạn tạo đơn nháp một lần', async () => {
  const s = await login(CEO)
  const { page } = s
  const cust = await customer(s)
  await page.goto('/vita/retail/subscriptions')
  await page.getByRole('button', { name: 'Tạo gói' }).first().click()
  await page.locator('[data-field=title]').fill(`${TAG} gói tuần`)
  await page.locator('[data-field=customer]').fill(cust)
  await page.locator('[data-field=start]').fill(localIso(new Date()))
  await page.locator('#s-f').selectOption('WEEKLY')
  await page.locator('[data-line-item]').first().fill(ITEM)
  await page.locator('[data-line-qty]').first().fill('2')
  await page.getByTestId('sub-save').click()
  await expect(page.getByText('Đã tạo gói định kỳ')).toBeVisible()
  const row = page.locator('tbody tr', { hasText: TAG })
  await expect(row).toBeVisible()
  await shots(page, 'subscriptions')
  await page.getByTestId('run-subs').click()
  await expect(page.getByTestId('subs-info')).toContainText('Đã tạo')
  const orders = await ok(s, 'list_orders', { search: cust })
  expect(orders.length).toBeGreaterThan(0)
  const again = await ok(s, 'run_subscriptions')
  expect(again.created).toBe(0) // idempotent: kỳ đã tạo không tạo lại
  await row.getByRole('button', { name: /Bỏ qua kỳ/ }).click()
  await expect(row).toContainText('sẽ bỏ qua')
  await page.reload()
  await expect(page.locator('tbody tr', { hasText: TAG })).toContainText('sẽ bỏ qua')
  await clean(s, 'gói định kỳ')
})

test('5 trình soạn khuyến mại: xác thực, bậc tích luỹ, thử luật chồng, bật cần quyền duyệt', async () => {
  const s = await login(CEO)
  const { page } = s
  await page.goto('/vita/retail/promotions')
  await page.getByRole('button', { name: 'Soạn khuyến mại' }).first().click()
  await page.locator('[data-field=title]').fill(`${TAG} KM`)
  await page.locator('[data-field=percent]').fill('150')
  await page.getByTestId('promo-save').click()
  await expect(page.getByTestId('promo-error')).toBeVisible()
  await page.locator('[data-field=percent]').fill('8')
  await page.getByTestId('add-tier').click()
  await page.locator('[data-tier-name]').first().fill('Bạc')
  await page.locator('[data-tier-min]').first().fill('50')
  await page.getByTestId('add-tier').click()
  await page.locator('[data-tier-name]').nth(1).fill('Vàng')
  await page.locator('[data-tier-min]').nth(1).fill('50') // trùng ngưỡng: từ chối
  await page.getByTestId('promo-save').click()
  await expect(page.getByTestId('promo-error')).toContainText('tăng dần')
  await page.locator('[data-tier-min]').nth(1).fill('120')
  await page.getByTestId('promo-preview').click()
  await expect(page.getByTestId('promo-preview-result')).toContainText('Giá sau giảm')
  await shots(page, 'promotions_editor')
  await page.getByTestId('promo-save').click()
  await expect(page.getByText('Đã lưu khuyến mại')).toBeVisible()
  await page.reload()
  await page.getByPlaceholder(/Tìm/).first().fill(TAG)
  const row = page.locator('tbody tr', { hasText: TAG })
  await expect(row).toContainText('Nháp')
  const name = (await ok(s, 'list_promotions', { search: TAG })).rows[0].name as string
  // người tạo không tự bật khuyến mại của mình (SELF_APPROVAL); người có quyền duyệt khác bật được
  expect((await raw(s, 'promotion_action', { name, action: 'enable' })).status).toBe(403)
  const sm = await login(SMGR)
  expect((await raw(sm, 'promotion_action', { name, action: 'enable' })).status).toBe(403) // không có quyền duyệt
  const admin = await login('Administrator')
  await ok(admin, 'promotion_action', { name, action: 'enable' })
  await page.reload()
  await page.getByPlaceholder(/Tìm/).first().fill(TAG)
  await page.locator('[data-phase=RUNNING]').click()
  await expect(page.locator('tbody tr', { hasText: TAG })).toBeVisible()
  await page.locator('tbody tr', { hasText: TAG }).getByRole('button', { name: /^Tắt/ }).click()
  await expect(page.getByText('Đã tắt khuyến mại')).toBeVisible()
  await shots(page, 'promotions_list')
  // RBAC: trưởng phòng kinh doanh không có quyền duyệt (bật) khuyến mại
  await clean(s, 'khuyến mại')
})

test('6 sản phẩm và giá niêm yết: đổi giá có lịch sử, kiểm tra đầu vào, cần quyền đổi giá', async () => {
  const s = await login(CEO)
  const { page } = s
  const before = (await ok(s, 'list_products', { search: ITEM })).find((p: Json) => p.item === ITEM)
  const old = Math.round(Number(before.price))
  await page.goto('/vita/retail/products')
  await page.getByPlaceholder(/Tìm/).first().fill(ITEM)
  await page.locator('tbody tr', { hasText: new RegExp(`${ITEM}(?![\w-])`) }).first().click()
  await page.locator('[data-field=price]').fill('12.5')
  await page.getByTestId('price-save').click()
  await expect(page.getByTestId('price-error')).toBeVisible()
  await page.locator('[data-field=price]').fill(String(old + 1000))
  await page.locator('[data-field=price-reason]').fill(`${TAG} thử`)
  await page.getByTestId('price-save').click()
  await expect(page.getByTestId('price-detail')).toContainText(`${TAG} thử`)
  await shots(page, 'products')
  await page.reload()
  await page.getByPlaceholder(/Tìm/).first().fill(ITEM)
  await page.locator('tbody tr', { hasText: new RegExp(`${ITEM}(?![\w-])`) }).first().click()
  await expect(page.getByTestId('price-detail')).toContainText(`${TAG} thử`)
  await ok(s, 'save_price', { item: ITEM, price: String(old), reason: `${TAG} hoàn lại` }) // trả giá cũ
  const sm = await login(SMGR)
  expect((await raw(sm, 'save_price', { item: ITEM, price: '1', reason: 'x' })).status).toBe(403)
  await clean(s, 'giá niêm yết')
})

test('7 RBAC: thực tập sinh bị chặn ở server và ở route; menu Bán lẻ có các mục mới', async () => {
  const i = await login(INTERN)
  for (const fn of ['list_orders', 'list_partners', 'list_vouchers', 'list_subscriptions', 'list_products', 'list_payout_batches']) {
    expect((await raw(i, fn)).status, fn).toBe(403)
  }
  expect((await raw(i, 'create_order', { customer: 'x', lines: '[]' })).status).toBe(403)
  await i.page.goto('/vita/retail/orders')
  await expect(i.page).toHaveURL(/\/vita\/forbidden/)
  const s = await login(CEO)
  await s.page.goto('/vita/retail/orders')
  await expect(s.page.getByTestId('retail-orders')).toBeVisible()
  await s.page.setViewportSize({ width: 390, height: 844 })
  await expect(s.page.getByTestId('retail-orders')).toBeVisible()
  await s.page.setViewportSize({ width: 1440, height: 900 })
  await clean(i, 'rbac')
})
