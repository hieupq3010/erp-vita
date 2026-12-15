// Gap M trên dev-live thật: "Hôm nay" theo vai, phễu + mục tiêu, lead (trực/nhãn/kết quả), khách (nhóm/sở hữu/đề nghị sửa),
// phiếu kỹ thuật, ảnh đại diện, menu xem trước/đặt lại, khách mới trong form deal, liên kết sâu kho.
// CRUD + F5 giữ dữ liệu + RBAC + 0 console.error. Ảnh 1440/768/390 vào reports/live_visual_proof/.
//   cd frontend && BASE=http://127.0.0.1:5261 npx playwright test -c playwright.live.config.ts live-gapM --workers=4 --reporter=dot
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `GM${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const CEO = 'ceo@vita.local'
const SALES = 'sales@vita.local'
const SMGR = 'sales.mgr@vita.local'
const KEEPER = 'keeper@vita.local'
const INTERN = 'intern@vita.local'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]
// PNG 1x1 hợp lệ (byte đầu PNG thật): server nhận loại bằng byte đầu, không tin tên tệp.
const PNG_1X1 = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')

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

async function raw(s: Sess, method: string, args: Record<string, unknown> = {}): Promise<{ status: number; msg: Json; text: string }> {
  const r = await s.ctx.request.post(`${BASE}/api/method/${method}`, { data: args })
  const text = await r.text()
  let msg: Json
  try {
    msg = (JSON.parse(text) as { message?: Json }).message
  } catch {
    msg = undefined
  }
  return { status: r.status(), msg, text }
}
const ops = (fn: string): string => `vita_erp.modules.crm.api.crm_ops.${fn}`
// Lỗi trung thực có chủ đích: các lời gọi RBAC âm tính do chính spec phát ra (4xx) -> trình duyệt ghi 1 dòng console.error.
const unexpected = (s: Sess): string[] => s.errors.filter((e) => !/Failed to load resource/.test(e))

async function shots(s: Sess, name: string, path: string, ready: string): Promise<void> {
  mkdirSync(PROOF_DIR, { recursive: true })
  for (const [w, h] of WIDTHS) {
    await s.page.setViewportSize({ width: w, height: h })
    await s.page.goto(path)
    await s.page.locator(ready).first().waitFor({ timeout: 15000 })
    await s.page.locator(ready).first().scrollIntoViewIfNeeded()
    await s.page.screenshot({ path: resolve(PROOF_DIR, `gapM_${name}_${w}.png`) })
  }
  await s.page.setViewportSize({ width: 1440, height: 900 })
}

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})
test.describe.configure({ mode: 'serial' })

test.describe('Hôm nay theo vai', () => {
  test('khối hiện đúng theo quyền; người không có quyền không thấy khối của module đó', async () => {
    const sm = await login(SMGR)
    const home = await raw(sm, 'vita_erp.vita_core.shell_api.home_blocks')
    expect(home.status).toBe(200)
    const ids: string[] = home.msg.blocks.map((b: Json) => b.id)
    expect(ids.length).toBeGreaterThan(3)
    expect(home.msg.actions.length).toBeLessThanOrEqual(3)
    expect(home.msg.personas).toContain('sales')
    const intern = await login(INTERN)
    const ih = await raw(intern, 'vita_erp.vita_core.shell_api.home_blocks')
    const iids: string[] = ih.msg.blocks.map((b: Json) => b.id)
    for (const forbidden of ['deals_stalled', 'leads_unanswered', 'voucher_pending', 'payout_pending']) expect(iids).not.toContain(forbidden)
    await sm.page.goto('/vita/')
    await expect(sm.page.getByTestId('home-today-blocks')).toBeVisible()
    await expect(sm.page.getByTestId('home-actions')).toBeVisible()
    await sm.page.reload()
    await expect(sm.page.getByTestId('home-today-blocks')).toBeVisible()
    await shots(sm, 'home', '/vita/', '[data-testid="home-today-blocks"]')
    expect(unexpected(sm)).toEqual([])
  })
})

test.describe('Phễu bán hàng', () => {
  test('mục tiêu quý, bảng nhân viên, chuyển đổi, deal đứng yên; đặt mục tiêu giữ sau F5; RBAC', async () => {
    const sm = await login(SMGR)
    await sm.page.goto('/vita/crm/funnel?xem=dung_yen')
    await expect(sm.page.getByTestId('funnel-quarter')).toBeVisible()
    await expect(sm.page.getByTestId('funnel-sales')).toBeVisible()
    await expect(sm.page.getByTestId('funnel-stalled')).toBeVisible()
    await expect(sm.page.getByTestId('funnel-winrate')).toBeVisible()
    await sm.page.getByTestId('funnel-quarter').scrollIntoViewIfNeeded()
    await sm.page.locator('#tg-p').fill(SALES)
    await sm.page.locator('#tg-a').fill('950000000')
    await sm.page.getByRole('button', { name: 'Lưu mục tiêu' }).click()
    await expect(sm.page.locator('.btoast').first()).toBeVisible()
    await sm.page.reload()
    await sm.page.getByRole('button', { name: 'Toàn công ty' }).click()
    await expect(sm.page.getByTestId('funnel-sales').locator('tr', { hasText: SALES })).toContainText('950.000.000')
    await shots(sm, 'funnel', '/vita/crm/funnel', '[data-testid="funnel-quarter"]')
    // RBAC: nhân viên KD không thấy form đặt mục tiêu; API cũng từ chối
    const sa = await login(SALES)
    await sa.page.goto('/vita/crm/funnel')
    await expect(sa.page.getByTestId('funnel-quarter')).toBeVisible()
    await expect(sa.page.getByTestId('target-form')).toHaveCount(0)
    const denied = await raw(sa, ops('set_sales_target'), { sales_person: SALES, period_type: 'QUARTER', year: 2026, index: 4, amount: '1' })
    expect(denied.status).toBe(403)
    // Data Scope: số liệu của SALES không chứa nhân viên khác
    const rows = await sa.page.getByTestId('funnel-sales').locator('tbody tr').allTextContents()
    expect(rows.join(' ')).not.toContain(SMGR)
    expect(unexpected(sm)).toEqual([])
  })
})

test.describe('Lead: trực, nhãn, kết quả liên hệ', () => {
  test('nhãn + kết quả giữ sau F5; bật trực; giao tự động/chuyển lead chỉ quản lý', async () => {
    const sa = await login(SALES)
    const made = await raw(sa, 'vita_erp.modules.crm.api.crm.create_lead', { fields: JSON.stringify({ lead_name: `Lead ${TAG}`, company_name: `Cty ${TAG}`, mobile_no: '0933111222', source: 'Website' }) })
    expect(made.status, made.text).toBe(200)
    const name: string = made.msg.name
    await sa.page.goto(`/vita/crm/leads/${name}`)
    await expect(sa.page.getByTestId('lead-ops')).toBeVisible()
    await sa.page.getByLabel('Nhãn mới').fill(`nhan-${TAG}`)
    await sa.page.getByRole('button', { name: 'Thêm nhãn' }).click()
    await expect(sa.page.getByTestId('lead-tags')).toContainText(`nhan-${TAG}`)
    await sa.page.locator('#lo-r').selectOption('QUOTED')
    await sa.page.locator('#lo-t').fill(`Đã gửi báo giá ${TAG}`)
    await sa.page.getByRole('button', { name: 'Ghi kết quả' }).click()
    await expect(sa.page.getByTestId('outcome-list')).toContainText(TAG)
    await sa.page.reload()
    await expect(sa.page.getByTestId('lead-tags')).toContainText(`nhan-${TAG}`)
    await expect(sa.page.getByTestId('outcome-list')).toContainText(TAG)
    // trực: bật/tắt giữ sau F5
    const duty = sa.page.getByTestId('duty-toggle')
    await duty.click()
    await expect(duty).toHaveAttribute('aria-pressed', 'false')
    await sa.page.reload()
    await expect(sa.page.getByTestId('duty-toggle')).toHaveAttribute('aria-pressed', 'false')
    await sa.page.getByTestId('duty-toggle').click()
    await expect(sa.page.getByTestId('duty-toggle')).toHaveAttribute('aria-pressed', 'true')
    // RBAC: nhân viên không giao tự động / chuyển lead
    await expect(sa.page.getByTestId('lead-auto')).toHaveCount(0)
    expect((await raw(sa, ops('auto_assign_lead'), { name })).status).toBe(403)
    expect((await raw(sa, ops('reassign_lead'), { name, to_user: SMGR })).status).toBe(403)
    // lead không có kết quả sai: kênh/kết quả lạ bị từ chối, không để lại dòng
    const before = (await raw(sa, ops('list_lead_outcomes'), { name })).msg.length
    expect((await raw(sa, ops('log_lead_outcome'), { name, channel: 'FAX', result: 'QUOTED' })).status).toBeGreaterThanOrEqual(400)
    expect((await raw(sa, ops('list_lead_outcomes'), { name })).msg.length).toBe(before)
    // quản lý giao tự động: lead thuộc người đang trực
    const sm = await login(SMGR)
    const r = await raw(sm, ops('auto_assign_lead'), { name })
    expect(r.status, r.text).toBe(200)
    expect([SALES, SMGR]).toContain(r.msg.lead_owner)
    // Data Scope: sau khi giao đi, chỉ người nhận (hoặc quản lý) mở được lead; ảnh chụp bằng đúng người sở hữu
    const owner = await login(r.msg.lead_owner === SALES ? SALES : SMGR)
    await shots(owner, 'lead', `/vita/crm/leads/${name}`, '[data-testid="lead-ops"]')
    if (r.msg.lead_owner !== SALES) {
      const gone = await raw(sa, 'vita_erp.modules.crm.api.workspace.get_lead', { name })
      expect(gone.status).toBe(403)
    }
    expect(unexpected(sa)).toEqual([])
  })
})

test.describe('Khách: nhóm động, sở hữu, đề nghị sửa dữ liệu', () => {
  test('nhóm động chạy theo scope; đề nghị -> quản lý duyệt -> áp dụng; không tự duyệt', async () => {
    const sm = await login(SMGR)
    await sm.page.goto('/vita/crm/customers')
    await sm.page.getByTestId('ctab-segments').click()
    await expect(sm.page.getByTestId('segments')).toBeVisible()
    await sm.page.getByTestId('segment-GM Khách có deal đang mở').click()
    await expect(sm.page.getByTestId('segment-result')).toBeVisible()
    // tạo nhóm mới + xem trước + lưu; F5 còn
    await sm.page.locator('#sg-n').fill(`Nhóm ${TAG}`)
    await sm.page.getByTestId('segment-preview').click()
    await expect(sm.page.getByText(/khách khớp/)).toBeVisible()
    await sm.page.getByRole('button', { name: 'Lưu nhóm' }).click()
    await sm.page.reload()
    await sm.page.getByTestId('ctab-segments').click()
    await expect(sm.page.getByTestId(`segment-Nhóm ${TAG}`)).toBeVisible()
    await shots(sm, 'customers', '/vita/crm/customers', '[data-testid="customer-list"]')

    const sa = await login(SALES)
    const mine = await raw(sa, ops('customers_by_tab'), { tab: 'mine' })
    const cust: string = mine.msg.find((c: Json) => /^GM /.test(c.customer_name))?.name ?? mine.msg[0]?.name
    expect(cust, 'khách của SALES').toBeTruthy()
    // Data Scope: SALES không thấy khách của người khác ở tab Tất cả hơn mức scope; không có khách ngoài scope
    const all = await raw(sa, ops('customers_by_tab'), { tab: 'all' })
    expect(all.msg.length).toBeLessThanOrEqual((await raw(sm, ops('customers_by_tab'), { tab: 'all' })).msg.length)

    // chạy lại được: dọn đề nghị email còn treo của lần trước (quản lý từ chối)
    for (const old of (await raw(sm, ops('list_customer_changes'), { status: 'PENDING' })).msg as Json[]) {
      if (old.customer === cust && old.field_name === 'email_id') await raw(sm, ops('decide_customer_change'), { name: old.name, approve: 0, note: 'dọn spec' })
    }
    await sa.page.goto(`/vita/crm/customers/${encodeURIComponent(cust)}`)
    await expect(sa.page.getByTestId('customer-ops')).toBeVisible()
    await sa.page.locator('#cc-f').selectOption('email_id')
    await sa.page.locator('#cc-v').fill(`kh-${TAG.toLowerCase()}@benhvien.vn`)
    await sa.page.locator('#cc-r').fill('Khách báo đổi email liên hệ')
    await sa.page.getByRole('button', { name: 'Gửi đề nghị' }).click()
    await expect(sa.page.getByTestId('change-list')).toContainText('Chờ duyệt')
    await sa.page.reload()
    await expect(sa.page.getByTestId('change-list')).toContainText(`kh-${TAG.toLowerCase()}@benhvien.vn`)
    const pending = (await raw(sa, ops('list_customer_changes'), { status: 'PENDING' })).msg.find((c: Json) => c.new_value.startsWith(`kh-${TAG.toLowerCase()}`))
    expect(pending).toBeTruthy()
    // không tự duyệt (không có quyền approve) -> 403; dữ liệu khách chưa đổi
    expect((await raw(sa, ops('decide_customer_change'), { name: pending.name, approve: 1 })).status).toBe(403)
    // quản lý duyệt ở UI
    await sm.page.goto(`/vita/crm/customers/${encodeURIComponent(cust)}`)
    await sm.page.getByTestId(`change-approve-${pending.name}`).click()
    await expect(sm.page.getByTestId('change-list')).toContainText('Đã duyệt')
    const after = (await raw(sm, ops('list_customer_changes'), { status: 'APPROVED' })).msg.find((c: Json) => c.name === pending.name)
    expect(after.status).toBe('APPROVED')
    // đề nghị đã xử lý không duyệt lại được
    expect((await raw(sm, ops('decide_customer_change'), { name: pending.name, approve: 1 })).status).toBeGreaterThanOrEqual(400)
    expect(unexpected(sm)).toEqual([])
  })
})

test.describe('Khách mới ngay trong form deal', () => {
  test('tạo khách mới, trùng thì hỏi, chọn luôn vào deal; F5 giữ khách', async () => {
    const sa = await login(SALES)
    await sa.page.goto('/vita/crm')
    await sa.page.getByRole('button', { name: 'Thêm deal' }).first().click()
    await sa.page.getByTestId('new-customer-toggle').click()
    const nm = `Phòng khám ${TAG}`
    await sa.page.getByLabel('Tên khách hàng mới').fill(nm)
    await sa.page.getByTestId('new-customer-save').click()
    await expect(sa.page.locator('#df-cust option', { hasText: nm })).toHaveCount(1)
    await expect(sa.page.locator('#df-cust')).toHaveValue(/.+/)
    // tạo lại cùng tên -> báo trùng, không ghi
    await sa.page.getByTestId('new-customer-toggle').click()
    await sa.page.getByLabel('Tên khách hàng mới').fill(nm.toUpperCase())
    await sa.page.getByTestId('new-customer-save').click()
    await expect(sa.page.getByTestId('new-customer-dups')).toBeVisible()
    const found = await raw(sa, ops('customers_by_tab'), { tab: 'all', search: TAG })
    expect(found.msg.filter((c: Json) => c.customer_name === nm)).toHaveLength(1)
    // ảnh chụp giữ nguyên ngăn kéo đang mở (form khách mới + cảnh báo trùng) ở 3 độ rộng
    mkdirSync(PROOF_DIR, { recursive: true })
    for (const [w, h] of WIDTHS) {
      await sa.page.setViewportSize({ width: w, height: h })
      await expect(sa.page.getByTestId('new-customer-dups')).toBeVisible()
      await sa.page.screenshot({ path: resolve(PROOF_DIR, `gapM_inline_customer_${w}.png`) })
    }
    await sa.page.setViewportSize({ width: 1440, height: 900 })
    await sa.page.reload()
    expect((await raw(sa, ops('customers_by_tab'), { tab: 'mine', search: TAG })).msg.length).toBe(1)
    expect(unexpected(sa)).toEqual([])
  })
})

test.describe('Phiếu kỹ thuật', () => {
  test('tạo -> giao -> xử lý -> đóng; chỉ kỹ thuật viên được giao mới xử lý, chỉ quản lý giao và đóng', async () => {
    const sa = await login(SALES)
    const sm = await login(SMGR)
    const mine = await raw(sa, ops('customers_by_tab'), { tab: 'mine' })
    const cust: string = mine.msg[0].name
    await sa.page.goto('/vita/crm/tickets')
    await sa.page.getByTestId('ticket-new').click()
    await sa.page.getByTestId('ticket-form').getByLabel('Khách hàng (mã)').fill(cust)
    await sa.page.getByTestId('ticket-form').getByLabel('Nội dung').fill(`Hỏng bơm ${TAG}`)
    await sa.page.getByTestId('ticket-form').getByRole('button', { name: 'Tạo phiếu' }).click()
    await expect(sa.page.getByTestId('ticket-detail')).toContainText(`Hỏng bơm ${TAG}`)
    const list = (await raw(sa, ops('list_tickets'), { scope: 'all' })).msg as Json[]
    const t = list.find((x) => x.subject === `Hỏng bơm ${TAG}`)
    expect(t, 'phiếu đã lưu').toBeTruthy()
    // RBAC: nhân viên không tự giao / đóng
    expect((await raw(sa, ops('set_ticket_status'), { name: t.name, status: 'ASSIGNED', technician: SALES })).status).toBe(403)
    // quản lý giao cho SALES (UI)
    await sm.page.goto(`/vita/crm/tickets?open=${t.name}`)
    await sm.page.getByTestId('ticket-tech').fill(SALES)
    await sm.page.getByTestId('ticket-to-ASSIGNED').click()
    await expect(sm.page.getByTestId('ticket-detail')).toContainText('Đã giao')
    // kỹ thuật viên xử lý, giải pháp bắt buộc khi đã xử lý xong
    await sa.page.goto(`/vita/crm/tickets?open=${t.name}`)
    await sa.page.getByTestId('ticket-to-IN_PROGRESS').click()
    await expect(sa.page.getByTestId('ticket-detail')).toContainText('Đang xử lý')
    expect((await raw(sa, ops('set_ticket_status'), { name: t.name, status: 'RESOLVED', resolution: '' })).status).toBeGreaterThanOrEqual(400)
    await sa.page.getByLabel('Kết quả xử lý').fill(`Thay bơm ${TAG}`)
    await sa.page.getByTestId('ticket-to-RESOLVED').click()
    await expect(sa.page.getByTestId('ticket-detail')).toContainText('Đã xử lý')
    expect((await raw(sa, ops('set_ticket_status'), { name: t.name, status: 'CLOSED' })).status).toBe(403)
    await sa.page.reload()
    await expect(sa.page.getByLabel('Kết quả xử lý')).toHaveValue(`Thay bơm ${TAG}`)
    await expect(sa.page.getByTestId('ticket-to-CLOSED')).toHaveCount(0)
    await sm.page.reload()
    await sm.page.getByTestId('ticket-to-CLOSED').click()
    await expect(sm.page.getByTestId('ticket-detail')).toContainText('Đã đóng')
    // đã đóng: không đổi trạng thái nữa
    expect((await raw(sm, ops('set_ticket_status'), { name: t.name, status: 'IN_PROGRESS' })).status).toBeGreaterThanOrEqual(400)
    await shots(sm, 'tickets', '/vita/crm/tickets', '[data-testid="service-tickets"]')
    expect(unexpected(sa)).toEqual([])
    expect(unexpected(sm)).toEqual([])
  })
})

test.describe('Tài khoản và menu', () => {
  test('ảnh đại diện: tải lên, giữ sau F5, xoá; tệp giả ảnh bị từ chối', async () => {
    const s = await login(INTERN)
    await s.page.goto('/vita/account')
    await s.page.getByTestId('avatar-input').setInputFiles({ name: 'a.png', mimeType: 'image/png', buffer: PNG_1X1 })
    await expect(s.page.getByTestId('avatar-block').locator('img.bavatar-img')).toBeVisible()
    await s.page.reload()
    await expect(s.page.getByTestId('avatar-block').locator('img.bavatar-img')).toBeVisible()
    await shots(s, 'account', '/vita/account', '[data-testid="avatar-block"]')
    await s.page.getByTestId('avatar-remove').click()
    await expect(s.page.getByTestId('avatar-block').locator('img.bavatar-img')).toHaveCount(0)
    const bad = await raw(s, 'vita_erp.vita_core.shell_api.upload_avatar', { content: Buffer.from('<svg onload=alert(1)>').toString('base64') })
    expect(bad.status).toBeGreaterThanOrEqual(400)
    expect(unexpected(s)).toEqual([])
  })

  test('menu: xem trước không ghi, đặt lại một vị trí; người không phải quản trị bị từ chối', async () => {
    const ceo = await login('Administrator')
    await ceo.page.goto('/vita/admin/menu')
    await expect(ceo.page.getByTestId('menu-config')).toBeVisible()
    await ceo.page.getByTestId('menu-preview-toggle').click()
    await expect(ceo.page.getByTestId('menu-preview')).toBeVisible()
    await shots(ceo, 'menu', '/vita/admin/menu', '[data-testid="menu-config"]')
    await ceo.page.getByTestId('menu-reset-one').click()
    await ceo.page.getByRole('button', { name: 'Đặt lại', exact: true }).click()
    await expect(ceo.page.locator('.btoast').first()).toBeVisible()
    const s = await login(SALES)
    expect((await raw(s, 'vita_erp.vita_core.shell_api.reset_menu_config', {})).status).toBe(403)
    expect(unexpected(ceo)).toEqual([])
  })
})

test.describe('Liên kết sâu kho', () => {
  test('/issue/:name và /receipt/:name mở thẳng phiếu; mã không còn thì báo rõ', async () => {
    const k = await login(KEEPER)
    const q = await raw(k, 'vita_erp.modules.inventory_ops.api.wms.issue_queue', { warehouse: '' })
    const first: string | undefined = q.msg?.[0]?.name
    if (first) {
      await k.page.goto(`/vita/inventory-ops/issue/${encodeURIComponent(first)}`)
      await expect(k.page.getByTestId('issue-view')).toBeVisible()
      await expect(k.page.locator('.item[aria-pressed="true"]')).toHaveCount(1)
    }
    await k.page.goto('/vita/inventory-ops/issue/KHONG-TON-TAI')
    await expect(k.page.getByTestId('issue-view')).toBeVisible()
    await expect(k.page.getByText(/không còn trong danh sách cần giao/)).toBeVisible()
    await k.page.goto('/vita/inventory-ops/receipt/KHONG-TON-TAI')
    await expect(k.page.getByText(/không còn chờ nhận/)).toBeVisible()
    expect(unexpected(k)).toEqual([])
  })
})
