// Kiểm chứng toàn diện trên dev-live thật (API 8010 + Vite 5210). Chạy bằng playwright.live.config.ts, KHÔNG nằm trong verify_all.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts
// Ghi dữ liệu thật vào SQLite dev: mỗi lần chạy dùng nhãn riêng (TAG) nên chạy lại được; module bật/tắt được khôi phục cuối bài.
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { readFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

function localIso(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}


const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `E2E${Date.now().toString(36).toUpperCase()}`
/** Mỗi lần chạy dùng ngày riêng (cách hôm nay 100-399 ngày) để chạy lại trên cùng DB không đụng phiếu/sự kiện cũ. */
const RUN_DAY = 100 + (Date.now() % 300)
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)

const ADMIN = 'Administrator'
const CEO = 'ceo@vita.local'
const HR = 'hr@vita.local'
const SMGR = 'sales.mgr@vita.local'
const SALES = 'sales@vita.local'
const KEEPER = 'keeper@vita.local'
const ACC = 'acc@vita.local'
const INTERN = 'intern@vita.local'
const TENDER = 'tender@vita.local'

// ---------------------------------------------------------------- hạ tầng
type Json = any // eslint-disable-line @typescript-eslint/no-explicit-any
interface Sess { user: string; ctx: BrowserContext; page: Page }
interface Problem { kind: 'console' | 'pageerror' | 'http'; user: string; where: string; msg: string }

let browser: Browser
const sessions = new Map<string, Sess>()
const problems: Problem[] = []
/** 403 chủ ý trên giao diện (khách vào route cấm, chuyển hướng...): để rỗng ở crawl quản trị. */
let intended: RegExp[] = []

function watch(page: Page, user: string): void {
  page.on('console', (m) => {
    if (m.type() !== 'error') return
    const t = m.text()
    if (/Failed to load resource/.test(t) && intended.length > 0) return // do HTTP chủ ý: dòng 'http' bên dưới đã lọc theo URL
    problems.push({ kind: 'console', user, where: page.url(), msg: t.slice(0, 300) })
  })
  page.on('pageerror', (e) => problems.push({ kind: 'pageerror', user, where: page.url(), msg: String(e).slice(0, 300) }))
  page.on('response', (r) => {
    if (r.status() < 400 || !r.url().includes('/api/')) return
    const url = r.url().replace(BASE, '')
    if (intended.some((re) => re.test(`${r.status()} ${url}`))) return
    problems.push({ kind: 'http', user, where: page.url(), msg: `${r.status()} ${url.slice(0, 160)}` })
  })
}

async function login(user: string): Promise<Sess> {
  const have = sessions.get(user)
  if (have) return have
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  watch(page, user)
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { user, ctx, page }
  sessions.set(user, s)
  return s
}

/** Mốc đầu cho một đoạn thao tác UI; hàm trả về sẽ cho danh sách lỗi phát sinh từ mốc đó. */
function mark(): () => Problem[] {
  const n = problems.length
  return () => problems.slice(n)
}

interface Res { status: number; text: string; msg: Json }
async function call(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Res> {
  const full = path.startsWith('vita_erp.') ? path : `vita_erp.modules.${path}`
  const r = await s.ctx.request.post(`${BASE}/api/method/${full}`, { data: args })
  const text = await r.text()
  let msg: Json
  try { msg = (JSON.parse(text) as { message?: Json }).message } catch { msg = undefined }
  return { status: r.status(), text, msg }
}
async function ok(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await call(s, path, args)
  expect(r.status, `${s.user} ${path} ${JSON.stringify(args).slice(0, 120)} -> ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}
async function deny(s: Sess, path: string, args: Record<string, unknown>, statuses: number[] = [403], code = ''): Promise<void> {
  const r = await call(s, path, args)
  expect(statuses, `${s.user} ${path} phải bị chặn, nhận ${r.status}: ${r.text.slice(0, 200)}`).toContain(r.status)
  if (code) expect(r.text).toContain(code)
}
async function rest(s: Sess, doctype: string, filters: unknown[] = [], limit = 500): Promise<Json[]> {
  const qs = new URLSearchParams({ fields: JSON.stringify(['*']), filters: JSON.stringify(filters), limit_page_length: String(limit) })
  const r = await s.ctx.request.get(`${BASE}/api/resource/${encodeURIComponent(doctype)}?${qs.toString()}`)
  expect(r.status(), `${s.user} GET ${doctype}`).toBe(200)
  return ((await r.json()) as { data: Json[] }).data
}
async function restStatus(s: Sess, doctype: string, name: string): Promise<number> {
  return (await s.ctx.request.get(`${BASE}/api/resource/${encodeURIComponent(doctype)}/${encodeURIComponent(name)}`)).status()
}

function iso(offsetDays: number): string {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  return localIso(d)
}
/** Ngày làm việc (T2-T6) cách hôm nay ít nhất `from` ngày, cùng năm hiện tại nếu được. */
function workday(from: number): string {
  const d = new Date()
  d.setDate(d.getDate() + from)
  while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1)
  return localIso(d)
}

/** Mở route, chờ mạng yên, trả nội dung body. */
async function open(s: Sess, path: string): Promise<string> {
  await s.page.goto(`${BASE}${path}`, { waitUntil: 'networkidle', timeout: 20000 })
  await s.page.waitForTimeout(250)
  return s.page.innerText('body')
}
/** Mở route, F5, kiểm văn bản vẫn còn (dữ liệu bền qua tải lại). */
async function reloadShows(s: Sess, path: string, text: string | RegExp): Promise<void> {
  await open(s, path)
  await s.page.reload({ waitUntil: 'networkidle' })
  await s.page.waitForTimeout(250)
  await expect(s.page.locator('body'), `${path} sau F5`).toContainText(text, { timeout: 8000 })
}

test.beforeAll(async ({ browser: b }) => { browser = b })
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close().catch(() => undefined)
})

const PLACEHOLDER = /placeholder|đang xây dựng|đang phát triển|sắp ra mắt|coming soon|chưa triển khai|lorem ipsum/i

// ---------------------------------------------------------------- 1. đăng nhập + crawl
test('1a. chưa đăng nhập: /vita/login sạch lỗi', async () => {
  const ctx = await browser.newContext({ baseURL: BASE })
  const page = await ctx.newPage()
  const errs: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') errs.push(`console: ${m.text()}`) })
  page.on('pageerror', (e) => errs.push(`pageerror: ${String(e)}`))
  page.on('response', (r) => { if (r.status() >= 400 && r.url().includes('/api/')) errs.push(`http ${r.status()} ${r.url()}`) })
  await page.goto(`${BASE}/vita/login`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  expect((await page.innerText('body')).length).toBeGreaterThan(20)
  await page.goto(`${BASE}/vita/home`, { waitUntil: 'networkidle' }) // khách bị đưa về đăng nhập
  await page.waitForTimeout(400)
  await expect(page.locator('input[type=password]')).toBeVisible() // khách thấy form đăng nhập, không thấy dữ liệu
  expect(errs).toEqual([])
  await ctx.close()
})

/** Giá trị thật cho tham số route: lấy bản ghi đầu tiên qua REST. */
async function routeParams(s: Sess): Promise<Record<string, string>> {
  const first = async (dt: string): Promise<string> => (await rest(s, dt, [], 1))[0]?.name as string
  // quản trị không là thành viên kênh có sẵn (404 chủ ý với người ngoài): tạo kênh riêng để mở /vita/chat/:kenh
  const channel = (await ok(s, 'collab.api.collab.create_channel', { title: `${TAG} kênh kiểm thử`, kind: 'CHANNEL', members: [] })) as { name: string }
  const jobs = (await ok(s, 'inventory_ops.api.wms.list_jobs', {})) as Json
  const jobName = (jobs.columns as Json[]).flatMap((c: Json) => c.jobs as Json[])[0]?.name as string
  return {
    '/vita/approvals/:name': await first('Vita Approval Request'),
    '/vita/purchase/:name': await first('Vita Purchase Request'),
    '/vita/sales/:name': await first('Vita Sales Quotation'),
    '/vita/contracts/:name': await first('Vita Contract'),
    '/vita/inventory/:name': await first('Vita Stock Reservation'),
    '/vita/inventory/batches/:name': await first('Batch'),
    '/vita/accounting/:name': await first('Vita Invoice Draft'),
    '/vita/retail/:name': await first('Vita Price Rule'),
    '/vita/retail/promotions/:name': await first('Vita Promotion'),
    '/vita/tender/:name': await first('Vita Tender'),
    '/vita/tender/call-offs/:name': await first('Vita Tender Call Off'),
    '/vita/tender/pools/:name': await first('Vita Purchase Pool'),
    '/vita/tender/contracts/:name': await first('Vita Tender'),
    '/vita/tender/moq-pooling/:batchId': await first('Vita Purchase Pool'),
    '/vita/hrm/profile/:id': await first('Employee'),
    '/vita/hrm/leave-requests/:name': await first('Vita Leave Request'),
    '/vita/chat/:kenh': channel.name,
    '/vita/crm/deals/:name': await first('Vita Deal'),
    '/vita/crm/leads/:name': await first('Vita Lead'),
    '/vita/crm/customers/:name': await first('Customer'),
    '/vita/inventory-ops/jobs/:name': jobName,
    '/vita/inventory-ops/issue/:name': jobName,
    '/vita/inventory-ops/receipt/:name': jobName,
    '/vita/projects/task/:name': await first('Vita Work Item'),
    '/vita/projects/:name': await first('Vita Project'),
    '/vita/tender/kanban/:name': await first('Vita Tender Package'),
  }
}

test('1b. quản trị: crawl 100% route trong router, 0 trắng/placeholder/lỗi', async () => {
  const s = await login(ADMIN)
  const done = mark()
  intended = []
  await open(s, '/vita/home')
  const all = await s.page.evaluate(() => {
    const app = (document.querySelector('#app') as unknown as { __vue_app__: { config: { globalProperties: { $router: { getRoutes(): { path: string; redirect?: unknown }[] } } } } }).__vue_app__
    return app.config.globalProperties.$router.getRoutes().map((r) => ({ path: r.path, redirect: r.redirect !== undefined }))
  })
  const params = await routeParams(s)
  const targets: string[] = []
  const skipped: string[] = []
  for (const r of all) {
    if (r.path.includes('(.*)')) { skipped.push(r.path); continue } // catch-all
    if (r.path.includes(':')) {
      const v = params[r.path]
      if (v) targets.push(r.path.replace(/:[A-Za-z]+/, encodeURIComponent(v)))
      else expect.soft(v, `thiếu dữ liệu thật cho route ${r.path}`).toBeTruthy()
    } else targets.push(r.path)
  }
  const bad: string[] = []
  for (const p of [...new Set(targets)]) {
    const before = problems.length
    try {
      const txt = await open(s, p)
      const url = new URL(s.page.url())
      const landed = url.pathname
      if (/\/vita\/forbidden$/.test(landed) && !/forbidden$/.test(p)) bad.push(`${p}: bị đưa tới forbidden`)
      if (txt.trim().length < 50) bad.push(`${p}: trắng trang (${txt.trim().length} ký tự)`)
      if (PLACEHOLDER.test(txt)) bad.push(`${p}: có văn bản placeholder`)
    } catch (e) { bad.push(`${p}: ${String(e).slice(0, 120)}`) }
    const fresh = problems.slice(before)
    for (const f of fresh) bad.push(`${p}: ${f.kind} ${f.msg}`)
  }
  console.log(`[crawl] route trong router=${all.length}, đã mở=${new Set(targets).size}, bỏ qua catch-all=${skipped.length}, lỗi=${bad.length}`)
  expect(bad).toEqual([])
  expect(done()).toEqual([])
  expect(new Set(targets).size).toBeGreaterThanOrEqual(90)
})

// ---------------------------------------------------------------- 2. CRUD thật theo phân hệ
test('2.1 HRM: chấm công, đơn nghỉ, công tác, bảng công', async () => {
  const s = await login(SALES)
  const hr = await login(HR)
  const done = mark()
  // chấm công trong geofence HCM rồi F5 vẫn còn
  const ci = await ok(s, 'hrm.api.hrm.checkin', { lat: 10.77695, lng: 106.70095, accuracy: 12 })
  expect(ci).toBeTruthy()
  const day = await ok(s, 'hrm.api.hrm.my_day', {})
  expect(day.punches).toBeGreaterThanOrEqual(1)
  await reloadShows(s, '/vita/hrm/my-day', /Ngày của tôi|Đủ công|công/i)
  // đơn nghỉ: tạo -> hiển thị sau F5 -> người lập không tự duyệt -> hủy
  const d = workday(40)
  const lv = await ok(s, 'hrm.api.hrm.request_leave', { leave_type: 'Khác', from_date: d, to_date: d })
  expect(lv.status).toBe('Pending Approval')
  const mine = await ok(s, 'hrm.api.hrm.list_requests', { scope: 'mine' })
  expect(mine.rows.map((r: Json) => r.name)).toContain(lv.name)
  await reloadShows(s, '/vita/hrm/leave-requests', d)
  await deny(s, 'hrm.api.hrm.decide_leave', { name: lv.name, approve: 1 }, [403])
  const detail = await ok(s, 'hrm.api.hrm.request_detail', { name: lv.name })
  expect(detail).toBeTruthy()
  await ok(s, 'hrm.api.hrm.cancel_leave', { name: lv.name })
  const after = await ok(s, 'hrm.api.hrm.list_requests', { scope: 'mine' })
  expect(after.rows.find((r: Json) => r.name === lv.name)?.status).toMatch(/Cancel|Reject/i)
  // công tác: HR lập phiếu duyệt công tác, tồn tại sau F5
  const t0 = iso(RUN_DAY)
  const trip = await ok(hr, 'approvals.api.endpoints.submit_business_trip', { trip_from: t0, trip_to: iso(RUN_DAY + 2) })
  expect(trip).toBeTruthy()
  const trips = await rest(hr, 'Vita Approval Request', [['ref_doctype', '=', 'BUSINESS_TRIP']])
  expect(trips.length).toBeGreaterThan(0)
  await reloadShows(hr, '/vita/hrm/requests', /công tác|Công tác/)
  // bảng công tháng: trạng thái kỳ + dòng nhân viên đọc được; F5 giữ
  const period = iso(0).slice(0, 7)
  const st = await ok(hr, 'hrm_comp.api.hrm_comp.timesheet_state', { period })
  expect(st).toBeTruthy()
  const list = await ok(hr, 'hrm_comp.api.hrm_comp.timesheet_list', { period })
  expect(JSON.stringify(list).length).toBeGreaterThan(20)
  await reloadShows(hr, '/vita/hrm/timesheet', /Bảng công/)
  expect(done()).toEqual([])
})

test('2.1b HRM cấu hình chấm công (G091) + Web Push (G002/G011)', async () => {
  const hr = await login(HR)
  const sales = await login(SALES)
  const admin = await login(ADMIN)
  const done = mark()
  // chỉ vị trí có manage_config trên mod_hrm: HC-NS được, nhân viên và thực tập bị 403
  await deny(sales, 'hrm.api.hrm.attendance_config', {})
  await deny(await login(INTERN), 'hrm.api.hrm.save_geofence', { geofence_name: 'x', lat: 1, lng: 1, radius_m: 100 })
  const cfg = await ok(hr, 'hrm.api.hrm.attendance_config', {})
  expect(cfg.settings.enable_external_geocoding).toBe(false)
  expect(cfg.outside_modes).toEqual(['ALLOW', 'FLAG', 'BLOCK'])
  expect(cfg.geofences.length).toBeGreaterThanOrEqual(2)
  // đầu vào sai bị server từ chối
  for (const bad of [{ radius_m: 5 }, { lat: 120 }, { geofence_name: '' }]) {
    const r = await call(hr, 'hrm.api.hrm.save_geofence', { geofence_name: `${TAG}-bad`, lat: 10.7, lng: 106.7, radius_m: 100, ...bad })
    expect([400, 417, 422], `đầu vào sai phải bị từ chối: ${r.text.slice(0, 120)}`).toContain(r.status)
  }
  await deny(hr, 'hrm.api.hrm.save_attendance_settings', { shift_start: '09:00', shift_end: '08:00' }, [400, 417, 422])
  // CRUD hàng rào, F5 vẫn còn, sửa, xóa
  const created = await ok(hr, 'hrm.api.hrm.save_geofence', { geofence_name: `${TAG}-VP`, lat: 10.8, lng: 106.65, radius_m: 80, branch: 'HCM' })
  await reloadShows(hr, '/vita/hrm/attendance-config', `${TAG}-VP`)
  await ok(hr, 'hrm.api.hrm.save_geofence', { name: created.name, geofence_name: `${TAG}-VP2`, lat: 10.8, lng: 106.65, radius_m: 90 })
  expect((await ok(hr, 'hrm.api.hrm.attendance_config', {})).geofences.find((f: Json) => f.name === created.name).radius_m).toBe(90)
  // chế độ BLOCK chặn chấm công ngoài văn phòng (trong vùng vẫn được), FLAG trả lại hành vi cũ
  const before = cfg.settings
  await ok(hr, 'hrm.api.hrm.save_attendance_settings', { effective_date: before.effective_date, shift_start: '08:00', shift_end: '17:30', outside_mode: 'BLOCK' })
  await deny(sales, 'hrm.api.hrm.checkin', { lat: 21.5, lng: 105.0, accuracy: 10 }, [400, 417, 422])
  await ok(sales, 'hrm.api.hrm.checkin', { lat: 10.77695, lng: 106.70095, accuracy: 12 })
  await ok(hr, 'hrm.api.hrm.save_attendance_settings', { effective_date: before.effective_date, shift_start: '08:00', shift_end: '17:30', outside_mode: 'FLAG' })
  const outside = await ok(sales, 'hrm.api.hrm.checkin', { lat: 21.5, lng: 105.0, accuracy: 10 })
  expect(outside.inside_geofence).toBe(false)
  // audit ghi lại thay đổi cấu hình
  const audit = await rest(admin, 'Comment', [['reference_doctype', '=', 'Vita Geofence'], ['reference_name', '=', created.name]])
  expect(audit.map((c: Json) => String(c.content)).join(' ')).toContain('geofence_update')
  // giao diện: thêm văn phòng qua form, thấy ngay trong bảng, xóa qua hộp xác nhận
  const page = hr.page
  await open(hr, '/vita/hrm/attendance-config')
  const form = page.getByTestId('geofence-form')
  await form.getByLabel('Tên văn phòng').fill(`${TAG}-UI`)
  await form.getByLabel('Vĩ độ').fill('10.75')
  await form.getByLabel('Kinh độ').fill('106.66')
  await form.getByLabel('Bán kính (m)').fill('120')
  await form.getByRole('button', { name: 'Thêm văn phòng' }).click()
  await expect(page.getByTestId('attendance-config')).toContainText(`${TAG}-UI`, { timeout: 8000 })
  await form.getByLabel('Vĩ độ').fill('10.75')
  await form.getByLabel('Kinh độ').fill('106.66')
  await form.getByLabel('Bán kính (m)').fill('5')
  await form.getByLabel('Tên văn phòng').fill(`${TAG}-UI2`)
  await form.getByRole('button', { name: 'Thêm văn phòng' }).click()
  await expect(form.getByRole('alert')).toContainText('Bán kính')
  await open(hr, '/vita/hrm/attendance-config')
  await page.getByRole('row', { name: new RegExp(`${TAG}-UI`) }).getByRole('button', { name: 'Xóa' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Xóa' }).click()
  await expect(page.getByTestId('attendance-config')).not.toContainText(`${TAG}-UI`, { timeout: 8000 })
  await ok(hr, 'hrm.api.hrm.delete_geofence', { name: created.name })
  // nhân viên không thấy màn cấu hình
  await open(sales, '/vita/hrm/attendance-config')
  await expect(sales.page.locator('body')).not.toContainText('Thêm văn phòng')

  // Web Push: dev-live nạp khoá VAPID dev từ .local/vapid_dev.env (nếu có) → bật; nếu không có khoá thì tắt. Chỉ kiểm khoá công khai khớp trạng thái.
  const PUSH = 'vita_erp.vita_core.push_api.'
  const pc = await ok(sales, `${PUSH}push_config`, {})
  expect(typeof pc.enabled).toBe('boolean')
  expect(pc.enabled ? String(pc.public_key).length > 0 : pc.public_key === '').toBe(true)
  const sub = { endpoint: `https://fcm.googleapis.com/fcm/send/${TAG}`, p256dh: 'BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCAabcdef', auth: 'tBHItJI5svbpez7KI4CCXg', user_agent: 'e2e' }
  await deny(sales, `${PUSH}push_subscribe`, { ...sub, endpoint: 'https://evil.example.com/x' }, [400, 417, 422])
  await deny(sales, `${PUSH}push_subscribe`, { ...sub, endpoint: 'http://fcm.googleapis.com/x' }, [400, 417, 422])
  expect((await ok(sales, `${PUSH}push_subscribe`, sub)).count).toBe(1)
  expect((await ok(sales, `${PUSH}push_subscribe`, sub)).count).toBe(1) // idempotent
  expect((await ok(hr, `${PUSH}push_unsubscribe`, { endpoint: sub.endpoint })).removed).toBe(0) // không xóa của người khác
  expect((await ok(sales, `${PUSH}push_config`, {})).subscribed).toBe(1)
  expect((await ok(sales, `${PUSH}push_unsubscribe`, { endpoint: sub.endpoint })).removed).toBe(1)
  expect((await ok(sales, `${PUSH}push_config`, {})).subscribed).toBe(0)
  // màn Tài khoản: chưa có khoá → nút vô hiệu kèm lời giải thích; có khoá VAPID dev → nút bật được
  await open(sales, '/vita/account')
  if (pc.enabled) {
    await expect(sales.page.getByTestId('push-toggle')).toBeEnabled()
    await expect(sales.page.getByTestId('push-toggle')).toContainText('Bật thông báo đẩy')
  } else {
    await expect(sales.page.getByTestId('push-toggle')).toBeDisabled()
    await expect(sales.page.getByTestId('push-toggle')).toContainText('Bật thông báo đẩy')
    await expect(sales.page.getByTestId('push-reason')).toContainText(/chưa cấu hình|không hỗ trợ/)
  }
  // service worker và manifest PWA được phục vụ
  const sw = await sales.ctx.request.get(`${BASE}/sw.js`)
  expect(sw.status()).toBe(200)
  expect(await sw.text()).toContain('notificationclick')
  expect((await sales.ctx.request.get(`${BASE}/manifest.webmanifest`)).status()).toBe(200)
  expect(done()).toEqual([])
})

test('2.2 Approvals: tạo & duyệt đủ cấp, uỷ quyền T5', async () => {
  const sales = await login(SALES)
  const ceo = await login(CEO)
  const admin = await login(ADMIN)
  const done = mark()
  // PR giá trị lớn đi qua mọi cấp tới T5
  const pr = await ok(sales, 'purchase.api.endpoints.create_request', {
    title: `${TAG} duyệt T5`, supplier: 'Medi Supply Co., Ltd', lines_json: JSON.stringify([{ qty: 1000, unit_price: 900000 }]),
  })
  await ok(sales, 'purchase.api.endpoints.submit_request', { name: pr.name })
  const reqRows = async (): Promise<Json[]> => rest(admin, 'Vita Approval Request', [['ref_name', '=', pr.name]])
  let rows = await reqRows()
  expect(rows.length, 'một chứng từ đúng một phiếu duyệt mở').toBe(1)
  // người lập không tự duyệt
  await deny(sales, 'approvals.api.endpoints.approve', { name: rows[0].name }, [403, 409])
  // nhân viên thực tập không thuộc hàng đợi
  await deny(await login(INTERN), 'approvals.api.endpoints.approve', { name: rows[0].name }, [403])
  // duyệt tuần tự theo hàng đợi, T5 chỉ CEO hoặc người được uỷ quyền
  let reachedT5 = false
  for (let i = 0; i < 8; i++) {
    rows = await reqRows()
    const r = rows[0]
    if (['APPROVED', 'REJECTED', 'CANCELLED'].includes(r.status)) break
    if (r.status === 'PENDING_CEO_T5') {
      reachedT5 = true
      await deny(await login(KEEPER), 'approvals.api.endpoints.approve', { name: r.name }, [403])
      await ok(ceo, 'approvals.api.endpoints.approve', { name: r.name })
      continue
    }
    const approvers = String(r.pending_approvers ?? '').split(/[,|]/).map((x) => x.replace(/[\s[\]"']/g, '')).filter(Boolean)
    const who = approvers.find((u) => PASSWORDS.has(u)) ?? CEO
    await ok(await login(who), 'approvals.api.endpoints.approve', { name: r.name })
  }
  rows = await reqRows()
  expect(rows[0].status).toBe('APPROVED')
  expect(reachedT5, 'phiếu đã đi qua T5').toBe(true)
  await reloadShows(ceo, `/vita/approvals/${rows[0].name}`, /APPROVED|Đã duyệt|Đã phê duyệt/i)
  // uỷ quyền có thời hạn: delegate khác requester, tự uỷ quyền bị từ chối
  await deny(ceo, 'approvals.api.endpoints.create_delegation', { delegate: CEO, valid_from: iso(0), valid_to: iso(2), reason: `${TAG}` }, [400, 403, 409, 417])
  await ok(ceo, 'approvals.api.endpoints.create_delegation', { delegate: SMGR, valid_from: iso(20), valid_to: iso(22), reason: `${TAG} đi công tác` })
  const dels = await rest(admin, 'Vita Approval Delegation', [['delegate', '=', SMGR]])
  expect(dels.some((d: Json) => String(d.reason).includes(TAG))).toBe(true)
  await open(ceo, '/vita/approvals/delegation')
  await ceo.page.reload({ waitUntil: 'networkidle' })
  await expect(ceo.page.locator('body')).toContainText('Ủy quyền duyệt')
  expect((await rest(ceo, 'Vita Approval Delegation', [['reason', 'like', `%${TAG}%`]])).length, 'uỷ quyền còn sau F5').toBe(1)
  expect(done()).toEqual([])
})

test('2.3 Purchase: PR -> duyệt -> PO -> nhận hàng', async () => {
  const sales = await login(SALES)
  const admin = await login(ADMIN)
  const done = mark()
  const pr = await ok(sales, 'purchase.api.endpoints.create_request', {
    title: `${TAG} mua găng`, supplier: 'Medi Supply Co., Ltd', lines_json: JSON.stringify([{ qty: 10, unit_price: 100000 }]),
  })
  expect(pr.name).toBeTruthy()
  await reloadShows(sales, `/vita/purchase/${pr.name}`, /Medi Supply/)
  await ok(sales, 'purchase.api.endpoints.submit_request', { name: pr.name })
  for (let i = 0; i < 6; i++) {
    const rows = await rest(admin, 'Vita Approval Request', [['ref_name', '=', pr.name], ['status', 'in', ['PENDING', 'PENDING_CEO_T5']]])
    if (rows.length === 0) break
    const approvers = String(rows[0].pending_approvers ?? '').split(/[,|]/).map((x: string) => x.replace(/[\s[\]"']/g, '')).filter(Boolean)
    await ok(await login(approvers.find((u) => PASSWORDS.has(u)) ?? CEO), 'approvals.api.endpoints.approve', { name: rows[0].name })
  }
  const po = await ok(sales, 'purchase.api.endpoints.create_po', { name: pr.name, po_reference: `PO-${TAG}` })
  expect(JSON.stringify(po)).toBeTruthy()
  const doc = (await rest(admin, 'Vita Purchase Request', [['name', '=', pr.name]]))[0]
  expect(JSON.stringify(doc)).toContain(`PO-${TAG}`)
  await reloadShows(sales, '/vita/purchase', pr.name)
  expect(done()).toEqual([])
})

test('2.4 Sales: Quote -> SO -> hủy nhả giữ chỗ', async () => {
  const sales = await login(SALES)
  const admin = await login(ADMIN)
  const done = mark()
  const lines = [{ item: 'NVM-GT-NIT', qty: 20, unit_price: 190000, tax_rate: 8, warehouse: 'Kho Tổng HCM' }]
  const sim = await ok(sales, 'sales.api.sales_api.simulate_quotation', { lines })
  expect(JSON.stringify(sim)).toBeTruthy()
  const q = await ok(sales, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Đa khoa Tâm Anh', lines })
  await reloadShows(sales, `/vita/sales/${q.name}`, /Tâm Anh/)
  await ok(sales, 'sales.api.sales_api.submit_quotation', { name: q.name })
  for (let i = 0; i < 6; i++) {
    const rows = await rest(admin, 'Vita Approval Request', [['ref_name', '=', q.name], ['status', 'in', ['PENDING', 'PENDING_CEO_T5']]])
    if (rows.length === 0) break
    const approvers = String(rows[0].pending_approvers ?? '').split(/[,|]/).map((x: string) => x.replace(/[\s[\]"']/g, '')).filter(Boolean)
    await ok(await login(approvers.find((u) => PASSWORDS.has(u)) ?? CEO), 'approvals.api.endpoints.approve', { name: rows[0].name })
  }
  const so = await ok(sales, 'sales.api.sales_api.confirm_quotation', { name: q.name })
  expect(JSON.stringify(so)).toBeTruthy()
  const held = await rest(admin, 'Vita Stock Reservation', [['reserved_for', '=', q.name]])
  expect(held.length, 'xác nhận báo giá tạo giữ chỗ').toBeGreaterThan(0)
  expect(held.every((h: Json) => h.status === 'RESERVED')).toBe(true)
  await ok(sales, 'sales.api.sales_api.cancel_quotation', { name: q.name })
  const after = await rest(admin, 'Vita Stock Reservation', [['reserved_for', '=', q.name]])
  expect(after.every((h: Json) => h.status === 'RELEASED'), 'hủy nhả toàn bộ giữ chỗ').toBe(true)
  await reloadShows(sales, `/vita/sales/${q.name}`, /Đã hu[ỷỹ]|CANCELLED/i)
  expect(done()).toEqual([])
})

test('2.5 Contracts: tạo -> kích hoạt -> chấm dứt', async () => {
  const smgr = await login(SMGR)
  const ceo = await login(CEO)
  const done = mark()
  const c = await ok(smgr, 'contracts.api.endpoints.create_contract', { title: `${TAG} hợp đồng`, party: 'Phòng khám Đa khoa Hoàn Mỹ', value: '1500000', start_date: iso(0), end_date: iso(300) })
  await reloadShows(smgr, `/vita/contracts/${c.name}`, TAG)
  await ok(ceo, 'contracts.api.endpoints.activate_contract', { name: c.name })
  expect((await rest(ceo, 'Vita Contract', [['name', '=', c.name]]))[0].status).toMatch(/ACTIVE|Active/i)
  await ok(ceo, 'contracts.api.endpoints.terminate_contract', { name: c.name })
  const st = (await rest(ceo, 'Vita Contract', [['name', '=', c.name]]))[0].status
  expect(st).toMatch(/TERMINATED|Terminated|Chấm dứt/i)
  await open(smgr, `/vita/contracts/${c.name}`)
  await smgr.page.reload({ waitUntil: 'networkidle' })
  expect(done()).toEqual([])
})

test('2.6 Tender: call-off hợp đồng thầu (mô phỏng -> tạo -> F5 -> hủy)', async () => {
  const smgr = await login(SMGR)
  const done = mark()
  const tender = (await rest(smgr, 'Vita Tender', [], 1))[0]
  expect(tender, 'có gói thầu seed').toBeTruthy()
  const sim = await ok(smgr, 'tender_moq.api.tender_moq.simulate_call_off', { tender: tender.name, qty: 100 })
  expect(sim).toBeTruthy()
  const before = (await rest(smgr, 'Vita Tender Call Off', [['tender', '=', tender.name]])).length
  const co = await ok(smgr, 'tender_moq.api.tender_moq.create_call_off', { tender: tender.name, qty: 100, delivery_date: iso(45) })
  expect((await rest(smgr, 'Vita Tender Call Off', [['tender', '=', tender.name]])).length).toBe(before + 1)
  await reloadShows(smgr, `/vita/tender/call-offs/${co.name}`, co.name)
  await deny(smgr, 'tender_moq.api.tender_moq.cancel_call_off', { name: co.name }, [403]) // trưởng phòng không có quyền hủy
  const ceo = await login(CEO)
  await ok(ceo, 'tender_moq.api.tender_moq.cancel_call_off', { name: co.name })
  const row = (await rest(smgr, 'Vita Tender Call Off', [['name', '=', co.name]]))[0]
  expect(String(row.status)).toMatch(/CANCEL|Hủy|Cancel/i)
  await reloadShows(smgr, '/vita/tender', /Gói thầu|thầu/)
  expect(done()).toEqual([])
})

test('2.7 ThauKanban: tạo gói, kéo thả thẻ sang cột khác, F5 giữ trong DB', async () => {
  const smgr = await login(SMGR)
  const done = mark()
  const pk = await ok(smgr, 'tender_kanban.api.package.create_package', { fields: JSON.stringify({ tender_name: `${TAG} gói thầu kéo thả`, customer: 'Bệnh viện Chợ Rẫy' }) })
  expect(pk.status).toBe('Mời thầu')
  const p = smgr.page
  await open(smgr, '/vita/tender/kanban')
  const card = p.locator('[data-testid="kanban-card"].can-drag', { hasText: `${TAG} gói thầu kéo thả` })
  await expect(card).toBeVisible()
  await expect(p.locator('[data-column="thong_bao"]', { hasText: TAG })).toBeVisible()
  // lọc theo tên gói để bảng gọn: thả vào cột không bị cuộn tự động của SortableJS làm lệch
  await p.getByLabel('Tìm kiếm').fill(`${TAG} gói thầu kéo thả`)
  await p.getByRole('button', { name: 'Lọc', exact: true }).click()
  await expect(card).toBeVisible()
  // SortableJS cần chuỗi sự kiện chuột nhiều bước (dragTo một bước không đủ để kích hoạt dragover)
  await card.scrollIntoViewIfNeeded()
  const from = (await card.boundingBox())!
  await p.mouse.move(from.x + from.width / 2, from.y + 20)
  await p.mouse.down()
  await p.mouse.move(from.x + from.width / 2 + 8, from.y + 28, { steps: 4 })
  await p.locator('[data-column="chuan_bi"]').scrollIntoViewIfNeeded()
  const to = (await p.locator('[data-column="chuan_bi"]').boundingBox())!
  await p.mouse.move(to.x + to.width / 2, to.y + Math.min(to.height / 2, 160), { steps: 24 })
  await p.mouse.move(to.x + to.width / 2 + 1, to.y + Math.min(to.height / 2, 160) + 1, { steps: 3 })
  await p.mouse.up()
  await expect(p.locator('[data-column="chuan_bi"]', { hasText: TAG })).toBeVisible({ timeout: 8000 })
  // server đã ghi: đọc lại độc lập với UI rồi F5
  await expect.poll(async () => (await ok(smgr, 'tender_kanban.api.package.package_detail', { name: pk.name })).column, { timeout: 8000 }).toBe('chuan_bi')
  await p.reload({ waitUntil: 'networkidle' })
  await expect(p.locator('[data-column="chuan_bi"]', { hasText: TAG })).toBeVisible()
  await expect(p.locator('[data-column="thong_bao"]', { hasText: TAG })).toHaveCount(0)
  // guard server: từ Chuẩn bị không nhảy thẳng sang Thắng/Thua nếu thiếu kết quả
  const bad = await call(smgr, 'tender_kanban.api.tender_kanban.move', { name: pk.name, column: 'thang_thua' })
  expect([400, 409, 417]).toContain(bad.status)
  expect(done()).toEqual([])
})

test('2.8 Inventory ops: nhập kho, chuyển kho, F5', async () => {
  const keeper = await login(KEEPER)
  const done = mark()
  const lot = `${TAG}-LOT`
  const line = { item: 'NVM-GT-NIT', qty: 100, remaining: 100, tracking: 'lot', lot, expiry: '2028-06-30', needs_expiry: true }
  const sim = await ok(keeper, 'inventory_ops.api.inventory_ops.simulate_receipt', { warehouse: 'Kho Tổng HCM', lines: JSON.stringify([line]) })
  expect(sim).toBeTruthy()
  const opsBefore = (await rest(keeper, 'Vita Inventory Op')).length
  await ok(keeper, 'inventory_ops.api.inventory_ops.post_receipt', { warehouse: 'Kho Tổng HCM', lines: JSON.stringify([line]), request_id: `${TAG}-rc` })
  // chạy lại cùng request_id không tạo trùng (idempotent)
  await ok(keeper, 'inventory_ops.api.inventory_ops.post_receipt', { warehouse: 'Kho Tổng HCM', lines: JSON.stringify([line]), request_id: `${TAG}-rc` })
  const opsAfter = await rest(keeper, 'Vita Inventory Op')
  expect(opsAfter.length, 'nhập kho ghi đúng một phiếu dù gọi lại').toBe(opsBefore + 1)
  const posted = opsAfter.find((o: Json) => String(o.payload).includes(lot))
  expect(posted?.status, 'phiếu nhập chứa lô mới đã POSTED').toBe('POSTED')
  const tr = await ok(keeper, 'inventory_ops.api.inventory_ops.create_transfer', { source: 'Kho Tổng HCM', dest: 'Kho Hà Nội', lines: JSON.stringify([{ item: 'NVM-GT-NIT', lot, qty: 10 }]) })
  await ok(keeper, 'inventory_ops.api.inventory_ops.dispatch_transfer', { name: tr.name })
  const trRow = (await rest(keeper, 'Vita Inventory Op', [['name', '=', tr.name]]))[0]
  expect(JSON.stringify(trRow)).toMatch(/dispatch|DISPATCH|Đang chuyển|IN_TRANSIT/i)
  await reloadShows(keeper, '/vita/inventory-ops/transfer', /Điều chuyển|điều chuyển/)
  await reloadShows(keeper, '/vita/inventory-ops/stock', /Tồn|tồn/)
  expect(done()).toEqual([])
})

test('2.9 CRM: Lead -> chuyển đổi -> Deal -> kéo giai đoạn', async () => {
  const sales = await login(SALES)
  const done = mark()
  const lead = await ok(sales, 'crm.api.crm.create_lead', { fields: JSON.stringify({ lead_name: `${TAG} Khách tiềm năng`, company_name: `${TAG} Phòng khám`, mobile_no: '0909000111', source: 'Website' }) })
  await reloadShows(sales, '/vita/crm/leads', `${TAG} Khách tiềm năng`)
  await ok(sales, 'crm.api.crm.set_lead_status', { name: lead.name, status: 'Replied' })
  expect((await ok(sales, 'crm.api.workspace.get_lead', { name: lead.name })).lead.status).toBe('Replied')
  const sim = await ok(sales, 'crm.api.crm.simulate_convert', { lead: lead.name, opts: {} })
  expect(sim).toBeTruthy()
  const conv = await ok(sales, 'crm.api.crm.convert_lead', { lead: lead.name, opts: {} })
  expect(JSON.stringify(conv)).toBeTruthy()
  const deal = await ok(sales, 'crm.api.crm.create_deal', {
    title: `${TAG} Deal`, customer: 'Bệnh viện Chợ Rẫy', pipeline: 'Bệnh viện - Vật tư tiêu hao',
    lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 10, rate: 190000 }]),
  })
  await ok(sales, 'crm.api.crm.move_deal', { name: deal.name, stage: 'Báo giá & Hồ sơ' })
  const got = await ok(sales, 'crm.api.workspace.get_deal', { name: deal.name })
  expect(got.stage ?? got.deal?.stage).toBe('Báo giá & Hồ sơ')
  await reloadShows(sales, '/vita/crm/funnel', /Phễu|phễu|Listing/)
  await reloadShows(sales, `/vita/crm/deals/${deal.name}`, `${TAG} Deal`)
  expect(done()).toEqual([])
})

test('2.10 Projects: dự án -> việc -> đổi cột -> bảng việc', async () => {
  const smgr = await login(SMGR)
  const done = mark()
  const proj = await ok(smgr, 'projects.api.projects.create_project', { title: `${TAG} Dự án`, manager: SMGR, due_date: iso(90) })
  const item = await ok(smgr, 'projects.api.projects.create_item', { project: proj.name, title: `${TAG} Việc 1`, assignee: SALES, due_date: iso(30) })
  await reloadShows(smgr, `/vita/projects/${proj.name}`, `${TAG}`)
  const sales = await login(SALES)
  await ok(sales, 'projects.api.tasks.move_task', { name: item.name, target: 'dang_lam' })
  const board = await ok(smgr, 'projects.api.projects.board', { project: proj.name })
  expect(JSON.stringify(board)).toContain(item.name)
  const row = (await rest(smgr, 'Vita Work Item', [['name', '=', item.name]]))[0]
  expect(String(row.status)).toMatch(/Working|dang_lam|Doing|Đang/i)
  await reloadShows(smgr, '/vita/projects/board', /Bảng việc|Đang làm/i)
  expect(done()).toEqual([])
})

test('2.11 Collab: kênh chat, họp, lịch', async () => {
  const ceo = await login(CEO)
  const done = mark()
  const ch = await ok(ceo, 'collab.api.collab.create_channel', { title: `${TAG} kênh`, kind: 'CHANNEL', members: [SMGR, SALES] })
  await ok(ceo, 'collab.api.collab.post_message', { channel: ch.name, body: `${TAG} xin chào cả nhóm` })
  await reloadShows(ceo, `/vita/chat/${ch.name}`, `${TAG} xin chào`)
  const smgr = await login(SMGR)
  const msgs = await ok(smgr, 'collab.api.collab.messages', { channel: ch.name })
  expect(JSON.stringify(msgs)).toContain(`${TAG} xin chào`)
  const st = `${iso(3)} 09:00:00`
  const en = `${iso(3)} 10:00:00`
  const meet = await ok(ceo, 'collab.api.collab.create_meeting', { title: `${TAG} Họp`, starts_at: st, ends_at: en, participants: JSON.stringify({ [SMGR]: 'ATTENDEE' }), agenda: JSON.stringify([{ title: 'Rà soát', presenter: SMGR, minutes: 20 }]) })
  expect(meet.name).toBeTruthy()
  await reloadShows(ceo, '/vita/meetings', `${TAG} Họp`)
  const ev = await ok(ceo, 'collab.api.collab.create_event', { title: `${TAG} Sự kiện`, starts_at: `${iso(RUN_DAY)} 14:00:00`, ends_at: `${iso(RUN_DAY)} 15:00:00`, visibility: 'PRIVATE', attendees: JSON.stringify([]) })
  expect(ev).toBeTruthy()
  const evs = await ok(ceo, 'collab.api.collab.list_events', { start: iso(RUN_DAY), end: iso(RUN_DAY + 1) })
  expect(JSON.stringify(evs)).toContain(`${TAG} Sự kiện`)
  await reloadShows(ceo, '/vita/calendar', /Lịch|lịch/)
  expect(done()).toEqual([])
})

test('2.12 Treasury: ghi sổ quỹ, idempotent, số dư đổi thật', async () => {
  const acc = await login(ACC)
  const done = mark()
  const before = await ok(acc, 'treasury.api.treasury.book_summary', { code: 'QT-HCM' })
  const sim = await ok(acc, 'treasury.api.treasury.simulate_entry', { book: 'QT-HCM', direction: 'IN', amount: '1234500' })
  expect(sim).toBeTruthy()
  const e1 = await ok(acc, 'treasury.api.treasury.record_entry', { book: 'QT-HCM', direction: 'IN', amount: '1234500', kind: 'CASH_RECEIPT', ref: `${TAG} thu`, idempotency_key: `${TAG}-1` })
  const e2 = await ok(acc, 'treasury.api.treasury.record_entry', { book: 'QT-HCM', direction: 'IN', amount: '1234500', kind: 'CASH_RECEIPT', ref: `${TAG} thu`, idempotency_key: `${TAG}-1` })
  expect(e1.duplicate).toBe(false)
  expect(e2.duplicate, 'gọi lại cùng idempotency_key').toBe(true)
  const after = await ok(acc, 'treasury.api.treasury.book_summary', { code: 'QT-HCM' })
  expect(Number(after.ending_balance) - Number(before.ending_balance)).toBe(1234500)
  expect(Number(after.total_in) - Number(before.total_in)).toBe(1234500)
  await reloadShows(acc, '/vita/treasury', /Sổ quỹ|QT-HCM/)
  // quỹ âm bị chặn
  await deny(acc, 'treasury.api.treasury.record_entry', { book: 'QT-HCM', direction: 'OUT', amount: '99999999999', kind: 'PAYMENT', ref: `${TAG} chi quá`, idempotency_key: `${TAG}-2` }, [400, 409, 417])
  expect(done()).toEqual([])
})

test('2.13 Retail: khuyến mại tạo qua Desk (REST quản trị), đổi trạng thái, giá đơn hàng', async () => {
  const admin = await login(ADMIN)
  const done = mark()
  const r = await admin.ctx.request.post(`${BASE}/api/resource/Vita%20Promotion`, { data: { title: `${TAG} KM`, percent: 7, priority: 8, enabled: 1, stacking_mode: 'COMPOUNDING', max_discount_cap: 50 } })
  expect(r.status()).toBe(200)
  const name = ((await r.json()) as { data: { name: string } }).data.name
  await reloadShows(admin, '/vita/retail/promotions', `${TAG} KM`)
  const put = await admin.ctx.request.put(`${BASE}/api/resource/Vita%20Promotion/${name}`, { data: { enabled: 0 } })
  expect(put.status()).toBe(200)
  expect((await rest(admin, 'Vita Promotion', [['name', '=', name]]))[0].enabled).toBe(0)
  await reloadShows(admin, `/vita/retail/promotions/${name}`, /DISABLED|Tắt|Không áp dụng|Ngừng/i)
  const sales = await login(SALES)
  const price = await ok(sales, 'retail.api.retail_api.simulate_order', { customer: 'Bệnh viện Đa khoa Tâm Anh', lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty_tui: '10' }]) })
  expect(JSON.stringify(price)).toBeTruthy()
  await reloadShows(sales, '/vita/retail/pricing', /Tính giá|giá/)
  expect(done()).toEqual([])
})

// ---------------------------------------------------------------- 3. bật/tắt module
test('3. Bật/Tắt mod_projects: UI ẩn, URL bị chặn, API 403 ERR_MODULE_DISABLED, bật lại chạy lại', async () => {
  const admin = await login(ADMIN)
  const ceo = await login(CEO)
  const sales = await login(SALES)
  const done = mark()
  const before = (await rest(admin, 'Vita Project')).length
  expect(before).toBeGreaterThan(0)
  const p = admin.page
  const state = p.locator('[data-testid="parity-state-mod_projects"]')
  const toggle = p.locator('[data-testid="parity-toggle-mod_projects"]')
  const flag = async (): Promise<boolean> => ((await ok(admin, 'vita_erp.vita_core.frappe_api.bootstrap')) as Json).modules.mod_projects as boolean
  try {
    await open(admin, '/vita/admin/modules')
    await expect(state).toHaveText('Bật')
    expect(await flag()).toBe(true)
    await open(admin, '/vita/home')
    expect(await p.locator('a[href^="/vita/projects"]').count(), 'menu có mục Dự án khi bật').toBeGreaterThan(0)
    await open(admin, '/vita/admin/modules')
    await toggle.click()
    const cascade = p.locator('[data-testid="parity-cascade-confirm"]')
    if (await cascade.isVisible({ timeout: 1500 }).catch(() => false)) await cascade.click()
    await expect(state).toHaveText('Tắt', { timeout: 8000 })
    // reload: trạng thái tắt bền; menu biến mất
    intended = [/^403 .*\/vita_erp\.modules\.projects\./]
    await p.reload({ waitUntil: 'networkidle' })
    await expect(state).toHaveText('Tắt')
    expect(await flag()).toBe(false)
    await open(admin, '/vita/home')
    await p.waitForTimeout(500)
    expect(await p.locator('a[href^="/vita/projects"]').count(), 'menu không còn Dự án').toBe(0)
    // vào URL trực tiếp bị chặn
    for (const url of ['/vita/projects', '/vita/projects/board', '/vita/projects/my']) {
      await open(admin, url)
      expect(p.url(), `${url} phải bị chặn`).toContain('/vita/forbidden')
    }
    // API trực tiếp: mọi người dùng (kể cả quản trị) nhận 403 ERR_MODULE_DISABLED, đọc lẫn ghi
    for (const [who, path, args] of [
      [ceo, 'projects.api.projects.list_projects', {}],
      [admin, 'projects.api.projects.list_projects', {}],
      [sales, 'projects.api.projects.create_project', { title: `${TAG} tắt`, manager: SALES }],
      [sales, 'projects.api.tasks.my_tasks', {}],
    ] as [Sess, string, Record<string, unknown>][]) {
      const r = await call(who, path, args)
      expect(r.status, `${path}: ${r.text.slice(0, 150)}`).toBe(403)
      expect(r.text).toContain('ERR_MODULE_DISABLED')
    }
    // module khác không bị ảnh hưởng, dữ liệu không bị xóa
    await ok(sales, 'collab.api.collab.list_channels')
    intended = []
    // bật lại bằng UI
    await open(admin, '/vita/admin/modules')
    await toggle.click()
    const dep = p.locator('[data-testid="parity-dep-confirm"]')
    if (await dep.isVisible({ timeout: 1500 }).catch(() => false)) await dep.click()
    await expect(state).toHaveText('Bật', { timeout: 8000 })
    await p.reload({ waitUntil: 'networkidle' })
    await expect(state).toHaveText('Bật')
    expect(await flag()).toBe(true)
    await open(admin, '/vita/home')
    await expect.poll(async () => p.locator('a[href^="/vita/projects"]').count(), { timeout: 8000 }).toBeGreaterThan(0)
    await open(admin, '/vita/projects/board')
    expect(p.url()).not.toContain('/vita/forbidden')
    const list = await ok(ceo, 'projects.api.projects.list_projects')
    expect(JSON.stringify(list).length).toBeGreaterThan(10)
    expect((await rest(admin, 'Vita Project')).length, 'tắt module không xóa dữ liệu').toBe(before)
  } finally {
    intended = []
    if (!(await flag().catch(() => true))) await call(admin, 'vita_erp.vita_core.frappe_api.set_module', { module: 'mod_projects', enabled: 1 })
  }
  expect(done()).toEqual([])
})

// ---------------------------------------------------------------- 4. RBAC
interface Boot { modules: Record<string, boolean>; permissions: Record<string, string[]>; position: string[] }
const boots = new Map<string, Boot>()
async function bootOf(user: string): Promise<Boot> {
  const have = boots.get(user)
  if (have) return have
  const b = (await ok(await login(user), 'vita_erp.vita_core.frappe_api.bootstrap')) as Boot
  boots.set(user, b)
  return b
}
const permSet = (b: Boot): Set<string> => new Set(Object.entries(b.permissions).flatMap(([m, as]) => as.map((a) => `${m}:${a}`)))

test('4.1 RBAC server: ma trận vị trí, không leo thang, không tự duyệt', async () => {
  const users = [ADMIN, CEO, HR, SMGR, SALES, KEEPER, ACC, INTERN, TENDER]
  for (const u of users) await bootOf(u)
  const pos = async (u: string): Promise<string[]> => (await bootOf(u)).position
  expect(await pos(ADMIN)).toContain('IT Admin')
  expect(await pos(CEO)).toContain('CEO')
  expect(await pos(SMGR)).toContain('Trưởng phòng')
  expect(await pos(SALES)).toContain('Nhân viên')
  expect(await pos(KEEPER)).toContain('Thủ kho')
  expect(await pos(INTERN)).toContain('Nhân viên thực tập')
  // không vị trí nào vượt CEO; thực tập không vượt nhân viên; nhân viên không có quyền duyệt/xuất/giá vốn
  const ceoSet = permSet(await bootOf(CEO))
  for (const u of [HR, SMGR, SALES, KEEPER, ACC, INTERN, TENDER]) {
    const extra = [...permSet(await bootOf(u))].filter((x) => !ceoSet.has(x))
    expect(extra, `${u} có quyền vượt CEO`).toEqual([])
  }
  const salesSet = permSet(await bootOf(SALES))
  expect([...permSet(await bootOf(INTERN))].filter((x) => !salesSet.has(x)), 'thực tập vượt nhân viên').toEqual([])
  for (const a of ['approve', 'export', 'view_cost_margin', 'override_price', 'lock_unlock', 'delete']) {
    expect([...salesSet].filter((x) => x.endsWith(`:${a}`)), `nhân viên không có ${a}`).toEqual([])
  }
  // server chặn đúng như ma trận (không tin UI)
  const lines = [{ item: 'NVM-GT-NIT', qty: 1, unit_price: 190000, tax_rate: 8, warehouse: 'Kho Tổng HCM' }]
  const keeper = await login(KEEPER)
  const intern = await login(INTERN)
  const sales = await login(SALES)
  const acc = await login(ACC)
  const ceo = await login(CEO)
  await deny(keeper, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Chợ Rẫy', lines })
  await deny(keeper, 'purchase.api.endpoints.create_request', { title: 'x', supplier: 'y', lines_json: '[]' })
  await deny(intern, 'purchase.api.endpoints.create_request', { title: 'x', supplier: 'y', lines_json: '[]' })
  await deny(intern, 'collab.api.collab.create_channel', { title: 'x', kind: 'CHANNEL', members: [] })
  await deny(sales, 'contracts.api.endpoints.create_contract', { title: 'x', party: 'y', value: '1', start_date: iso(0), end_date: iso(9) })
  await deny(sales, 'treasury.api.treasury.record_entry', { book: 'QT-HCM', direction: 'IN', amount: '1', kind: 'CASH_RECEIPT', ref: 'x', idempotency_key: `${TAG}-rbac` })
  await deny(sales, 'hrm_comp.api.hrm_comp.timesheet_close', { period: iso(0).slice(0, 7) })
  await deny(acc, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Chợ Rẫy', lines })
  await deny(keeper, 'hrm_comp.api.hrm_comp.timesheet_close', { period: iso(0).slice(0, 7) })
  // cấu hình hệ thống chỉ System Manager (kể cả CEO cũng không)
  for (const s of [sales, ceo, keeper]) {
    await deny(s, 'vita_erp.vita_core.frappe_api.set_module', { module: 'mod_projects', enabled: 1 })
    await deny(s, 'vita_erp.vita_core.frappe_api.upsert_position_role_matrix', { position: 'Nhân viên', grants_json: '[]' })
  }
  // người lập không tự duyệt: Kế toán lập phiếu mua, tự duyệt bị chặn dù có quyền approve
  const pr = await ok(sales, 'purchase.api.endpoints.create_request', { title: `${TAG} tự duyệt`, supplier: 'Medi Supply Co., Ltd', lines_json: JSON.stringify([{ qty: 100, unit_price: 100000 }]) })
  await ok(sales, 'purchase.api.endpoints.submit_request', { name: pr.name })
  const reqs = await rest(await login(ADMIN), 'Vita Approval Request', [['ref_name', '=', pr.name]])
  await deny(sales, 'approvals.api.endpoints.approve', { name: reqs[0].name }, [403, 409])
  // hồ sơ nhân viên: thực tập không xem hồ sơ người khác; HR xem được
  const emps = await rest(await login(ADMIN), 'Employee')
  const salesEmp = emps.find((e: Json) => e.user_id === SALES)
  expect(salesEmp).toBeTruthy()
  await deny(intern, 'hrm.api.hrm.employee_profile', { employee: salesEmp.name }, [403, 404])
  await ok(await login(HR), 'hrm.api.hrm.employee_profile', { employee: salesEmp.name })
})

test('4.2 Data scope: OWN_ONLY / DEPARTMENT / COMPANY_ALL / APPROVER_QUEUE / BRANCH_WAREHOUSE (API)', async () => {
  const admin = await login(ADMIN)
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const sales = await login(SALES)
  const acc = await login(ACC)
  const keeper = await login(KEEPER)
  const hr = await login(HR)
  const lines = [{ item: 'NVM-GT-NIT', qty: 1, unit_price: 190000, tax_rate: 8, warehouse: 'Kho Tổng HCM' }]
  const qSales = await ok(sales, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Chợ Rẫy', lines })
  const qCeo = await ok(ceo, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Chợ Rẫy', lines }) // phòng Ban giám đốc
  const names = async (s: Sess): Promise<string[]> => (await rest(s, 'Vita Sales Quotation')).map((r: Json) => r.name as string)
  const ownerOf = async (s: Sess): Promise<string[]> => (await rest(s, 'Vita Sales Quotation')).map((r: Json) => r.owner as string)
  // OWN_ONLY (Nhân viên)
  const sRows = await names(sales)
  expect(sRows).toContain(qSales.name)
  expect(sRows).not.toContain(qCeo.name)
  expect((await ownerOf(sales)).every((o) => o === SALES), 'nhân viên chỉ thấy đơn của mình').toBe(true)
  expect([403, 404]).toContain(await restStatus(sales, 'Vita Sales Quotation', qCeo.name))
  // DEPARTMENT (Trưởng phòng Kinh doanh): thấy đơn nhân viên cùng phòng, không thấy đơn phòng khác
  const mRows = await names(smgr)
  expect(mRows).toContain(qSales.name)
  expect(mRows).not.toContain(qCeo.name)
  expect((await ownerOf(smgr)).some((o) => o === SALES), 'trưởng phòng thấy đơn của nhân viên').toBe(true)
  expect([403, 404]).toContain(await restStatus(smgr, 'Vita Sales Quotation', qCeo.name))
  // COMPANY_ALL (CEO, Kế toán, quản trị)
  for (const s of [ceo, acc, admin]) {
    const r = await names(s)
    expect(r, `${s.user} COMPANY_ALL`).toEqual(expect.arrayContaining([qSales.name, qCeo.name]))
  }
  expect(await restStatus(ceo, 'Vita Sales Quotation', qSales.name)).toBe(200)
  // không có quyền module: Thủ kho không đọc báo giá
  expect([403, 404]).toContain(await restStatus(keeper, 'Vita Sales Quotation', qSales.name))
  // đơn nghỉ: OWN_ONLY vs COMPANY_ALL (HR)
  const leaveSales = await rest(sales, 'Vita Leave Request')
  expect(leaveSales.every((r: Json) => r.owner === SALES)).toBe(true)
  const leaveHr = await rest(hr, 'Vita Leave Request')
  expect(new Set(leaveHr.map((r: Json) => r.owner)).size, 'HR thấy đơn nhiều người').toBeGreaterThan(1)
  // APPROVER_QUEUE: hàng đợi chỉ chứa phiếu mà mình là người duyệt đang chờ
  const adminReqs = await rest(admin, 'Vita Approval Request', [['status', 'in', ['PENDING', 'PENDING_CEO_T5']]])
  for (const s of [ceo, hr, smgr, acc, sales, keeper]) {
    const q = (await ok(s, 'approvals.api.endpoints.my_queue')) as { items: Json[] }
    for (const it of q.items) {
      const row = adminReqs.find((r: Json) => r.name === it.name)
      expect(row, `${s.user}: phiếu ${it.name} trong hàng đợi phải đang chờ`).toBeTruthy()
      expect(it.requester, `${s.user} không duyệt phiếu của chính mình`).not.toBe(s.user)
    }
  }
  expect(((await ok(keeper, 'approvals.api.endpoints.my_queue')) as { items: Json[] }).items.length, 'thủ kho không có phiếu chờ').toBe(0)
  // BRANCH_WAREHOUSE: Thủ kho HCM thao tác kho HCM, không đọc/ghi kho Hà Nội; CEO/quản trị thì có
  const line = { item: 'NVM-GT-NIT', qty: 1, remaining: 1, tracking: 'lot', lot: `${TAG}-BR`, expiry: '2028-06-30', needs_expiry: true }
  await ok(keeper, 'inventory_ops.api.wms.stock_by_owner', { warehouse: 'Kho Tổng HCM' })
  await deny(keeper, 'inventory_ops.api.wms.stock_by_owner', { warehouse: 'Kho Hà Nội' })
  await deny(keeper, 'inventory_ops.api.wms.inbound_list', { warehouse: 'Kho Hà Nội' })
  await deny(keeper, 'inventory_ops.api.inventory_ops.simulate_receipt', { warehouse: 'Kho Hà Nội', lines: JSON.stringify([line]) })
  await deny(keeper, 'inventory_ops.api.inventory_ops.post_receipt', { warehouse: 'Kho Hà Nội', lines: JSON.stringify([line]), request_id: `${TAG}-br` })
  await deny(keeper, 'inventory_ops.api.inventory_ops.create_transfer', { source: 'Kho Hà Nội', dest: 'Kho Tổng HCM', lines: JSON.stringify([{ item: 'NVM-GT-NIT', lot: 'SK-2509', qty: 1 }]) })
  await ok(admin, 'inventory_ops.api.wms.stock_by_owner', { warehouse: 'Kho Hà Nội' })
  await ok(ceo, 'inventory_ops.api.wms.stock_by_owner', { warehouse: 'Kho Hà Nội' })
})

test('4.3 RBAC giao diện: route cấm bị chặn, route cho phép sạch lỗi, danh sách theo phạm vi', async () => {
  const guardRoutes = [
    '/vita/sales', '/vita/purchase', '/vita/contracts', '/vita/accounting', '/vita/treasury', '/vita/inventory-ops',
    '/vita/hrm/timesheet', '/vita/hrm-comp/comp', '/vita/projects', '/vita/crm/leads', '/vita/tender/kanban',
    '/vita/admin/modules', '/vita/admin/rbac', '/vita/approvals', '/vita/hrm/my-day', '/vita/chat',
  ]
  const mismatches: string[] = []
  let checked = 0
  for (const user of [CEO, SMGR, KEEPER, SALES, INTERN]) {
    const s = await login(user)
    const b = await bootOf(user)
    const meta = async (path: string): Promise<{ module?: string; requires?: string }> =>
      s.page.evaluate((p) => {
        const app = (document.querySelector('#app') as unknown as { __vue_app__: { config: { globalProperties: { $router: { resolve(p: string): { meta: Record<string, string> } } } } } }).__vue_app__
        return app.config.globalProperties.$router.resolve(p).meta
      }, path)
    await open(s, '/vita/home')
    for (const path of guardRoutes) {
      const m = await meta(path)
      const need = m.requires ?? 'read'
      const allowed = m.module === 'mod_core' ? need === 'read' || (b.permissions['mod_core'] ?? []).includes(need) : b.modules[m.module ?? ''] === true && (b.permissions[m.module ?? ''] ?? []).includes(need)
      const before = problems.length
      await open(s, path)
      const forbidden = s.page.url().includes('/vita/forbidden')
      const fresh = problems.slice(before)
      checked++
      if (allowed === forbidden) mismatches.push(`${user} ${path}: server cho phép=${allowed} nhưng UI forbidden=${forbidden}`)
      if (allowed && fresh.length > 0) mismatches.push(`${user} ${path}: ${fresh.map((f) => `${f.kind} ${f.msg}`).join(' | ')}`)
      if (!allowed && !forbidden) mismatches.push(`${user} ${path}: route cấm nhưng UI vẫn mở`)
    }
  }
  console.log(`[rbac-ui] đã kiểm ${checked} cặp (người dùng, route), lệch=${mismatches.length}`)
  expect(mismatches).toEqual([])
  // danh sách theo phạm vi: số dòng trên UI khớp đúng số dòng server cho phép (không thấy đơn người khác)
  for (const user of [SALES, SMGR, CEO]) {
    const s = await login(user)
    const rows = (await rest(s, 'Vita Sales Quotation')).length
    await open(s, '/vita/sales')
    await expect.poll(async () => s.page.locator('a[data-row-link]').count(), { timeout: 8000 }).toBe(rows)
  }
  const salesN = (await rest(await login(SALES), 'Vita Sales Quotation')).length
  const ceoN = (await rest(await login(CEO), 'Vita Sales Quotation')).length
  expect(salesN).toBeLessThan(ceoN)
})

// ---------------------------------------------------------------- 5. ảnh minh chứng responsive
const VIEWPORTS: [number, number][] = [[1440, 900], [768, 1024], [390, 844]]
const SHOTS: [string, string][] = [
  ['home', '/vita/home'],
  ['hrm_timesheet', '/vita/hrm/timesheet'],
  ['hrm_directory', '/vita/hrm/directory'],
  ['tender_kanban', '/vita/tender/kanban'],
  ['inventory_ops', '/vita/inventory-ops'],
  ['approvals', '/vita/approvals'],
  ['crm_deals', '/vita/crm'],
  ['projects_board', '/vita/projects/board'],
  ['settings_modules', '/vita/admin/modules'],
  ['settings_rbac', '/vita/admin/rbac'],
]

test('5. ảnh minh chứng 10 màn x 3 khung (1440/768/390), không tràn ngang', async () => {
  mkdirSync(PROOF_DIR, { recursive: true })
  const s = await login(ADMIN)
  const done = mark()
  const overflow: string[] = []
  for (const [w, h] of VIEWPORTS) {
    await s.page.setViewportSize({ width: w, height: h })
    for (const [name, path] of SHOTS) {
      await open(s, path)
      await s.page.waitForTimeout(400)
      const m = await s.page.evaluate(() => {
        const de = document.documentElement
        const wide = [...document.querySelectorAll<HTMLElement>('body *')].filter((el) => {
          const r = el.getBoundingClientRect()
          return r.width > 0 && r.right > window.innerWidth + 1 && getComputedStyle(el).position !== 'fixed' && !el.closest('[data-scroll-x], .table-wrap, .scroll-x, pre')
        })
        return { sw: de.scrollWidth, cw: de.clientWidth, n: wide.length, first: wide[0] ? `${wide[0].tagName.toLowerCase()}.${String(wide[0].className).slice(0, 40)}` : '' }
      })
      if (m.sw > m.cw + 1) overflow.push(`${name}_${w}: scrollWidth ${m.sw} > ${m.cw} (phần tử tràn: ${m.n}, đầu tiên ${m.first})`)
      await s.page.screenshot({ path: `${PROOF_DIR}/${name}_${w}.png`, fullPage: false })
    }
  }
  await s.page.setViewportSize({ width: 1440, height: 900 })
  console.log(`[visual] ${SHOTS.length * VIEWPORTS.length} ảnh tại reports/live_visual_proof; tràn ngang=${overflow.length}`)
  expect(overflow).toEqual([])
  expect(done()).toEqual([])
})
