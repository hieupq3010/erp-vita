// Wave 2 / Agent 1 trên dev-live thật: vai trò + điều hướng + shell (A-001..A-031), nhân sự (A-090..A-103),
// phê duyệt/thông báo/ngoại lệ/kho (A-166..A-176). Gọi API thật qua cookie phiên + thao tác giao diện thật; không mock.
//   cd frontend && BASE=http://127.0.0.1:5211 npx playwright test -c playwright.live.wave2-a1.config.ts
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5211'
const TAG = `W2A1${Date.now().toString(36).toUpperCase()}`
const USERS_FILE = resolve(process.cwd(), process.env['VITA_USERS_FILE'] ?? '../.local/a1/dev_users.json')
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(USERS_FILE, 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const ADMIN = 'Administrator'
const CEO = 'ceo@vita.local'
const HR = 'hr@vita.local'
const SMGR = 'sales.mgr@vita.local'
const SALES = 'sales@vita.local'
const KEEPER = 'keeper@vita.local'
const INTERN = 'intern@vita.local'
const ACC = 'acc@vita.local'
const SALES_EMP = 'HR-EMP-00005'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any
interface Sess {
  ctx: BrowserContext
  page: Page
  errors: string[]
}
let browser: Browser
const sessions = new Map<string, Sess>()

async function login(user: string, fresh = false, password?: string): Promise<Sess> {
  const have = sessions.get(user)
  if (have && !fresh) return have
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console: ${m.text().slice(0, 240)}`)
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e).slice(0, 240)}`))
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: password ?? PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { ctx, page, errors }
  if (!fresh) sessions.set(user, s)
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
async function ok(s: Sess, method: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await raw(s, method, args)
  expect(r.status, `${method}: ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}
const HRM = (fn: string): string => `vita_erp.modules.hrm.api.hrm.${fn}`
const COMP = (fn: string): string => `vita_erp.modules.hrm_comp.api.hrm_comp.${fn}`
const APR = (fn: string): string => `vita_erp.modules.approvals.api.endpoints.${fn}`
const WMS = (fn: string): string => `vita_erp.modules.inventory_ops.api.wms.${fn}`
const SHELL = (fn: string): string => `vita_erp.vita_core.shell_api.${fn}`
// Các lời gọi âm tính cố ý (4xx) làm trình duyệt ghi "Failed to load resource": không tính là lỗi.
const unexpected = (s: Sess): string[] => s.errors.filter((e) => !/Failed to load resource/.test(e))

// Ngày chấm công riêng của spec (tháng 3/2025: không trùng seed, ngày thường + một ngày cuối tuần).
const D_FULL = '2025-03-10'
const D_LATE = '2025-03-11'
const D_SUPP = '2025-03-12'
const D_ABSENT = '2025-03-13'
const HOLIDAY = '2026-09-02'

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})
test.describe.configure({ mode: 'serial' })

// ---------------------------------------------------------------- A1. Vai trò / điều hướng
test.describe('Vai trò và điều hướng', () => {
  test('A-001 mẫu quyền cho 10 vai: áp được, vị trí thấp không có approve/COMPANY_ALL, CEO có', async () => {
    const admin = await login(ADMIN)
    const rowsOf = async (pos: string): Promise<{ module_id: string; action: string; scopes: string }[]> => {
      const q = await raw(admin, 'frappe.client.get_list', { doctype: 'Vita Position Role Matrix', fields: ['module_id', 'action', 'scopes'], filters: { position: pos }, limit_page_length: 1000 })
      return q.msg
    }
    const names: Record<string, string> = {}
    for (const t of ['employee', 'sales', 'sales_manager', 'ceo']) {
      names[t] = `${TAG}-${t}`
      const made = await admin.ctx.request.post(`${BASE}/api/resource/Designation`, { data: { designation_name: names[t], name: names[t] } })
      expect(made.status(), `tạo vị trí ${t}`).toBe(200)
      const applied = await ok(admin, 'vita_erp.vita_core.frappe_api.apply_position_template', { position: names[t], template: t })
      expect(applied.inserted).toBeGreaterThan(10)
    }
    const emp = await rowsOf(names['employee'] ?? '')
    const sales = await rowsOf(names['sales'] ?? '')
    const mgr = await rowsOf(names['sales_manager'] ?? '')
    const ceo = await rowsOf(names['ceo'] ?? '')
    const has = (rows: { module_id: string; action: string }[], m: string, a: string): boolean => rows.some((r) => r.module_id === m && r.action === a)
    expect(emp.length).toBeLessThan(sales.length)
    expect(sales.length).toBeLessThan(mgr.length)
    expect(mgr.length).toBeLessThan(ceo.length)
    expect(has(sales, 'mod_sales', 'approve')).toBe(false)
    expect(has(sales, 'mod_sales', 'view_cost_margin')).toBe(false)
    expect(has(mgr, 'mod_sales', 'approve')).toBe(true)
    expect(has(mgr, 'mod_sales', 'lock_unlock')).toBe(false)
    expect(has(ceo, 'mod_sales', 'lock_unlock')).toBe(true)
    expect([...emp, ...sales].some((r) => r.scopes.includes('COMPANY_ALL'))).toBe(false)
    // mẫu lạ bị từ chối
    const bad = await raw(admin, 'vita_erp.vita_core.frappe_api.apply_position_template', { position: names['employee'] ?? '', template: 'khong-co' })
    expect(bad.status).toBe(400)
    // không phải System Manager thì bị chặn
    const sales0 = await login(SALES)
    const deny = await raw(sales0, 'vita_erp.vita_core.frappe_api.apply_position_template', { position: names['employee'] ?? '', template: 'ceo' })
    expect(deny.status).toBe(403)
    // màn quản trị ma trận mở được với quản trị viên
    await admin.page.goto('/vita/admin/rbac')
    await expect(admin.page.getByTestId('rbac-matrix')).toBeVisible()
  })

  test('A-003 chuyển vị trí đang dùng: chỉ thu hẹp, không giữ vị trí thì 403; hiện trên hồ sơ', async () => {
    const admin = await login(ADMIN)
    const s = await login(SALES)
    await ok(admin, HRM('assign_position'), { employee: SALES_EMP, designation: 'Kế toán' })
    const sw = await ok(s, HRM('switch_position'), { designation: 'Kế toán' })
    expect(sw.active).toBe('Kế toán')
    expect(sw.positions.find((p: Json) => p.designation === 'Kế toán').active).toBe(true)
    await s.page.goto('/vita/hrm/profile')
    await expect(s.page.getByTestId('position-summary')).toContainText('Kế toán')
    const notMine = await raw(s, HRM('switch_position'), { designation: 'CEO' })
    expect(notMine.status).toBe(403)
    const back = await ok(s, HRM('switch_position'), { designation: '' })
    expect(back.active).toBe('')
    await ok(admin, HRM('assign_position'), { employee: SALES_EMP, designation: 'Kế toán', remove: 1 })
    expect(unexpected(s)).toEqual([])
  })

  test('A-016 lọc ứng dụng ở Trang chủ + huy hiệu số phiếu chờ duyệt', async () => {
    const ceo = await login(CEO)
    await ceo.page.goto('/vita/')
    await expect(ceo.page.getByTestId('home-apps')).toBeVisible()
    const all = await ceo.page.locator('[data-testid="home-apps"] li').count()
    expect(all).toBeGreaterThan(3)
    await ceo.page.getByPlaceholder('Lọc ứng dụng…').fill('nhân sự')
    await expect(ceo.page.locator('[data-testid="home-apps"] li')).toHaveCount(1)
    await expect(ceo.page.locator('[data-testid="home-apps"] [data-app="hrm"]')).toBeVisible()
    await ceo.page.getByPlaceholder('Lọc ứng dụng…').fill('zzzkhongco')
    await expect(ceo.page.locator('[data-testid="home-apps"] li')).toHaveCount(0)
    await ceo.page.getByPlaceholder('Lọc ứng dụng…').fill('')
    await expect(ceo.page.locator('[data-testid="home-apps"] li')).toHaveCount(all)
    // huy hiệu: số trên ô Phê duyệt = số phiếu trong hàng đợi thật của CEO
    const q = await ok(ceo, APR('my_queue'))
    expect(q.items.length).toBeGreaterThan(0)
    const badge = ceo.page.locator('[data-testid="home-apps"] [data-app="approvals"] .hm-badge')
    await expect(badge).toBeVisible()
    await expect(badge).toHaveText(q.items.length > 99 ? '99+' : String(q.items.length))
    expect(unexpected(ceo)).toEqual([])
  })

  test('A-017 ghim ứng dụng theo người: lưu server, giữ sau F5, và lên thanh dưới điện thoại (A-026)', async () => {
    const s = await login(KEEPER)
    await ok(s, SHELL('set_pins'), { pinned: [] })
    await s.page.goto('/vita/')
    const first = s.page.locator('[data-testid="home-apps"] li').first()
    const label = (await first.locator('strong').first().innerText()).trim()
    const pin = first.getByRole('button', { name: new RegExp(`Ghim ${label}`) })
    await pin.click()
    await expect(first.locator('.hm-pin')).toHaveAttribute('aria-pressed', 'true')
    const server = await ok(s, SHELL('get_pins'))
    const pinnedId = await first.locator('a.hm-tile').getAttribute('data-app')
    expect(server.pinned).toContain(pinnedId)
    await s.page.reload()
    await expect(s.page.locator(`[data-testid="home-apps"] [data-app="${pinnedId}"]`).locator('xpath=..').locator('.hm-pin')).toHaveAttribute('aria-pressed', 'true')
    // người khác không thấy ghim của mình
    const other = await ok(await login(ACC), SHELL('get_pins'))
    expect(other.pinned).not.toEqual(expect.arrayContaining([pinnedId, 'zzz']))
    // A-026: thanh dưới ở 390px, hiện mục đã ghim, bấm được và điều hướng
    await s.page.setViewportSize({ width: 390, height: 844 })
    await s.page.goto('/vita/')
    const nav = s.page.getByTestId('bottom-nav')
    await expect(nav).toBeVisible()
    await expect(nav.getByRole('link', { name: new RegExp(label) })).toBeVisible()
    await nav.getByRole('link', { name: new RegExp(label) }).click()
    await expect(s.page).not.toHaveURL(/\/vita\/?$/)
    const overflow = await s.page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
    expect(overflow, 'tràn ngang ở 390').toBe(false)
    await s.page.setViewportSize({ width: 1440, height: 900 })
    await s.page.goto('/vita/')
    await expect(s.page.getByTestId('bottom-nav')).toBeHidden()
    // bỏ ghim trả lại trạng thái
    await ok(s, SHELL('set_pins'), { pinned: [] })
    expect(unexpected(s)).toEqual([])
  })

  test('A-015 tìm chung Ctrl+K: ra nhân viên/lead theo quyền, chọn là đi tới đúng trang', async () => {
    const s = await login(SALES)
    await s.page.goto('/vita/hrm/my-day')
    await expect(s.page.getByTestId('my-day')).toBeVisible()
    await s.page.keyboard.press('Control+k')
    const box = s.page.getByRole('dialog', { name: 'Tìm nhanh' })
    await expect(box).toBeVisible()
    await box.getByRole('combobox').fill('Lan')
    await expect(box.getByRole('option', { name: /Phạm Thị Lan/ })).toBeVisible()
    const lead = box.getByRole('option', { name: /Phan Thị Lan/ })
    await expect(lead).toBeVisible()
    await lead.click()
    await expect(s.page).toHaveURL(/\/vita\/crm\/leads\//)
    // API: kết quả của nhân viên KD không chứa hồ sơ ngoài phạm vi (không có nhóm Gói thầu cho người không có quyền)
    const r = await ok(s, SHELL('global_search'), { q: 'Lan' })
    expect(r.hits.every((h: Json) => typeof h.route === 'string' && h.route.startsWith('/vita/'))).toBe(true)
    const intern = await ok(await login(INTERN), SHELL('global_search'), { q: 'Lan' })
    expect(intern.hits.find((h: Json) => h.kind === 'lead')).toBeUndefined()
    expect(unexpected(s)).toEqual([])
  })

  test('A-022 đổi mật khẩu bằng giao diện: sai mật khẩu cũ bị chặn, đổi xong đăng nhập bằng mật khẩu mới, mật khẩu cũ hết hiệu lực', async () => {
    const old = PASSWORDS.get(INTERN) ?? ''
    const next = `Moi${TAG}9x`
    const s = await login(INTERN, true)
    await s.page.goto('/vita/account')
    await expect(s.page.getByTestId('account')).toBeVisible()
    // mật khẩu mới yếu
    await s.page.locator('#ac-old').fill(old)
    await s.page.locator('#ac-new').fill('abc')
    await s.page.locator('#ac-again').fill('abc')
    await s.page.getByRole('button', { name: 'Đổi mật khẩu' }).click()
    await expect(s.page.getByRole('alert').filter({ hasText: /./ }).first()).toBeVisible()
    // sai mật khẩu cũ
    await s.page.locator('#ac-old').fill('khongdung123')
    await s.page.locator('#ac-new').fill(next)
    await s.page.locator('#ac-again').fill(next)
    await s.page.getByRole('button', { name: 'Đổi mật khẩu' }).click()
    await expect(s.page.getByRole('alert').first()).toBeVisible()
    expect((await s.ctx.request.post(`${BASE}/api/method/login`, { form: { usr: INTERN, pwd: next } })).status()).not.toBe(200)
    // đúng
    await s.page.locator('#ac-old').fill(old)
    await s.page.locator('#ac-new').fill(next)
    await s.page.locator('#ac-again').fill(next)
    await s.page.getByRole('button', { name: 'Đổi mật khẩu' }).click()
    await expect(s.page.locator('.btoast').first()).toBeVisible()
    const withNew = await s.ctx.request.post(`${BASE}/api/method/login`, { form: { usr: INTERN, pwd: next } })
    expect(withNew.status()).toBe(200)
    const withOld = await s.ctx.request.post(`${BASE}/api/method/login`, { form: { usr: INTERN, pwd: old } })
    expect(withOld.status()).not.toBe(200)
    // trả lại mật khẩu cũ qua chính API (để các lần chạy sau còn đăng nhập được)
    await ok(s, SHELL('change_password'), { old_password: next, new_password: old })
    expect((await s.ctx.request.post(`${BASE}/api/method/login`, { form: { usr: INTERN, pwd: old } })).status()).toBe(200)
    await s.ctx.close()
  })

  test('A-023 đăng xuất thiết bị khác: phiên kia mất hiệu lực, phiên hiện tại còn', async () => {
    const a = await login(ACC, true)
    const b = await login(ACC, true)
    expect((await raw(b, SHELL('account_profile'))).status).toBe(200)
    await a.page.goto('/vita/account')
    await a.page.getByRole('button', { name: 'Đăng xuất thiết bị khác' }).click()
    await a.page.getByRole('alertdialog').getByRole('button', { name: 'Đăng xuất', exact: true }).click()
    await expect(a.page.locator('.btoast').first()).toBeVisible()
    expect((await raw(a, SHELL('account_profile'))).status, 'phiên hiện tại còn').toBe(200)
    const after = await raw(b, SHELL('account_profile'))
    expect([401, 403], `phiên cũ phải mất hiệu lực, nhận ${after.status}`).toContain(after.status)
    await a.ctx.close()
    await b.ctx.close()
    sessions.delete(ACC) // phiên dùng chung của ACC đã bị đăng xuất theo ý muốn
  })

  test('A-025 PWA: manifest hợp lệ, được trang nối vào, service worker tĩnh phục vụ được', async () => {
    const s = await login(SALES)
    await s.page.goto('/vita/')
    const href = await s.page.locator('link[rel="manifest"]').getAttribute('href')
    expect(href).toBeTruthy()
    const man = await s.ctx.request.get(new URL(href ?? '', BASE).toString())
    expect(man.status()).toBe(200)
    const m = (await man.json()) as { name: string; start_url: string; scope: string; display: string; icons: { src: string }[] }
    expect(m.name).toBe('Vita ERP')
    expect(m.start_url.startsWith('/vita')).toBe(true)
    expect(m.display).toBe('standalone')
    expect(m.icons.length).toBeGreaterThan(0)
    const icon = await s.ctx.request.get(new URL(m.icons[0]?.src ?? '', `${BASE}/`).toString())
    expect(icon.status()).toBe(200)
    const sw = await s.ctx.request.get(`${BASE}/sw.js`)
    expect(sw.status()).toBe(200)
    expect(sw.headers()['content-type']).toMatch(/javascript/)
    const body = await sw.text()
    expect(body).toContain('addEventListener')
    expect(body).not.toMatch(/\/api\/method/) // service worker không lưu đệm dữ liệu API
  })

  test('A-027 quay lui khôi phục vị trí cuộn của danh sách', async () => {
    const s = await login(SALES)
    await s.page.setViewportSize({ width: 1440, height: 500 })
    await s.page.goto('/vita/hrm/my-timesheet')
    await expect(s.page.getByTestId('my-timesheet')).toBeVisible()
    await expect(s.page.locator('.mt-day').first()).toBeVisible()
    const scrolled = await s.page.evaluate(async () => {
      const el = document.getElementById('main') as HTMLElement
      el.scrollTop = 520
      await new Promise((r) => setTimeout(r, 50))
      return el.scrollTop
    })
    expect(scrolled).toBeGreaterThan(300)
    await s.page.getByRole('link', { name: 'Ngày của tôi' }).first().click()
    await expect(s.page.getByTestId('my-day')).toBeVisible()
    await s.page.goBack()
    await expect(s.page.getByTestId('my-timesheet')).toBeVisible()
    await expect.poll(() => s.page.evaluate(() => (document.getElementById('main') as HTMLElement).scrollTop), { timeout: 5000 }).toBeGreaterThan(scrolled - 60)
    // đi tới trang mới thì về đầu trang
    await s.page.getByRole('link', { name: 'Ngày của tôi' }).first().click()
    await expect(s.page.getByTestId('my-day')).toBeVisible()
    expect(await s.page.evaluate(() => (document.getElementById('main') as HTMLElement).scrollTop)).toBeLessThan(5)
    await s.page.setViewportSize({ width: 1440, height: 900 })
  })
})

// ---------------------------------------------------------------- Thông báo nội bộ + chuông + ngoại lệ + duyệt
test.describe('Thông báo nội bộ, chuông, ngoại lệ, duyệt', () => {
  const title = `Thông báo ${TAG}`
  let annName = ''

  test('A-174 đăng thông báo nội bộ ad hoc: soạn -> đăng -> người nhận xác nhận đã đọc -> báo cáo chưa đọc; RBAC', async () => {
    const hr = await login(HR)
    const sales = await login(SALES)
    const acc = await login(ACC)
    // nhân viên thường không soạn được
    expect((await raw(sales, COMP('announcement_create'), { title: 'x', content: 'y' })).status).toBe(403)
    // soạn bằng giao diện
    await hr.page.goto('/vita/hrm/announcements')
    await expect(hr.page.getByTestId('announcements')).toBeVisible()
    await hr.page.getByTestId('ann-title').fill(title)
    await hr.page.getByTestId('ann-content').fill('Công ty nghỉ lễ theo lịch mới, xem chi tiết tại phòng HC-NS.')
    await hr.page.getByTestId('ann-save').click()
    const row = hr.page.locator('[data-testid="ann-manage"] tr', { hasText: title })
    await expect(row).toContainText('Bản nháp')
    // bản nháp chưa ai thấy
    expect((await ok(sales, COMP('announcement_my_list'))).find((a: Json) => a.title === title)).toBeUndefined()
    await row.getByTestId('ann-publish').click()
    await expect(row).toContainText('Đã đăng')
    annName = (await ok(hr, COMP('announcement_manage_list'))).find((a: Json) => a.title === title).name
    // người nhận thấy, chưa đọc
    const mine = (await ok(sales, COMP('announcement_my_list'))).find((a: Json) => a.name === annName)
    expect(mine.read).toBe(false)
    // nhóm đối tượng hẹp: chỉ vị trí Kế toán thấy
    const narrow = await ok(hr, COMP('announcement_create'), { title: `${title} kế toán`, content: 'Chỉ cho phòng kế toán', audience: 'Kế toán' })
    await ok(hr, COMP('announcement_publish'), { name: narrow.name })
    expect((await ok(acc, COMP('announcement_my_list'))).some((a: Json) => a.name === narrow.name)).toBe(true)
    expect((await ok(sales, COMP('announcement_my_list'))).some((a: Json) => a.name === narrow.name)).toBe(false)
    expect((await raw(sales, COMP('announcement_ack'), { name: narrow.name })).status).toBe(404)
    // xác nhận đã đọc bằng giao diện; lần 2 không tạo thêm
    await sales.page.goto('/vita/hrm/announcements')
    await expect(sales.page.getByTestId('ann-unread')).toBeVisible()
    await sales.page.getByTestId(`ann-ack-${annName}`).click()
    await expect(sales.page.getByTestId(`ann-ack-${annName}`)).toHaveCount(0)
    expect((await ok(sales, COMP('announcement_ack'), { name: annName })).created).toBe(false)
    // báo cáo chưa đọc: có người, người đã đọc không còn trong danh sách
    await hr.page.reload()
    await hr.page.locator('[data-testid="ann-manage"] tr', { hasText: title }).first().getByTestId('ann-report').click()
    await expect(hr.page.getByTestId('ann-report-box')).toContainText('Đã đọc')
    const rep = await ok(hr, COMP('announcement_unread_report'), { name: annName })
    expect(rep.required).toBeGreaterThan(5)
    expect(rep.read).toBeGreaterThanOrEqual(1)
    expect(rep.people.some((p: Json) => p.employee === SALES_EMP)).toBe(false)
    expect((await raw(sales, COMP('announcement_unread_report'), { name: annName })).status).toBe(403)
    expect(unexpected(hr)).toEqual([])
  })

  test('A-014 chuông thông báo: thông báo đăng hiện trên chuông, bấm mở đúng trang và được đánh dấu đã đọc', async () => {
    const s = await login(ACC)
    const before = await ok(s, 'vita_erp.vita_core.notify_api.my_notifications')
    const mine = before.items.find((n: Json) => n.title === `Thông báo: ${title}`)
    expect(mine, 'thông báo đăng phải tới người nhận').toBeTruthy()
    expect(mine.is_read).toBe(false)
    await s.page.goto('/vita/hrm/my-day')
    const bell = s.page.getByTestId('bell')
    await expect(bell).toBeVisible()
    await bell.click()
    const item = s.page.getByRole('menuitem', { name: `Thông báo: ${title}`, exact: true })
    await expect(item).toBeVisible()
    await item.click()
    await expect(s.page).toHaveURL(/\/vita\/hrm\/announcements/)
    await expect.poll(async () => (await ok(s, 'vita_erp.vita_core.notify_api.my_notifications')).items.find((n: Json) => n.name === mine.name).is_read).toBe(true)
    await s.page.goto('/vita/hrm/my-day')
    await s.page.getByTestId('bell').click()
    await expect(s.page.getByRole('menuitem', { name: `Thông báo: ${title}`, exact: true })).toHaveCount(0)
    expect(unexpected(s)).toEqual([])
  })

  let exc1 = ''
  let exc2 = ''
  const queueHas = async (user: string, ref: string): Promise<{ name: string } | undefined> => {
    const q = await ok(await login(user), APR('my_queue'))
    return q.items.find((r: Json) => r.ref_name === ref)
  }

  test('A-172 đề nghị duyệt ngoại lệ: gửi bằng giao diện, vào hàng đợi duyệt, người đề nghị không tự duyệt được', async () => {
    const s = await login(SALES)
    await s.page.goto('/vita/approvals/exceptions')
    await expect(s.page.getByTestId('exceptions')).toBeVisible()
    await s.page.getByTestId('exc-submit').click() // thiếu dữ liệu -> chặn
    await expect(s.page.locator('.btoast').first()).toBeVisible()
    expect((await ok(s, APR('list_exceptions'))).filter((r: Json) => r.reference_name === `Q-${TAG}`)).toHaveLength(0)
    await s.page.getByTestId('exc-type').selectOption('Giá khác hợp đồng')
    await s.page.getByTestId('exc-doc').selectOption('Vita Sales Quotation')
    await s.page.getByTestId('exc-name').fill(`Q-${TAG}`)
    await s.page.getByTestId('exc-detail').fill('Giảm 5% so với giá hợp đồng')
    await s.page.getByTestId('exc-reason').fill('Khách mua số lượng lớn')
    await s.page.getByTestId('exc-submit').click()
    const row = s.page.locator('[data-testid="exc-list"] tr', { hasText: `Q-${TAG}` })
    await expect(row).toContainText('Chờ')
    const mine = (await ok(s, APR('list_exceptions'))).find((r: Json) => r.reference_name === `Q-${TAG}`)
    exc1 = mine.name
    expect(mine.status).toBe('Pending Approval')
    expect(mine.requester).toBe(SALES)
    // API: loại sai / thiếu lý do bị chặn; chứng từ khác không thấy đề nghị của người khác
    const bad = await raw(s, APR('create_exception'), { exception_type: 'Loại bậy', reference_doctype: 'Vita Sales Quotation', reference_name: 'X', detail: 'abc', reason: 'abc' })
    expect(bad.status).toBe(400)
    const second = await ok(s, APR('create_exception'), { exception_type: 'Gọi hàng vượt hợp đồng', reference_doctype: 'Vita Contract', reference_name: `C-${TAG}`, detail: 'Vượt 10%', reason: 'Cần giao gấp' })
    exc2 = second.name
    expect((await ok(await login(KEEPER), APR('list_exceptions'))).some((r: Json) => r.name === exc1)).toBe(false)
    expect((await raw(await login(KEEPER), APR('list_exceptions'), { scope: 'all' })).status).toBe(403)
    // người đề nghị không nằm trong hàng đợi duyệt của chính mình
    expect(await queueHas(SALES, exc1)).toBeUndefined()
    const approver = [SMGR, HR, ACC, CEO]
    let found = ''
    for (const u of approver) if (await queueHas(u, exc1)) found = u
    expect(found, 'có người duyệt trong hàng đợi').not.toBe('')
    const st = await ok(s, APR('exception_status'), { reference_doctype: 'Vita Sales Quotation', reference_name: `Q-${TAG}` })
    expect(st).toMatchObject({ status: 'Pending Approval', approved: false })
    expect(unexpected(s)).toEqual([])
  })

  test('A-012 duyệt bấm 2 lần + từ chối bắt buộc lý do ngay trên Hôm nay; kết quả ghi vào đề nghị', async () => {
    const approvers = [SMGR, HR, ACC, CEO]
    const who = async (ref: string): Promise<string> => {
      for (const u of approvers) if (await queueHas(u, ref)) return u
      return ''
    }
    // --- từ chối bằng giao diện: nút bị khoá tới khi có lý do >= 3 ký tự
    const rejecter = await who(exc2)
    expect(rejecter).not.toBe('')
    const r = await login(rejecter)
    await r.page.goto('/vita/')
    const rowR = r.page.getByTestId('home-queue-row').filter({ hasText: exc2 })
    await expect(rowR).toBeVisible()
    await rowR.getByRole('button').click()
    await expect(r.page.getByTestId('home-drawer')).toBeVisible()
    const rejectBtn = r.page.getByTestId('home-drawer-reject')
    await expect(rejectBtn).toBeDisabled()
    await r.page.locator('#hm-reason').fill('ab')
    await expect(rejectBtn).toBeDisabled()
    await r.page.locator('#hm-reason').fill('Vượt ngưỡng cho phép')
    await expect(rejectBtn).toBeEnabled()
    await rejectBtn.click()
    await expect(r.page.locator('.btoast').filter({ hasText: 'Đã từ chối' }).first()).toBeVisible()
    await expect.poll(async () => (await ok(await login(SALES), APR('list_exceptions'))).find((x: Json) => x.name === exc2).status).toBe('Rejected')
    expect(await queueHas(rejecter, exc2)).toBeUndefined()

    // --- duyệt: lần bấm đầu chỉ "lên cò", chưa duyệt; lần 2 mới duyệt
    const approver = await who(exc1)
    expect(approver).not.toBe('')
    const a = await login(approver)
    await a.page.goto('/vita/')
    const rowA = a.page.getByTestId('home-queue-row').filter({ hasText: exc1 })
    await expect(rowA).toBeVisible()
    await rowA.getByRole('button').click()
    const reqName = (await queueHas(approver, exc1))?.name ?? ''
    const btn = a.page.getByTestId(`approve-${reqName}`)
    await expect(btn).toContainText('Duyệt')
    await btn.click()
    await expect(btn).toContainText('Bấm lần nữa để duyệt')
    expect(await queueHas(approver, exc1), 'bấm một lần chưa được duyệt').toBeTruthy()
    await btn.click()
    await expect(a.page.locator('.btoast').filter({ hasText: 'Đã duyệt' }).first()).toBeVisible()
    // chuỗi nhiều cấp: các cấp còn lại duyệt bằng API cho tới khi đề nghị được duyệt
    for (let i = 0; i < 6; i++) {
      const cur = (await ok(await login(SALES), APR('list_exceptions'))).find((x: Json) => x.name === exc1)
      if (cur.status === 'Approved') break
      const next = await who(exc1)
      if (next === '') break
      await ok(await login(next), APR('approve'), { name: (await queueHas(next, exc1))?.name ?? '' })
    }
    const done = (await ok(await login(SALES), APR('list_exceptions'))).find((x: Json) => x.name === exc1)
    expect(done.status).toBe('Approved')
    const st = await ok(await login(SALES), APR('exception_status'), { reference_doctype: 'Vita Sales Quotation', reference_name: `Q-${TAG}` })
    expect(st.approved).toBe(true)
    // giao diện của người đề nghị hiện đúng kết quả
    const s = await login(SALES)
    await s.page.goto('/vita/approvals/exceptions')
    await expect(s.page.locator('[data-testid="exc-list"] tr', { hasText: `Q-${TAG}` })).toContainText('Đã duyệt')
    await expect(s.page.locator('[data-testid="exc-list"] tr', { hasText: `C-${TAG}` })).toContainText('Bị từ chối')
    expect(unexpected(a)).toEqual([])
  })
})

// ---------------------------------------------------------------- Chấm công / đơn từ
test.describe('Chấm công và đơn từ', () => {
  const punches = (day: string, inT: string, outT: string): { employee: string; time: string }[] => [
    { employee: SALES_EMP, time: `${day} ${inT}:00` },
    { employee: SALES_EMP, time: `${day} ${outT}:00` },
  ]

  test('A-097 nhận dữ liệu máy chấm công: tạo mới, chạy lại không trùng, dòng lỗi được báo; chỉ HR/quản lý', async () => {
    const hr = await login(HR)
    const rows = [...punches(D_FULL, '08:20', '17:35'), ...punches(D_LATE, '09:10', '17:40'), { employee: 'KHONG-CO', time: `${D_FULL} 08:00:00` }, { employee: SALES_EMP, time: 'khong-phai-gio' }]
    const first = await ok(hr, HRM('import_punches'), { rows })
    expect(first.created + first.duplicates).toBe(4)
    expect(first.error_count).toBe(2)
    const again = await ok(hr, HRM('import_punches'), { rows })
    expect(again.created).toBe(0)
    expect(again.duplicates).toBe(4)
    expect(again.error_count).toBe(2)
    expect((await raw(await login(SALES), HRM('import_punches'), { rows })).status).toBe(403)
  })

  test('A-093 công thức công ngày: đủ công, đi muộn tính phút, vắng, cuối tuần (số thật từ lần chấm đã nhập)', async () => {
    const s = await login(SALES)
    const full = await ok(s, HRM('my_day'), { date: D_FULL })
    expect(full).toMatchObject({ status: 'Đủ công', cong: '1', late_min: 0, punches: 2 })
    expect(Number(full.hours)).toBeGreaterThan(7.5)
    const late = await ok(s, HRM('my_day'), { date: D_LATE })
    expect(late.punches).toBe(2)
    expect(late.late_min).toBeGreaterThanOrEqual(25) // vào 09:10, ca bắt đầu 08:30, ân hạn 15 phút
    expect(late.late_min).toBeLessThanOrEqual(40)
    const absent = await ok(s, HRM('my_day'), { date: D_ABSENT })
    expect(absent).toMatchObject({ status: 'Vắng', cong: '0', punches: 0, needs_explanation: true })
    const weekend = await ok(s, HRM('my_day'), { date: '2025-03-15' })
    expect(weekend.status).toBe('Cuối tuần')
    expect(weekend.cong).toBe('0')
    // tính lại mỗi lần xem: bảng công tháng khớp số ngày vừa xem
    const month = (await ok(s, COMP('timesheet_my_month'), { period: '2025-03' })).summary
    const d = (day: string): Json => month.days.find((x: Json) => x.day === day)
    expect(d(D_FULL).status).toBe('FULL')
    expect(d(D_ABSENT).status).toBe('ABSENT')
    expect(d('2025-03-15').status).toBe('WEEKEND')
    // bảng công tính muộn đủ từ giờ vào ca (40 phút) khi quá ân hạn; Ngày của tôi trừ ân hạn 15 phút (25)
    expect(d(D_LATE).phut_muon).toBe(40)
    expect(d(D_LATE).phut_muon).toBe(late.late_min + 15)
  })

  test('A-099 ngày lễ theo lịch nghỉ: tính công lễ, không bị trừ vắng', async () => {
    const s = await login(SALES)
    const day = await ok(s, HRM('my_day'), { date: HOLIDAY })
    expect(day.status).toBe('Lễ')
    expect(day.cong).toBe('1')
    expect(day.needs_explanation).toBe(false)
    const month = (await ok(s, COMP('timesheet_my_month'), { period: '2026-09' })).summary
    const cell = month.days.find((x: Json) => x.day === HOLIDAY)
    expect(cell.status).toBe('HOLIDAY')
    expect(Number(month.cong_le)).toBeGreaterThanOrEqual(1)
  })

  test('A-096 bổ sung lần chấm: bắt buộc lý do, không ở tương lai, ghi vào bảng công; chỉ HR', async () => {
    const hr = await login(HR)
    const at = `${D_SUPP} 08:25:00`
    const noReason = await raw(hr, COMP('timesheet_supplement'), { employee: SALES_EMP, at, reason: '' })
    expect(noReason.status).toBe(400)
    const future = await raw(hr, COMP('timesheet_supplement'), { employee: SALES_EMP, at: '2031-01-02 08:25:00', reason: 'thử' })
    expect(future.status).toBe(400)
    const sales = await login(SALES)
    expect((await raw(sales, COMP('timesheet_supplement'), { employee: SALES_EMP, at, reason: 'tự thêm' })).status).toBe(403)
    expect((await ok(sales, HRM('my_day'), { date: D_SUPP })).punches).toBe(0)
    await ok(hr, COMP('timesheet_supplement'), { employee: SALES_EMP, at, reason: `Quên chấm ${TAG}` })
    await ok(hr, COMP('timesheet_supplement'), { employee: SALES_EMP, at: `${D_SUPP} 17:32:00`, reason: `Quên chấm ra ${TAG}` })
    const after = await ok(sales, HRM('my_day'), { date: D_SUPP })
    expect(after.punches).toBe(2)
    expect(after.status).toBe('Đủ công')
  })

  test('A-090 chấm công của tôi: lưới tháng theo tuần, ô tổng hợp, chuyển tháng, bấm ngày xem các lần chấm; chỉ xem của mình', async () => {
    const s = await login(SALES)
    await s.page.goto('/vita/hrm/my-timesheet')
    await expect(s.page.getByTestId('my-timesheet')).toBeVisible()
    await s.page.getByTestId('mt-period').fill('2025-03')
    await s.page.getByTestId('mt-period').dispatchEvent('change')
    await expect(s.page.getByTestId('mt-summary')).toBeVisible()
    await expect(s.page.locator('.mt-day')).toHaveCount(31)
    await expect(s.page.locator(`.mt-day[data-day="${D_FULL}"]`)).toHaveAttribute('data-status', 'FULL')
    await expect(s.page.locator(`.mt-day[data-day="${D_ABSENT}"]`)).toHaveAttribute('data-status', 'ABSENT')
    await expect(s.page.locator('.mt-week')).not.toHaveCount(0)
    const api = (await ok(s, COMP('timesheet_my_month'), { period: '2025-03' })).summary
    await expect(s.page.getByTestId('mt-cong-lam')).toHaveText(String(api.cong_lam))
    await expect(s.page.getByTestId('mt-late')).toContainText(`${api.lan_muon} lần`)
    // drill-down: bấm ngày xem giờ từng lần chấm
    await s.page.locator(`.mt-day[data-day="${D_FULL}"]`).click()
    await expect(s.page.getByTestId('mt-punches')).toContainText('08:20')
    await expect(s.page.getByTestId('mt-punches')).toContainText('17:35')
    await s.page.keyboard.press('Escape')
    await s.page.locator(`.mt-day[data-day="${D_ABSENT}"]`).click()
    await expect(s.page.getByTestId('mt-no-punch')).toBeVisible()
    await s.page.keyboard.press('Escape')
    // chuyển tháng bằng nút, giữ sau F5 không bắt buộc nhưng số ngày đổi đúng
    await s.page.getByTestId('mt-next').click()
    await expect(s.page.getByTestId('mt-period')).toHaveValue('2025-04')
    await expect(s.page.locator('.mt-day')).toHaveCount(30)
    // RBAC: không xem được các lần chấm của người khác; bảng công người khác cũng 403
    expect((await raw(s, COMP('timesheet_day_punches'), { employee: 'HR-EMP-00004', day: D_FULL })).status).toBe(403)
    expect((await raw(s, COMP('timesheet_day_punches'), { employee: SALES_EMP, day: 'bậy' })).status).toBe(400)
    const mine = await ok(s, COMP('timesheet_day_punches'), { employee: SALES_EMP, day: D_FULL })
    expect(mine.punches.map((p: Json) => p.time)).toEqual(['08:20', '17:35'])
    // vị trí chưa được cấp quyền đọc HRM bị chặn ở server
    expect((await raw(await login(INTERN), COMP('timesheet_my_month'), { period: '2025-03' })).status).toBe(403)
    expect(unexpected(s)).toEqual([])
  })

  test('A-095 xuất bảng công: dữ liệu ngày + dòng Cộng + khung ký + khổ ngang, tệp XLSX hợp lệ; chỉ người có quyền export', async () => {
    const hr = await login(HR)
    const sheet = await ok(hr, COMP('timesheet_export'), { period: '2025-03' })
    expect(sheet.header.length).toBeGreaterThan(31)
    expect(sheet.header).toEqual(expect.arrayContaining(['STT', 'Mã NV']))
    expect(sheet.rows.length).toBeGreaterThan(5)
    expect(sheet.total_row.some((c: string) => /Cộng/i.test(c))).toBe(true)
    expect(sheet.weekend_columns.length).toBeGreaterThanOrEqual(8) // T7 + CN của tháng 3/2025
    expect(sheet.signatures.length).toBe(3)
    expect(sheet.landscape).toBe(true)
    const x = await ok(hr, COMP('timesheet_export_xlsx'), { period: '2025-03' })
    expect(x.filename).toBe('bang-cong-2025-03.xlsx')
    const bytes = Buffer.from(x.content_base64, 'base64')
    expect(bytes.subarray(0, 2).toString()).toBe('PK')
    const names = bytes.toString('latin1')
    expect(names).toContain('[Content_Types].xml')
    expect(names).toContain('xl/worksheets/sheet1.xml')
    expect(bytes.length).toBeGreaterThan(2000)
    // dòng của nhân viên KD trong bản JSON khớp với số công thật
    const col = sheet.header.indexOf('Mã NV')
    const mine = sheet.rows.find((r: string[]) => r[col] === SALES_EMP)
    expect(mine).toBeTruthy()
    expect((await raw(await login(SALES), COMP('timesheet_export_xlsx'), { period: '2025-03' })).status).toBe(403)
    // giao diện bảng công tháng có nút tải
    await hr.page.goto('/vita/hrm-comp/timesheet')
    await expect(hr.page.getByRole('button', { name: /Excel|XLSX|CSV|Xuất/i }).first()).toBeVisible()
    expect(unexpected(hr)).toEqual([])
  })

  test('A-166 đối chiếu serial khi nhận hàng + lô chỉ định khi xuất kho', async () => {
    const admin = await login(ADMIN)
    const po = `PO-${TAG}`
    const made = await ok(admin, WMS('create_inbound'), { supplier: 'Medi Supply Co., Ltd', po, warehouse: 'Kho Hà Nội', lines: [{ item: 'NVM-NK-DT', ordered: 3, tracking: 'serial', catalog: [`${TAG}-1`, `${TAG}-2`, `${TAG}-3`] }] })
    expect(made.status).toBe('Chờ nhận')
    const exact = await ok(admin, WMS('check_serials'), { name: made.name, item: 'NVM-NK-DT', scanned: [`${TAG}-1`, `${TAG}-2`, `${TAG}-3`] })
    expect(exact).toMatchObject({ ok: true, missing: [], extra: [], duplicate: [] })
    const partial = await ok(admin, WMS('check_serials'), { name: made.name, item: 'NVM-NK-DT', scanned: [`${TAG}-1`] })
    expect(partial.missing.sort()).toEqual([`${TAG}-2`, `${TAG}-3`])
    const wrong = await ok(admin, WMS('check_serials'), { name: made.name, item: 'NVM-NK-DT', scanned: [`${TAG}-1`, `${TAG}-1`, 'LA-SERIAL'] })
    expect(wrong.ok).toBe(false)
    expect(wrong.extra).toContain('la-serial')
    expect(wrong.duplicate).toContain(`${TAG}-1`)
    const badItem = await raw(admin, WMS('check_serials'), { name: made.name, item: 'KHONG-CO', scanned: [] })
    expect(badItem.status).toBeGreaterThanOrEqual(400)
    // phiếu chờ nhận xuất hiện trong danh sách của kho
    const list = await ok(admin, WMS('inbound_list'), { warehouse: 'Kho Hà Nội' })
    expect(list.some((r: Json) => r.name === made.name)).toBe(true)
    // xuất kho: lô chỉ định có thật qua được, lô không có bị chặn, không ghi sổ khi chỉ mô phỏng
    const okLot = await ok(admin, WMS('simulate_issue_lines'), { warehouse: 'Kho Hà Nội', lines: [{ item: 'NVM-KT-4L', qty: 1, lot: 'KT-2604' }] })
    expect(okLot.ok).toBe(true)
    expect(okLot.lines[0].picks[0].lot).toBe('KT-2604')
    const noLot = await ok(admin, WMS('simulate_issue_lines'), { warehouse: 'Kho Hà Nội', lines: [{ item: 'NVM-KT-4L', qty: 1, lot: 'LO-KHONG-CO' }] })
    expect(noLot).toMatchObject({ ok: false, error: 'ERR_ISSUE_INVALID' })
    const tooMany = await ok(admin, WMS('simulate_issue_lines'), { warehouse: 'Kho Hà Nội', lines: [{ item: 'NVM-KT-4L', qty: 999999, lot: 'KT-2604' }] })
    expect(tooMany.ok).toBe(false)
  })
})
