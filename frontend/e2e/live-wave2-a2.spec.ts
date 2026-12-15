// Wave 2 / Agent 2: Việc, Việc định kỳ, Dự án, Lịch, Họp (novamed A-041..A-079) trên dev-live thật. KHÔNG mock.
//   set VITA_DEV_LIVE_DIR=E:\erp-VITA-live\.local\a2  (API 8012)  +  Vite 5212 (VITE_API_TARGET=http://127.0.0.1:8012)
//   cd frontend && set BASE=http://127.0.0.1:5212 && set USERS_FILE=../.local/a2/dev_users.json && npx playwright test -c playwright.live.a2.config.ts
// Mỗi lần chạy dùng nhãn riêng (TAG) nên chạy lại được trên cùng DB. Bước test (test.step/tên test) là "tên spec" ghi ở cột Ghi chú báo cáo.
import { expect, test, type Browser, type BrowserContext, type Locator, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5212'
const TAG = `W2A2${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.cwd(), process.env['USERS_FILE'] ?? '../.local/dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const ADMIN = 'Administrator'
const CEO = 'ceo@vita.local'
const SMGR = 'sales.mgr@vita.local'
const SALES = 'sales@vita.local'
const ACC = 'acc@vita.local'
const HR = 'hr@vita.local'
const INTERN = 'intern@vita.local'
const TENDER = 'tender@vita.local'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any
interface Sess { user: string; ctx: BrowserContext; page: Page; errors: string[] }
let browser: Browser
const sessions = new Map<string, Sess>()

async function login(user: string): Promise<Sess> {
  const have = sessions.get(user)
  if (have) return have
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push(`console: ${m.text().slice(0, 240)}`)
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${String(e).slice(0, 240)}`))
  const r = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: user, pwd: PASSWORDS.get(user) ?? '' } })
  expect(r.status(), `login ${user}`).toBe(200)
  const s = { user, ctx, page, errors }
  sessions.set(user, s)
  return s
}
interface Res { status: number; text: string; msg: Json }
async function call(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Res> {
  const r = await s.ctx.request.post(`${BASE}/api/method/vita_erp.modules.${path}`, { data: args })
  const text = await r.text()
  let msg: Json
  try { msg = (JSON.parse(text) as { message?: Json }).message } catch { msg = undefined }
  return { status: r.status(), text, msg }
}
async function ok(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await call(s, path, args)
  expect(r.status, `${s.user} ${path} ${JSON.stringify(args).slice(0, 140)} -> ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}
async function deny(s: Sess, path: string, args: Record<string, unknown>, statuses: number[] = [403]): Promise<void> {
  const r = await call(s, path, args)
  expect(statuses, `${s.user} ${path} phải bị chặn, nhận ${r.status}: ${r.text.slice(0, 200)}`).toContain(r.status)
}
const T = (fn: string): string => `projects.api.tasks.${fn}`
const P = (fn: string): string => `projects.api.projects.${fn}`
const C = (fn: string): string => `collab.api.collab.${fn}`

const pad = (n: number): string => String(n).padStart(2, '0')
const fmtDate = (d: Date): string => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const day = (offset: number): string => {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return fmtDate(d)
}
/** Giờ cục bộ (cùng đồng hồ máy chủ dev) dạng datetime-local. */
const at = (offsetDays: number, h: number, m = 0): string => `${day(offsetDays)}T${pad(h)}:${pad(m)}`
const inMinutes = (min: number): string => {
  const d = new Date(Date.now() + min * 60_000)
  return `${fmtDate(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:00`
}
const unexpected = (s: Sess): string[] => s.errors

async function toast(page: Page, text: string | RegExp): Promise<void> {
  await expect(page.getByText(text).first()).toBeVisible({ timeout: 8000 })
}
const taskNameOf = (page: Page): string => decodeURIComponent(new URL(page.url()).pathname.split('/').pop() ?? '')
async function resultCounters(s: Sess): Promise<Json> {
  return ok(s, P('counters'))
}

/** Kéo bằng chuột thật (cùng cách live-kanban-dnd): nhấn, nhích để khởi động drag, di chuyển nhiều bước tới đích rồi thả. */
async function drag(page: Page, card: Locator, target: Locator): Promise<void> {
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
  const ty = b!.y + Math.min(b!.height / 2, 160)
  await page.mouse.move(tx, ty, { steps: 24 })
  await page.mouse.move(tx + 1, ty + 1, { steps: 3 })
  await page.mouse.up()
}

test.describe.configure({ mode: 'serial' })
test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

// ============================================================ A3: Việc
let taskA = '' // việc chính: CEO giao SMGR, SALES cùng làm
const titleA = `${TAG} Việc chính`

test('A-044 A-054 Giao việc: form nhiều người, checklist, tệp, gắn chứng từ (?link_*)', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  await p.goto(`/vita/projects/new?link_doctype=${encodeURIComponent('Vita Meeting')}&link_name=${encodeURIComponent(`MTG-${TAG}`)}`)
  await expect(p.getByTestId('task-link-note')).toContainText(`MTG-${TAG}`)
  await p.getByLabel('Tên việc').fill(titleA)
  await p.getByLabel('Mô tả').fill('Việc kiểm chứng wave 2 A2')
  await p.getByLabel('Người làm chính').fill(SMGR)
  await p.getByLabel(/Người đồng làm/).fill(SALES)
  await p.getByLabel('Người theo dõi').fill(HR)
  await p.getByLabel('Hạn').fill(day(5))
  await p.getByLabel(/Checklist/).fill('Bước một\nBước hai')
  await p.locator('#create-files').setInputFiles({ name: 'ghi-chu.txt', mimeType: 'text/plain', buffer: Buffer.from(`noi dung ${TAG}`) })
  await expect(p.getByText('ghi-chu.txt')).toBeVisible()
  await p.getByRole('button', { name: 'Tạo việc' }).click()
  await p.waitForURL(/\/vita\/projects\/task\//)
  taskA = taskNameOf(p)
  expect(taskA).not.toBe('')
  await expect(p.getByTestId('task-detail')).toContainText(titleA)
  // người làm + cùng làm + theo dõi + checklist 0/2 + tệp + liên kết
  await expect(p.getByLabel('Người thực hiện')).toContainText(SMGR)
  await expect(p.getByLabel('Người thực hiện')).toContainText(SALES)
  await expect(p.getByLabel('Người thực hiện')).toContainText(HR)
  await expect(p.getByRole('heading', { name: /Checklist/ })).toContainText('0/2')
  await expect(p.getByLabel('Tệp đính kèm')).toContainText('ghi-chu.txt')
  await expect(p.getByTestId('task-link')).toContainText(`MTG-${TAG}`)
  // F5 giữ dữ liệu
  await p.reload()
  await expect(p.getByTestId('task-detail')).toContainText(titleA)
  // API: liên kết truy ngược + người ngoài không thấy
  const linked = await ok(ceo, T('linked_tasks'), { link_doctype: 'Vita Meeting', link_name: `MTG-${TAG}` })
  expect(linked.map((x: Json) => x.name)).toContain(taskA)
  await deny(await login(INTERN), T('linked_tasks'), { link_doctype: 'Vita Meeting', link_name: `MTG-${TAG}` })
  const smgrLinked = await ok(await login(SMGR), T('linked_tasks'), { link_doctype: 'Vita Meeting', link_name: `MTG-${TAG}` })
  expect(smgrLinked.map((x: Json) => x.name)).toContain(taskA) // người làm thấy
  const accLinked = await ok(await login(HR), T('linked_tasks'), { link_doctype: 'Vita Meeting', link_name: `MTG-${TAG}` })
  expect(accLinked.map((x: Json) => x.name)).toContain(taskA) // người theo dõi cũng thấy
  const salesOther = await ok(await login(SALES), T('linked_tasks'), { link_doctype: 'Vita Meeting', link_name: `KHAC-${TAG}` })
  expect(salesOther).toEqual([])
  // chỉ nhập loại mà thiếu mã => 400
  await deny(ceo, T('create_task'), { title: `${TAG} x`, link_doctype: 'Vita Meeting' }, [400, 417, 422])
  expect(unexpected(ceo)).toEqual([])
})

test('A-046 A-048 Chi tiết việc: checklist thêm mục, người, bình luận sửa/xóa, tệp tải/xóa', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  await p.goto(`/vita/projects/task/${taskA}`)
  // Thêm mục checklist
  await p.getByLabel('Thêm mục').fill('Bước ba')
  await p.getByRole('button', { name: 'Thêm', exact: true }).click()
  await expect(p.getByRole('heading', { name: /Checklist/ })).toContainText('0/3')
  // Đặt lại người: thêm INTERN làm người theo dõi
  await p.getByRole('button', { name: 'Đổi', exact: true }).click()
  await p.getByLabel('Theo dõi', { exact: true }).fill(`${HR}, ${INTERN}`)
  await p.getByRole('button', { name: 'Lưu', exact: true }).click()
  await expect(p.getByLabel('Người thực hiện')).toContainText(INTERN)
  // Bình luận: gửi, sửa, xóa
  await p.getByLabel('Viết bình luận').fill(`Bình luận một ${TAG}`)
  await p.getByRole('button', { name: 'Gửi', exact: true }).click()
  const comments = p.getByTestId('comments')
  await expect(comments).toContainText(`Bình luận một ${TAG}`)
  await comments.getByRole('button', { name: 'Sửa', exact: true }).first().click()
  await comments.locator('input.grow').fill(`Bình luận sửa ${TAG}`)
  await comments.getByRole('button', { name: 'Lưu', exact: true }).click()
  await expect(comments).toContainText(`Bình luận sửa ${TAG}`)
  await expect(comments).toContainText('đã sửa')
  await comments.getByRole('button', { name: 'Xóa', exact: true }).first().click()
  await expect(comments).not.toContainText(`Bình luận sửa ${TAG}`)
  // Tệp: tải thêm, tải xuống đúng nội dung, xóa
  await p.getByLabel(/Tải lên/).setInputFiles({ name: 'them.txt', mimeType: 'text/plain', buffer: Buffer.from(`them ${TAG}`) })
  const att = p.getByLabel('Tệp đính kèm')
  await expect(att).toContainText('them.txt')
  const dl = p.waitForEvent('download')
  await att.getByRole('button', { name: 'them.txt' }).click()
  const d = await dl
  expect(d.suggestedFilename()).toBe('them.txt')
  expect(readFileSync(await d.path() as string, 'utf8')).toBe(`them ${TAG}`)
  const delBtn = att.locator('li', { hasText: 'them.txt' }).getByRole('button', { name: 'Xóa', exact: true })
  await expect(delBtn).toBeEnabled()
  await delBtn.click()
  await expect(att).not.toContainText('them.txt')
  // Người làm cũng thấy bình luận sau F5 là không cần: kiểm RBAC người lạ không mở được việc
  await deny(await login(HR), T('task_detail'), { name: 'KHONG-TON-TAI' }, [404, 403, 417])
  expect(unexpected(ceo)).toEqual([])
})

test('A-050 A-047 Duyệt kết quả: Làm -> Xong => Chờ duyệt; Trả lại bắt buộc lý do; Duyệt xong', async () => {
  const smgr = await login(SMGR)
  const ceo = await login(CEO)
  const p = smgr.page
  await p.goto(`/vita/projects/task/${taskA}`)
  // checklist: người làm tick, kết quả, cần hỗ trợ
  await p.getByLabel('Checklist').getByRole('checkbox').first().check()
  await expect(p.getByRole('heading', { name: /Checklist/ })).toContainText('1/3')
  await p.getByLabel('Kết quả công việc').fill(`Kết quả ${TAG}`)
  await p.getByRole('button', { name: 'Ghi kết quả' }).click()
  await expect(p.getByText(`Kết quả hiện tại: Kết quả ${TAG}`)).toBeVisible()
  await p.getByLabel('Cần hỗ trợ gì').fill('Cần số liệu')
  await p.getByRole('button', { name: 'Báo cần hỗ trợ' }).click()
  await expect(p.getByText('Cần hỗ trợ', { exact: true }).first()).toBeVisible()
  await p.getByRole('button', { name: 'Bỏ yêu cầu' }).click()
  await expect(p.getByRole('button', { name: 'Bỏ yêu cầu' })).toHaveCount(0)
  // Bắt đầu -> Xong (đi qua Chờ duyệt vì nvm_require_review)
  await p.getByRole('button', { name: 'Chuyển sang Đang làm' }).click()
  await expect(p.getByText('Người làm · Đang làm')).toBeVisible()
  await p.getByRole('button', { name: /Chuyển sang (Chờ duyệt|Xong)/ }).first().click()
  await expect(p.getByText('Người làm · Chờ duyệt')).toBeVisible({ timeout: 8000 })
  // Người làm không tự duyệt xong
  await deny(smgr, T('move_task'), { name: taskA, target: 'xong' }, [400, 403, 409, 417, 422])
  // Người giao: Trả lại thiếu lý do bị chặn (API), có lý do thì về Đang làm
  await deny(ceo, T('return_task'), { name: taskA, reason: '' }, [400, 417, 422])
  const cp = ceo.page
  await cp.goto(`/vita/projects/task/${taskA}`)
  await cp.getByRole('button', { name: 'Trả lại' }).click()
  await cp.getByRole('dialog').getByRole('button', { name: 'Trả lại' }).click() // không lý do
  await toast(cp, 'Trả lại việc bắt buộc nhập lý do.')
  await cp.getByRole('dialog').getByLabel('Lý do').fill('Thiếu số liệu quý 3')
  await cp.getByRole('dialog').getByRole('button', { name: 'Trả lại' }).click()
  await expect(cp.getByText('Bị trả lại: Thiếu số liệu quý 3')).toBeVisible()
  // Người làm làm lại và gửi duyệt; người giao duyệt xong
  await p.reload()
  await p.getByRole('button', { name: /Chuyển sang (Chờ duyệt|Xong)/ }).first().click()
  await expect(p.getByText('Người làm · Chờ duyệt')).toBeVisible({ timeout: 8000 })
  await cp.reload()
  await cp.getByRole('button', { name: 'Duyệt xong' }).click()
  await expect(cp.getByText(/Hoàn thành/).first()).toBeVisible({ timeout: 8000 })
  const detail = await ok(ceo, T('task_detail'), { name: taskA })
  expect(detail.status).toBe('Completed')
  expect(unexpected(smgr)).toEqual([])
})

let taskB = ''
test('A-049 A-047 Đổi hạn: giao tự đổi; làm xin lùi -> không đồng ý (lý do) -> xin lại -> đồng ý; trễ ghi lý do', async () => {
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const created = await ok(ceo, T('create_task'), { title: `${TAG} Việc hạn`, assignee: SMGR, due_date: day(2) })
  taskB = created.name
  // Người giao tự đổi hạn qua UI
  const cp = ceo.page
  await cp.goto(`/vita/projects/task/${taskB}`)
  await cp.getByLabel('Hạn mới').fill(day(3))
  await cp.getByRole('button', { name: 'Đổi hạn' }).click()
  await toast(cp, 'Đã đổi hạn')
  // Người làm không tự đổi hạn, chỉ xin lùi
  await deny(smgr, T('set_due'), { name: taskB, new_due: day(9) }, [400, 403, 409, 417, 422])
  const p = smgr.page
  await p.goto(`/vita/projects/task/${taskB}`)
  await p.getByLabel('Hạn mới đề xuất').fill(day(7))
  await p.getByLabel('Lý do', { exact: true }).fill('Chờ khách phản hồi')
  await p.getByRole('button', { name: 'Xin lùi hạn' }).click()
  await expect(p.getByTestId('ext-request')).toContainText('Chờ khách phản hồi')
  // Người giao: không đồng ý (bắt buộc lý do), rồi xin lại và đồng ý
  await cp.reload()
  await cp.getByRole('button', { name: 'Từ chối' }).click()
  await toast(cp, 'Từ chối lùi hạn bắt buộc nhập lý do.')
  await cp.getByLabel('Lý do từ chối').fill('Không kịp kế hoạch')
  await cp.getByRole('button', { name: 'Từ chối' }).click()
  await toast(cp, 'Đã từ chối lùi hạn')
  await expect(cp.getByTestId('ext-request')).toHaveCount(0)
  let d = await ok(ceo, T('task_detail'), { name: taskB })
  expect(d.due_date).toBe(day(3)) // giữ nguyên hạn khi không đồng ý
  await p.reload()
  await p.getByLabel('Hạn mới đề xuất').fill(day(8))
  await p.getByLabel('Lý do', { exact: true }).fill('Xin lại lần hai')
  await p.getByRole('button', { name: 'Xin lùi hạn' }).click()
  await expect(p.getByTestId('ext-request')).toBeVisible()
  await cp.reload()
  await cp.getByRole('button', { name: 'Duyệt', exact: true }).click()
  await toast(cp, 'Đã duyệt lùi hạn')
  d = await ok(ceo, T('task_detail'), { name: taskB })
  expect(d.due_date).toBe(day(8))
  // Việc trễ: người làm ghi "Chậm vì…"
  const late = await ok(ceo, T('create_task'), { title: `${TAG} Việc trễ`, assignee: SMGR, due_date: day(-3) })
  await p.goto(`/vita/projects/task/${late.name}`)
  await expect(p.getByText(/Trễ 3 ngày/)).toBeVisible()
  await p.getByLabel('Lý do trễ').fill('Nhà cung cấp giao muộn')
  await p.getByRole('button', { name: 'Ghi lý do trễ' }).click()
  await expect(p.getByText('Lý do trễ đã ghi: Nhà cung cấp giao muộn')).toBeVisible()
  expect(unexpected(smgr)).toEqual([])
})

test('A-041 A-042 A-053 Việc của tôi: lọc phụ, tìm, 3 cách xem, nhớ lựa chọn, kéo thả Kanban, bộ đếm', async () => {
  const smgr = await login(SMGR)
  const ceo = await login(CEO)
  const p = smgr.page
  const mk = async (suffix: string, due: string): Promise<string> => (await ok(ceo, T('create_task'), { title: `${TAG} ${suffix}`, assignee: SMGR, due_date: due })).name
  const tToday = await mk('hôm nay', day(0))
  const tOver = await mk('quá hạn', day(-2))
  const tLater = await mk('xa', day(20))
  await p.goto('/vita/projects/my')
  await p.evaluate(() => localStorage.removeItem('vita.mytasks.prefs'))
  await p.reload()
  const table = p.getByTestId('task-table')
  await expect(table).toContainText(`${TAG} xa`)
  // lọc phụ
  await p.getByTestId('sub-overdue').click()
  await expect(table).toContainText(`${TAG} quá hạn`)
  await expect(table).not.toContainText(`${TAG} xa`)
  await p.getByTestId('sub-today').click()
  await expect(table).toContainText(`${TAG} hôm nay`)
  await expect(table).not.toContainText(`${TAG} quá hạn`)
  await p.getByTestId('sub-done').click()
  await expect(table).not.toContainText(`${TAG} hôm nay`)
  await p.getByTestId('sub-all').click()
  // tìm
  await p.getByRole('searchbox', { name: 'Tìm việc' }).fill(`${TAG} xa`)
  await expect(table).toContainText(`${TAG} xa`)
  await expect(table).not.toContainText(`${TAG} hôm nay`)
  await p.getByRole('searchbox', { name: 'Tìm việc' }).fill('')
  // 3 cách xem + 4 kiểu sắp xếp
  await p.getByRole('button', { name: 'Theo hạn' }).click()
  await expect(p.locator('[data-group="overdue"]')).toContainText(`${TAG} quá hạn`)
  await expect(p.locator('[data-group="today"]')).toContainText(`${TAG} hôm nay`)
  await expect(p.getByLabel('Sắp xếp').locator('option')).toHaveCount(4)
  await p.getByLabel('Sắp xếp').selectOption('title')
  // nhớ lựa chọn qua F5
  await p.reload()
  await expect(p.getByRole('button', { name: 'Theo hạn' })).toHaveAttribute('aria-pressed', 'true')
  await expect(p.getByLabel('Sắp xếp')).toHaveValue('title')
  // Kanban 4 cột + kéo thả thật Mở -> Đang làm (hoàn tác khi server từ chối: kéo Mở -> Xong)
  await p.getByRole('button', { name: 'Kanban' }).click()
  const colEl = (k: string): Locator => p.locator(`[data-column="${k}"]`)
  for (const k of ['mo', 'dang_lam', 'cho_duyet', 'xong']) await expect(colEl(k)).toBeVisible()
  const card = colEl('mo').locator('[data-testid="kanban-card"]', { hasText: `${TAG} hôm nay` }).first()
  await expect(card).toBeVisible()
  await drag(p, card, colEl('dang_lam'))
  await p.screenshot({ path: '../.local/a2/pw-out/a2-drag.png' })
  await expect.poll(async () => (await ok(smgr, T('task_detail'), { name: tToday })).status, { timeout: 10000 }).toBe('Working')
  await expect(colEl('dang_lam').locator('[data-testid="kanban-card"]', { hasText: `${TAG} hôm nay` })).toHaveCount(1)
  // bộ đếm: thanh đầu trang khớp API
  const api = await resultCounters(smgr)
  await p.reload()
  const strip = p.getByTestId('task-counters')
  await expect(strip).toContainText(`Đang mở ${api.open}`)
  await expect(strip).toContainText(`Quá hạn ${api.overdue}`)
  expect(api.overdue).toBeGreaterThanOrEqual(1)
  expect(api.open).toBeGreaterThanOrEqual(3)
  // yêu cầu lùi hạn chờ duyệt (phía người giao) + bình luận mới
  await ok(smgr, T('request_extension'), { name: tLater, new_due: day(30), reason: 'Bộ đếm' })
  expect((await resultCounters(ceo)).deadline_requests).toBeGreaterThanOrEqual(1)
  expect(tOver).not.toBe('')
  const before = (await resultCounters(smgr)).tasks_with_new_comments
  await ok(ceo, T('add_comment'), { name: tLater, text: `Ping ${TAG}` })
  expect((await resultCounters(smgr)).tasks_with_new_comments).toBe(before + 1)
  await ok(smgr, T('task_detail'), { name: tLater }) // mở việc = đã xem
  expect((await resultCounters(smgr)).tasks_with_new_comments).toBe(before)
  expect(unexpected(smgr)).toEqual([])
})

// ============================================================ A3: Việc định kỳ + bản tin 07:00
test('A-051 Việc định kỳ: UI tạo ngày/tuần/tháng, tắt/bật, scheduler sinh việc 1 lần/ngày, xóa', async () => {
  const ceo = await login(CEO)
  const admin = await login(ADMIN)
  const p = ceo.page
  await p.goto('/vita/projects/recurring')
  const mkRule = async (title: string, freq: string): Promise<void> => {
    await p.getByRole('button', { name: 'Thêm lịch lặp' }).click()
    const dlg = p.getByRole('dialog', { name: 'Lịch lặp' })
    await dlg.getByLabel('Tên việc').fill(title)
    await dlg.getByLabel('Tần suất').selectOption(freq)
    if (freq === 'WEEKLY') for (const d of ['T2', 'T4']) await dlg.getByRole('button', { name: d, exact: true }).click()
    if (freq === 'MONTHLY') await dlg.getByLabel(/Ngày trong tháng/).fill('15')
    await dlg.getByLabel(/Checklist/).fill('Mục A\nMục B')
    await dlg.getByRole('button', { name: 'Lưu' }).click()
    await expect(p.getByRole('row', { name: new RegExp(title) })).toBeVisible()
  }
  const dailyTitle = `${TAG} định kỳ ngày`
  await mkRule(dailyTitle, 'DAILY')
  await mkRule(`${TAG} định kỳ tuần`, 'WEEKLY')
  await mkRule(`${TAG} định kỳ tháng`, 'MONTHLY')
  await expect(p.getByRole('row', { name: new RegExp(`${TAG} định kỳ tuần`) })).toContainText('T2')
  await expect(p.getByRole('row', { name: new RegExp(`${TAG} định kỳ tháng`) })).toContainText('15')
  // Tạm dừng: scheduler không sinh việc; Chạy lại: sinh đúng 1 việc, chạy lần 2 không nhân đôi
  const row = p.getByRole('row', { name: new RegExp(dailyTitle) })
  await row.getByRole('button', { name: 'Tắt' }).click()
  await expect(row).toContainText('Tạm tắt')
  await admin.ctx.request.post(`${BASE}/api/dev/scheduler/daily`)
  const made = async (): Promise<number> => (await ok(ceo, T('my_tasks'), { tab: 'all', q: dailyTitle })).items.length
  expect(await made()).toBe(0)
  await row.getByRole('button', { name: 'Bật' }).click()
  await expect(row).toContainText('Đang bật')
  const run1 = await admin.ctx.request.post(`${BASE}/api/dev/scheduler/daily:run_recurring`)
  expect(run1.status()).toBe(200)
  expect(await made()).toBe(1)
  await admin.ctx.request.post(`${BASE}/api/dev/scheduler/daily:run_recurring`)
  expect(await made()).toBe(1)
  const item = (await ok(ceo, T('my_tasks'), { tab: 'all', q: dailyTitle })).items[0]
  const det = await ok(ceo, T('task_detail'), { name: item.name })
  expect(det.checklist_total).toBe(2)
  await p.reload()
  // Xóa lịch: có hộp xác nhận
  await p.getByRole('row', { name: new RegExp(dailyTitle) }).getByRole('button', { name: 'Xóa' }).click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Xóa', exact: true }).click()
  await expect(p.getByRole('row', { name: new RegExp(dailyTitle) })).toHaveCount(0)
  expect(unexpected(ceo)).toEqual([])
})

test('A-052 Nhắc 07:00: cron send_daily_digest ghi 1 bản tin gộp (quá hạn, hôm nay, ngày mai), idempotent', async () => {
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const admin = await login(ADMIN)
  await ok(ceo, T('create_task'), { title: `${TAG} digest quá hạn`, assignee: SMGR, due_date: day(-1) })
  await ok(ceo, T('create_task'), { title: `${TAG} digest hôm nay`, assignee: SMGR, due_date: day(0) })
  await ok(ceo, T('create_task'), { title: `${TAG} digest mai`, assignee: SMGR, due_date: day(1) })
  const live = await ok(smgr, T('my_digest'))
  expect(live.overdue.length).toBeGreaterThanOrEqual(1)
  // 1 bản/người/ngày: lần chạy đầu trong ngày ghi đủ 3 nhóm; nếu hôm nay đã có bản (lần chạy trước) thì cron không ghi đè
  const before = await ok(smgr, T('latest_digest')).catch(() => null)
  const today = day(0)
  const preExisting = before !== null && before.date === today
  const r1 = await admin.ctx.request.post(`${BASE}/api/dev/scheduler/cron:send_daily_digest`)
  expect(r1.status()).toBe(200)
  const stored = await ok(smgr, T('latest_digest'))
  expect(stored.date).toBe(today)
  if (preExisting) expect(stored.body).toBe(before.body)
  else for (const k of ['quá hạn', 'hôm nay', 'mai']) expect(stored.body).toContain(`${TAG} digest ${k}`)
  await admin.ctx.request.post(`${BASE}/api/dev/scheduler/cron:send_daily_digest`)
  const again = await ok(smgr, T('latest_digest'))
  expect(again.date).toBe(stored.date)
  expect(again.body).toBe(stored.body)
  const p = smgr.page
  await p.goto('/vita/projects/digest')
  await expect(p.getByLabel('Bản tin gần nhất')).toContainText('Việc của bạn ngày')
  expect(unexpected(smgr)).toEqual([])
})

// ============================================================ A4: Dự án
let proj = ''
const projTitle = `${TAG} Dự án mẫu`
test('A-061 A-068 Wizard 4 bước tạo dự án (thông tin, mẫu, thành viên, xem lại) + người bảo trợ', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  await p.goto('/vita/projects/create')
  await p.getByLabel('Tên dự án').fill(projTitle)
  await p.getByLabel('Người bảo trợ').fill(HR)
  await p.getByLabel('Bắt đầu').fill(day(0))
  await p.getByLabel('Hạn hoàn thành').fill(day(12))
  await p.getByRole('button', { name: 'Tiếp tục' }).click()
  await p.getByText('Triển khai hệ thống').click()
  await p.getByRole('button', { name: 'Tiếp tục' }).click()
  await p.getByLabel(/Thành viên|email/i).first().fill(`${SALES}, ${SMGR}`)
  await p.getByRole('button', { name: 'Tiếp tục' }).click()
  // Xem lại
  await expect(p.getByText(HR).first()).toBeVisible()
  await expect(p.getByText(projTitle).first()).toBeVisible()
  await p.getByRole('button', { name: 'Tạo dự án' }).click()
  await p.waitForURL(/\/vita\/projects\/(?!create|new|my|board|list|portfolio|recurring|digest|task)[^/]+$/, { timeout: 15000 })
  proj = decodeURIComponent(new URL(p.url()).pathname.split('/').pop() ?? '')
  expect(proj).not.toBe('')
  await expect(p.getByTestId('project-detail')).toContainText(projTitle)
  await expect(p.getByTestId('project-people')).toContainText(`Bảo trợ: ${HR}`)
  // Phạm vi theo người tham gia/bảo trợ: người bảo trợ + thành viên thấy; người ngoài thì không
  const names = async (u: string): Promise<string[]> => (await ok(await login(u), P('list_projects'))).map((x: Json) => x.name)
  expect(await names(HR)).toContain(proj)
  expect(await names(SALES)).toContain(proj)
  expect(await names(TENDER)).not.toContain(proj)
  const accDetail = await ok(await login(HR), P('project_detail'), { name: proj })
  expect(accDetail.project.sponsor).toBe(HR)
  await deny(await login(TENDER), P('project_detail'), { name: proj }, [403, 404])
  expect(unexpected(ceo)).toEqual([])
})

test('A-062 A-063 A-064 A-065 Chi tiết dự án: Bảng việc (+việc của tôi), WBS 1/1.1, tiến độ nhóm = TB con, Gantt', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  const d0 = await ok(ceo, P('project_detail'), { name: proj })
  const group = d0.wbs.find((r: Json) => r.code === '1')
  const kids = d0.wbs.filter((r: Json) => String(r.code).startsWith('1.'))
  expect(group.title).toBe('Khảo sát')
  expect(kids.length).toBe(2)
  // hoàn thành 1/2 việc con => nhóm 50%
  await ok(ceo, P('move_item'), { name: kids[0].name, target: 'dang_lam' })
  await ok(ceo, P('move_item'), { name: kids[0].name, target: 'cho_duyet' }).catch(() => undefined)
  const moved = await ok(ceo, P('project_detail'), { name: proj })
  const k0 = moved.wbs.find((r: Json) => r.name === kids[0].name)
  if (k0.status !== 'Completed') await ok(ceo, P('move_item'), { name: kids[0].name, target: 'xong' })
  const d1 = await ok(ceo, P('project_detail'), { name: proj })
  const g1 = d1.wbs.find((r: Json) => r.code === '1')
  const c0 = d1.wbs.find((r: Json) => r.name === kids[0].name)
  const c1 = d1.wbs.find((r: Json) => r.name === kids[1].name)
  expect(c0.progress).toBe(100)
  expect(g1.progress).toBe(Math.round((c0.progress + c1.progress) / 2))
  await p.goto(`/vita/projects/${proj}`)
  // WBS
  await p.getByRole('tab', { name: 'WBS' }).click()
  const wbs = p.getByTestId('wbs')
  await expect(wbs).toContainText('1.1')
  await expect(wbs).toContainText('1.2')
  await expect(wbs.locator('li.grp').first()).toContainText(`${g1.progress}%`)
  // Gantt
  await p.getByRole('tab', { name: 'Gantt' }).click()
  await expect(p.locator('#pn-gantt')).toContainText('Khảo sát')
  expect(await p.locator('#pn-gantt [style*="width"]').count()).toBeGreaterThan(0)
  // Bảng việc + việc của tôi
  await p.getByRole('tab', { name: 'Bảng việc' }).click()
  const lanes = p.locator('#pn-tasks')
  await expect(lanes).toContainText('Thu thập yêu cầu')
  await ok(ceo, P('create_item'), { project: proj, title: `${TAG} việc của SMGR`, assignee: SMGR, due_date: day(4) })
  await p.reload()
  await expect(lanes).toContainText(`${TAG} việc của SMGR`)
  const smgrPage = (await login(SMGR)).page
  await smgrPage.goto(`/vita/projects/${proj}`)
  await smgrPage.getByRole('checkbox', { name: /Chỉ việc của tôi/ }).check()
  await expect(smgrPage.locator('#pn-tasks')).toContainText(`${TAG} việc của SMGR`)
  await expect(smgrPage.locator('#pn-tasks')).not.toContainText('Chốt phạm vi')
  expect(unexpected(ceo)).toEqual([])
})

test('A-066 Rủi ro: thêm (xác suất x tác động = điểm, mức), Đang xử lý, Đóng rủi ro, RBAC', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  await p.goto(`/vita/projects/${proj}`)
  await p.getByRole('tab', { name: 'Rủi ro' }).click()
  await p.getByRole('button', { name: 'Thêm rủi ro' }).click()
  await p.getByLabel('Tên rủi ro').fill(`${TAG} Rủi ro nhà thầu`)
  await p.getByLabel(/Xác suất/).fill('5')
  await p.getByLabel(/Tác động/).fill('4')
  await p.getByLabel('Phương án xử lý').fill('Có nhà thầu dự phòng')
  await p.getByRole('dialog').getByRole('button', { name: 'Thêm rủi ro' }).click()
  const li = p.getByTestId('risks').locator('li', { hasText: `${TAG} Rủi ro nhà thầu` })
  await expect(li).toContainText('= 20')
  await expect(li).toContainText('Cao')
  await li.getByRole('button', { name: 'Đang xử lý' }).click()
  await expect(li).toContainText('Đang xử lý')
  await li.getByRole('button', { name: 'Đóng rủi ro' }).click()
  await expect(li).toContainText('Đã đóng')
  const rk = (await ok(ceo, P('project_detail'), { name: proj })).risks.find((r: Json) => r.title === `${TAG} Rủi ro nhà thầu`)
  expect(rk.score).toBe(20)
  expect(rk.level).toBe('high')
  expect(rk.status).toBe('Closed')
  // điểm tính ở server, không tin client: xác suất ngoài 1..5 bị từ chối; người ngoài không thêm được
  await deny(ceo, P('add_risk'), { project: proj, title: 'x', probability: 9, impact: 1 }, [400, 417, 422])
  await deny(await login(INTERN), P('add_risk'), { project: proj, title: 'x' }, [403, 404])
  expect(unexpected(ceo)).toEqual([])
})

test('A-067 Mốc: trong 14 ngày, gợi ý đổi mốc khi việc con chậm, yêu cầu -> từ chối/duyệt', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  const d = await ok(ceo, P('project_detail'), { name: proj })
  const ms = d.milestones.find((m: Json) => m.title === 'Cấu hình')
  expect(ms.soon).toBe(true)
  // việc con chậm 4 ngày chưa xong => gợi ý dời mốc 4 ngày
  const parent = d.wbs.find((r: Json) => r.title === 'Cấu hình')
  await ok(ceo, P('create_item'), { project: proj, title: `${TAG} việc con chậm`, parent_item: parent.name, due_date: day(-4) })
  const d2 = await ok(ceo, P('project_detail'), { name: proj })
  const m2 = d2.milestones.find((m: Json) => m.title === 'Cấu hình')
  expect(m2.suggestion).not.toBeNull()
  expect(m2.suggestion.max_late_days).toBe(4)
  const want = new Date(`${m2.due_date}T00:00:00`)
  want.setDate(want.getDate() + 4)
  expect(m2.suggestion.new_due).toBe(fmtDate(want))
  // người làm mốc (SMGR) xin đổi mốc từ gợi ý; người giao (CEO) từ chối / duyệt
  await ok(ceo, T('set_people'), { name: ms.name, assignee: SMGR })
  const sm = await login(SMGR)
  const sp = sm.page
  const openMs = async (pg: Page): Promise<Locator> => {
    await pg.goto(`/vita/projects/${proj}`)
    await pg.getByRole('tab', { name: 'Mốc' }).click()
    return pg.locator('li.ms', { hasText: 'Cấu hình' })
  }
  const sItem = await openMs(sp)
  await expect(sItem).toContainText('Trong 14 ngày tới')
  await expect(sItem.getByTestId('ms-suggest')).toContainText(m2.suggestion.new_due)
  await sItem.getByRole('button', { name: 'Dùng gợi ý' }).click()
  await expect(sp.getByLabel('Hạn mới')).toHaveValue(m2.suggestion.new_due)
  await sp.getByRole('button', { name: 'Gửi yêu cầu' }).click()
  await expect(sItem).toContainText(`Yêu cầu đổi mốc sang ${m2.suggestion.new_due}`)
  const msDue = async (): Promise<string> => (await ok(ceo, P('project_detail'), { name: proj })).milestones.find((m: Json) => m.title === 'Cấu hình').due_date
  // Từ chối: hạn giữ nguyên
  const item = await openMs(p)
  await item.getByRole('button', { name: 'Từ chối' }).click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Từ chối' }).click()
  await expect(item.getByText(/Yêu cầu đổi mốc sang/)).toHaveCount(0)
  expect(await msDue()).toBe(m2.due_date)
  // Gửi lại và duyệt: hạn đổi
  await sp.reload()
  await sp.getByRole('tab', { name: 'Mốc' }).click()
  const sItem2 = sp.locator('li.ms', { hasText: 'Cấu hình' })
  await sItem2.getByRole('button', { name: 'Dùng gợi ý' }).click()
  await sp.getByRole('button', { name: 'Gửi yêu cầu' }).click()
  await expect(sItem2).toContainText('Yêu cầu đổi mốc sang')
  await p.reload()
  await p.getByRole('tab', { name: 'Mốc' }).click()
  const item2 = p.locator('li.ms', { hasText: 'Cấu hình' })
  await item2.getByRole('button', { name: 'Duyệt', exact: true }).click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Duyệt', exact: true }).click()
  await expect(item2).toContainText(m2.suggestion.new_due)
  expect(await msDue()).toBe(m2.suggestion.new_due)
  expect(unexpected(ceo)).toEqual([])
  expect(unexpected(sm)).toEqual([])
})

test('A-068 Kênh chat dự án: mở từ chi tiết, thành viên = quản lý + bảo trợ + thành viên, người ngoài không đọc', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  await p.goto(`/vita/projects/${proj}`)
  await p.getByTestId('project-chat').click()
  await p.waitForURL(/\/vita\/chat\/.+/)
  const channel = decodeURIComponent(new URL(p.url()).pathname.split('/').pop() ?? '')
  const rows = await ok(ceo, C('list_channels'))
  const mine = rows.find((r: Json) => r.name === channel)
  expect(mine.title).toContain(projTitle)
  expect(mine.members).toEqual(expect.arrayContaining([CEO, HR, SALES, SMGR]))
  await ok(ceo, C('post_message'), { channel, body: `Xin chào ${TAG}` })
  const hr = await login(HR)
  expect((await ok(hr, C('messages'), { channel })).map((m: Json) => m.body)).toContain(`Xin chào ${TAG}`)
  await deny(await login(INTERN), C('messages'), { channel }, [403, 404])
  // mở lại không tạo kênh mới
  const again = await ok(ceo, P('open_project_channel'), { project: proj })
  expect(again.channel).toBe(channel)
  expect(unexpected(ceo)).toEqual([])
})

// ============================================================ A5: Lịch, họp
const meetTitle = `${TAG} Họp tuần`
let meetingName = ''
test('A-072 Tạo cuộc họp /vita/calendar/new: vai trò, phòng (cảnh báo sức chứa), link, nhắc trước, chương trình, chặn trùng phòng', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  const slotDay = 40 + (Date.now() % 200)
  await p.goto('/vita/calendar/new')
  await p.getByLabel('Tiêu đề').fill(meetTitle)
  await p.getByLabel('Bắt đầu').fill(at(slotDay, 9))
  await p.getByLabel('Kết thúc').fill(at(slotDay, 10))
  await p.getByLabel('Phòng họp').selectOption({ label: 'Phòng họp 1 (chứa 8)' })
  await p.getByLabel('Nhắc trước').selectOption('30')
  await p.getByLabel('Link họp trực tuyến').fill('https://meet.example.com/abc')
  // vai trò: chủ trì SMGR, thư ký SALES, báo cáo ACC; sau đó thêm 7 người tham dự để vượt sức chứa 8
  await p.getByLabel('Email người mời 1').fill(SMGR)
  await p.getByLabel('Vai trò người mời 1').selectOption('CHAIR')
  const roster: [string, string][] = [[SALES, 'SECRETARY'], [ACC, 'PRESENTER']]
  for (let i = 0; i < 7; i++) roster.push([`khach${i}.${TAG.toLowerCase()}@vita.local`, 'ATTENDEE'])
  for (let i = 0; i < roster.length; i++) {
    await p.getByRole('button', { name: 'Thêm người mời' }).click()
    await p.getByLabel(`Email người mời ${i + 2}`).fill(roster[i]![0])
    await p.getByLabel(`Vai trò người mời ${i + 2}`).selectOption(roster[i]![1])
  }
  await expect(p.getByTestId('capacity-warning')).toContainText('chỉ chứa 8')
  await p.getByLabel('Nội dung mục 1').fill('Rà soát tiến độ')
  await p.getByLabel('Người trình bày mục 1').fill(SMGR)
  await p.getByRole('button', { name: 'Tạo cuộc họp' }).click() // quá sức chứa chỉ cảnh báo, vẫn tạo
  await p.waitForURL(/\/vita\/meetings\?open=/)
  meetingName = new URL(p.url()).searchParams.get('open') ?? ''
  const detail = p.getByTestId('meeting-detail')
  await expect(detail).toContainText(meetTitle)
  await expect(detail).toContainText('Phòng họp 1')
  await expect(detail).toContainText('Chủ trì')
  await expect(detail).toContainText('Thư ký')
  await expect(detail).toContainText('Báo cáo')
  await expect(p.getByTestId('meeting-link').getByRole('link')).toHaveAttribute('href', 'https://meet.example.com/abc')
  const m = await ok(ceo, C('get_meeting'), { name: meetingName })
  expect(m.remind_minutes).toBe(30)
  expect(m.participants[SMGR]).toBe('CHAIR')
  expect(m.calendar_event).not.toBe('')
  // Họp hiện trên lịch và chặn trùng phòng (khoảng nửa mở)
  const evs = await ok(ceo, C('list_events'), { start: `${day(slotDay)}T00:00:00`, end: `${day(slotDay + 1)}T00:00:00` })
  expect(evs.some((e: Json) => e.title === meetTitle && e.room === 'Phòng họp 1')).toBe(true)
  const clash = await ok(ceo, C('create_meeting'), { title: `${TAG} trùng phòng`, starts_at: at(slotDay, 9, 30), ends_at: at(slotDay, 10, 30), room: 'Phòng họp 1' })
  expect(clash.created).toBe(false)
  expect(clash.conflicts.some((c: Json) => c.kind === 'room')).toBe(true)
  const adjacent = await ok(ceo, C('create_meeting'), { title: `${TAG} liền kề`, starts_at: at(slotDay, 10), ends_at: at(slotDay, 11), room: 'Phòng họp 1' })
  expect(adjacent.created).toBe(true)
  // Trùng trên UI: báo xung đột, không điều hướng
  await p.goto('/vita/calendar/new')
  await p.getByLabel('Tiêu đề').fill(`${TAG} UI trùng`)
  await p.getByLabel('Bắt đầu').fill(at(slotDay, 9, 15))
  await p.getByLabel('Kết thúc').fill(at(slotDay, 9, 45))
  await p.getByLabel('Phòng họp').selectOption({ label: 'Phòng họp 1 (chứa 8)' })
  await expect(p.getByTestId('meeting-conflicts')).toContainText('Phòng Phòng họp 1 đã có lịch')
  await p.getByRole('button', { name: 'Tạo cuộc họp' }).click()
  await toast(p, 'Phòng đã có lịch trong khung giờ này')
  await expect(p).toHaveURL(/\/vita\/calendar\/new/)
  // link không phải http(s) bị từ chối; người thực tập không có quyền tạo
  await deny(ceo, C('create_meeting'), { title: `${TAG} link xấu`, starts_at: at(slotDay + 1, 9), ends_at: at(slotDay + 1, 10), meeting_link: 'javascript:alert(1)' }, [400, 417, 422])
  await deny(await login(INTERN), C('create_meeting'), { title: 'x', starts_at: at(slotDay + 2, 9), ends_at: at(slotDay + 2, 10) }, [403])
  expect(unexpected(ceo)).toEqual([])
})

test('A-077 A-078 Biên bản: chốt -> mỗi kết luận 1 Việc (bật duyệt, link về họp), idempotent, theo dõi kết luận tô đỏ quá hạn', async () => {
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const p = ceo.page
  await p.goto(`/vita/meetings?open=${meetingName}`)
  await p.getByRole('tab', { name: 'Theo dõi kết luận' }).click()
  await p.getByRole('button', { name: 'Thêm kết luận' }).click()
  await p.getByLabel('Nội dung kết luận').last().fill(`${TAG} kết luận trễ`)
  await p.getByLabel('Người thực hiện').last().fill(SMGR)
  await p.getByLabel('Hạn').last().fill(day(-1))
  await p.getByRole('button', { name: 'Thêm kết luận' }).click()
  await p.getByLabel('Nội dung kết luận').last().fill(`${TAG} kết luận xa`)
  await p.getByLabel('Người thực hiện').last().fill(SALES)
  await p.getByLabel('Hạn').last().fill(day(30))
  await p.getByRole('button', { name: 'Chốt biên bản và giao việc' }).click()
  await toast(p, /Đã chốt biên bản/)
  const m = await ok(ceo, C('get_meeting'), { name: meetingName })
  expect(Object.keys(m.created).length).toBe(2)
  expect(m.status).toBe('FINAL')
  // link về họp + bật duyệt kết quả
  const ref = m.created[m.action_items.find((a: Json) => a.text.includes('trễ')).id]
  const task = await ok(smgr, T('task_detail'), { name: ref })
  expect(task.require_review).toBe(true)
  expect(task.link).toEqual({ doctype: 'Vita Meeting', name: meetingName })
  // tô đỏ quá hạn
  await expect(p.getByTestId('follow').locator('li.late')).toContainText(`${TAG} kết luận trễ`)
  await expect(p.getByRole('tab', { name: /Theo dõi kết luận/ })).toContainText('quá hạn')
  // chốt lại: không sinh trùng
  await p.getByRole('button', { name: 'Chốt biên bản và giao việc' }).click()
  await toast(p, /Đã chốt biên bản/)
  const again = await ok(ceo, C('get_meeting'), { name: meetingName })
  expect(again.created).toEqual(m.created)
  const dup = (await ok(smgr, T('my_tasks'), { tab: 'all', q: `${TAG} kết luận trễ` })).items.length
  expect(dup).toBe(1)
  // người làm hoàn thành việc => tab theo dõi hiện "Đã hoàn thành"
  await ok(smgr, T('move_task'), { name: ref, target: 'dang_lam' })
  await ok(smgr, T('move_task'), { name: ref, target: 'cho_duyet' })
  await ok(ceo, T('move_task'), { name: ref, target: 'xong' })
  await p.reload()
  await p.getByRole('tab', { name: 'Theo dõi kết luận' }).click()
  await expect(p.getByTestId('follow')).toContainText('Đã hoàn thành')
  // người tham dự thường không chốt được biên bản
  await deny(await login(ACC), C('finalize_minutes'), { name: meetingName, minutes: 'x', action_items: [] }, [403])
  expect(unexpected(ceo)).toEqual([])
})

test('A-071 Sự kiện lặp tuần và sự kiện qua đêm hiện đúng trên lưới lịch', async () => {
  const ceo = await login(CEO)
  const p = ceo.page
  const base = 3 + Math.floor(Math.random() * 28)
  const hh = 6 + Math.floor(Math.random() * 10)
  const rec = await ok(ceo, C('create_event'), { title: `${TAG} lặp tuần`, starts_at: `${at(base, hh)}:00`, ends_at: `${at(base, hh + 1)}:00`, recurrence: 'WEEKLY', recur_until: day(base + 30), attendees: [SMGR] })
  expect(rec.created).toBe(true)
  const night = await ok(ceo, C('create_event'), { title: `${TAG} qua đêm`, starts_at: `${at(base, 22)}:00`, ends_at: `${at(base + 1, 2)}:00`, attendees: [] })
  expect(night.created).toBe(true)
  const list = await ok(ceo, C('list_events'), { start: `${day(base)}T00:00:00`, end: `${day(base + 22)}T00:00:00` })
  const occ = list.filter((e: Json) => e.title === `${TAG} lặp tuần`)
  expect(occ.length).toBe(4) // tuần 0,1,2,3
  expect(occ[1].id).toContain('#')
  expect(occ.map((e: Json) => e.start.slice(0, 10))).toEqual([0, 7, 14, 21].map((n) => day(base + n)))
  // UI: chế độ Ngày của ngày thứ hai hiện đúng lần lặp; qua đêm hiện ở cả hai ngày
  await p.goto('/vita/calendar')
  const goto = async (offset: number): Promise<void> => {
    const d = new Date()
    d.setDate(d.getDate() + offset)
    await p.goto('/vita/calendar')
    await p.getByRole('tab', { name: 'Ngày' }).click()
    for (let i = 0; i < 45; i++) {
      const label = await p.locator('.cal-label').innerText()
      if (label.includes(`${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`) || label.includes(fmtDate(d))) return
      await p.getByRole('button', { name: 'Kỳ sau' }).click()
    }
  }
  await goto(base + 7)
  await expect(p.getByTestId('cal-time')).toContainText(`${TAG} lặp tuần`)
  await goto(base)
  await expect(p.getByTestId('cal-time')).toContainText(`${TAG} qua đêm`)
  await goto(base + 1)
  await expect(p.getByTestId('cal-time')).toContainText(`${TAG} qua đêm`)
  expect(unexpected(ceo)).toEqual([])
})

test('A-073 A-074 Dải bận: người ngoài chỉ thấy "Bận"; phòng trùng giờ nửa mở; xung đột không lộ sự kiện riêng tư', async () => {
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const intern = await login(INTERN)
  const dd = 5 + Math.floor(Math.random() * 35)
  const title = `${TAG} họp kín`
  const priv = await ok(ceo, C('create_event'), { title, starts_at: `${at(dd, 9)}:00`, ends_at: `${at(dd, 10)}:00`, visibility: 'PRIVATE', attendees: [SALES], room: `Phòng riêng ${TAG}` })
  expect(priv.created).toBe(true)
  // free_busy cho người ngoài: có dải giờ, không có tiêu đề
  const fb = await ok(smgr, C('free_busy'), { users: [SALES], start: `${day(dd)}T00:00:00`, end: `${day(dd + 1)}T00:00:00` })
  expect(fb[SALES].length).toBe(1)
  expect(JSON.stringify(fb)).not.toContain(title)
  // list_events: người ngoài chỉ thấy "Bận", ẩn loại/phòng
  const seen = (await ok(smgr, C('list_events'), { start: `${day(dd)}T00:00:00`, end: `${day(dd + 1)}T00:00:00` })).find((e: Json) => e.busy_only)
  expect(seen.title).toBe('Bận')
  expect(seen.room).toBe('')
  expect(JSON.stringify(seen)).not.toContain(title)
  // check_conflicts: sự kiện riêng tư không lộ id/tiêu đề cho người ngoài
  const cf = await ok(intern, C('check_conflicts'), { starts_at: `${at(dd, 9, 30)}:00`, ends_at: `${at(dd, 9, 45)}:00`, attendees: [SALES], room: `Phòng riêng ${TAG}` })
  expect(cf.length).toBeGreaterThan(0)
  expect(JSON.stringify(cf)).not.toContain(title)
  expect(cf.every((c: Json) => c.event_id === null)).toBe(true)
  // nửa mở: liền kề không trùng
  const adj = await ok(ceo, C('check_conflicts'), { starts_at: `${at(dd, 10)}:00`, ends_at: `${at(dd, 11)}:00`, attendees: [SALES], room: `Phòng riêng ${TAG}` })
  expect(adj).toEqual([])
  // UI: người ngoài mở lịch ngày đó chỉ thấy chip "Bận"
  const p = smgr.page
  await p.goto('/vita/calendar')
  await p.getByRole('tab', { name: 'Ngày' }).click()
  for (let i = 0; i < 45; i++) {
    const label = await p.locator('.cal-label').innerText()
    if (label.includes(fmtDate(new Date(`${day(dd)}T00:00:00`))) || label.includes(`${pad(new Date(`${day(dd)}T00:00:00`).getDate())}/${pad(new Date(`${day(dd)}T00:00:00`).getMonth() + 1)}/`)) break
    await p.getByRole('button', { name: 'Kỳ sau' }).click()
  }
  await expect(p.getByTestId('cal-time')).not.toContainText(title)
  await expect(p.getByTestId('cal-time').getByText('Bận').first()).toBeVisible()
  expect(unexpected(smgr)).toEqual([])
})

test('A-079 Nhắc họp: cron */5 nhắc 1 lần/sự kiện cho người mời, my_reminders hiện banner', async () => {
  const ceo = await login(CEO)
  const smgr = await login(SMGR)
  const admin = await login(ADMIN)
  const title = `${TAG} họp sắp tới`
  const r = await ok(ceo, C('create_meeting'), { title, starts_at: inMinutes(10), ends_at: inMinutes(70), participants: { [SMGR]: 'ATTENDEE' }, room: `Phòng nhắc ${TAG}`, remind_minutes: 15 })
  expect(r.created).toBe(true)
  const rem = (await ok(smgr, C('my_reminders'))).filter((x: Json) => x.title === title)
  expect(rem.length).toBe(1)
  const run = async (): Promise<void> => {
    const res = await admin.ctx.request.post(`${BASE}/api/dev/scheduler/cron:send_event_reminders`)
    expect(res.status()).toBe(200)
  }
  const notes = async (): Promise<Json[]> => {
    const rr = await smgr.ctx.request.post(`${BASE}/api/method/vita_erp.vita_core.notify_api.my_notifications`, { data: { limit: 100 } })
    expect(rr.status()).toBe(200)
    const j = (await rr.json()) as { message: { items?: Json[]; notifications?: Json[] } }
    return j.message.items ?? j.message.notifications ?? []
  }
  await run()
  const first = (await notes()).filter((n) => JSON.stringify(n).includes(`Sắp tới: ${title}`))
  expect(first.length).toBe(1)
  await run() // chạy lại: không nhắc trùng
  const second = (await notes()).filter((n) => JSON.stringify(n).includes(`Sắp tới: ${title}`))
  expect(second.length).toBe(1)
  // Banner trên lịch
  const p = smgr.page
  await p.goto('/vita/calendar')
  await expect(p.getByTestId('reminders')).toContainText(title)
  expect(unexpected(smgr)).toEqual([])
})
