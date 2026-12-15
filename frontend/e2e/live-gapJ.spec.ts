// Gap J trên dev-live thật (API 8010 + Vite 5210): Hộp thư 3 cột, Kênh/Ad Spend/CIR/bài đăng, Tri thức nội bộ (duyệt bài),
// RSVP lịch. CRUD + F5 giữ dữ liệu + RBAC + 0 console.error/HTTP>=400 ngoài các lỗi trung thực có chủ đích.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-gapJ --workers=4 --reporter=dot
// Dữ liệu ghi thật vào SQLite dev, gắn TAG riêng nên chạy lại được. Ảnh 1440/768/390 vào reports/live_visual_proof/.
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `GJ${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const CEO = 'ceo@vita.local'
const SALES = 'sales@vita.local'
const SMGR = 'sales.mgr@vita.local'
const INTERN = 'intern@vita.local'
const WEBCHAT = 'webchat:web-1:gj-khach-1'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]
// Lỗi trung thực có chủ đích (chưa cấu hình khoá ngoài): server trả 4xx/5xx và trình duyệt ghi console.error tương ứng.
const EXPECTED = /update_contact|send_payment_link|send_reply|sync_posts|sync_ad_spend|post_comments|Failed to load resource/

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
  const url = `${BASE}/api/method/vita_erp.modules.${method}`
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

const unexpected = (s: Sess): string[] => s.errors.filter((e) => !EXPECTED.test(e))

async function shots(s: Sess, name: string, path: string, ready: string): Promise<void> {
  mkdirSync(PROOF_DIR, { recursive: true })
  for (const [w, h] of WIDTHS) {
    await s.page.setViewportSize({ width: w, height: h })
    await s.page.goto(path)
    await s.page.locator(ready).first().waitFor({ timeout: 15000 })
    await s.page.screenshot({ path: resolve(PROOF_DIR, `gapJ_${name}_${w}.png`) })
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

test.describe('Hộp thư đa kênh', () => {
  test('mở hội thoại, trả lời Webchat, F5 giữ tin', async () => {
    const s = await login(CEO)
    await s.page.goto('/vita/omnichannel')
    await expect(s.page.getByTestId(`conv-${WEBCHAT}`)).toBeVisible()
    await s.page.getByTestId(`conv-${WEBCHAT}`).click()
    const log = s.page.getByTestId('thread-log')
    await expect(log.locator('.bubble[data-dir="IN"]').first()).toBeVisible()
    const before = await log.locator('.bubble').count()
    const text = `Báo giá ${TAG}: 20 hộp, giao Quận 7 trong ngày.`
    await s.page.getByTestId('reply-text').fill(text)
    await s.page.getByTestId('reply-send').click()
    await expect(log.locator('.bubble[data-dir="OUT"]', { hasText: TAG })).toBeVisible()
    expect(await log.locator('.bubble').count()).toBe(before + 1)
    // F5: tin đã ghi ở server
    await s.page.reload()
    await s.page.getByTestId(`conv-${WEBCHAT}`).click()
    await expect(s.page.getByTestId('thread-log').locator('.bubble[data-dir="OUT"]', { hasText: TAG })).toBeVisible()
    // Webchat: trả lời xong chuyển Chờ khách
    await expect(s.page.getByTestId('thread-status')).toHaveValue('WAITING_CUSTOMER')
    expect(unexpected(s)).toEqual([])
  })

  test('cập nhật hồ sơ, gắn quảng cáo/bài đăng, nhận về tôi, đổi trạng thái; F5 giữ', async () => {
    const s = await login(CEO)
    await s.page.goto('/vita/omnichannel')
    await s.page.getByTestId(`conv-${WEBCHAT}`).click()
    await s.page.getByTestId('ct-name').fill(`Khách GJ ${TAG}`)
    await s.page.getByTestId('ct-ref').fill(`CTV-${TAG}`)
    await s.page.getByTestId('ct-note').fill(`Ghi chú ${TAG}`)
    await s.page.getByTestId('ct-save').click()
    await expect(s.page.getByTestId('thread-name')).toHaveText(`Khách GJ ${TAG}`)
    await s.page.getByTestId('at-ad').fill(`AD-${TAG}`)
    await s.page.getByTestId('at-post').fill(`POST-${TAG}`)
    await s.page.getByTestId('at-save').click()
    await s.page.getByTestId('take-over').click()
    await expect(s.page.getByTestId('assignee')).toHaveValue(CEO)
    await s.page.getByTestId('thread-status').selectOption('DONE')
    await expect(s.page.getByTestId('tab-DONE')).toContainText(/\d/)
    // SĐT sai bị server từ chối, không lưu
    await s.page.getByTestId('ct-phone').fill('12345')
    await s.page.getByTestId('ct-save').click()
    await expect(s.page.locator('.btoast.error').first()).toBeVisible()
    // F5
    await s.page.reload()
    await s.page.getByTestId(`conv-${WEBCHAT}`).click()
    await expect(s.page.getByTestId('ct-ref')).toHaveValue(`CTV-${TAG}`)
    await expect(s.page.getByTestId('ct-note')).toHaveValue(`Ghi chú ${TAG}`)
    await expect(s.page.getByTestId('at-ad')).toHaveValue(`AD-${TAG}`)
    await expect(s.page.getByTestId('at-post')).toHaveValue(`POST-${TAG}`)
    await expect(s.page.getByTestId('ct-phone')).toHaveValue('0988777666')
    await expect(s.page.getByTestId('assignee')).toHaveValue(CEO)
    await expect(s.page.getByTestId('thread-status')).toHaveValue('DONE')
    // Bộ lọc: Của tôi + tìm theo SĐT
    await s.page.getByTestId('inbox-mine').check()
    await expect(s.page.getByTestId(`conv-${WEBCHAT}`)).toBeVisible()
    await s.page.getByTestId('inbox-mine').uncheck()
    await s.page.getByTestId('inbox-q').fill('0988777666')
    await expect(s.page.locator('[data-testid^="conv-"]')).toHaveCount(1)
    // trả lại Mở cho lần chạy sau
    await s.page.getByTestId('thread-status').selectOption('OPEN')
    expect(unexpected(s)).toEqual([])
  })

  test('link thanh toán và trả lời Zalo báo trung thực khi chưa cấu hình', async () => {
    const s = await login(CEO)
    await s.page.goto('/vita/omnichannel')
    await s.page.getByTestId(`conv-${WEBCHAT}`).click()
    await s.page.getByTestId('pay-amount').fill('1900000')
    await s.page.getByTestId('pay-send').click()
    await expect(s.page.getByTestId('pay-error')).toContainText(/chưa|Chưa/)
    // Không có tin giả: số bong bóng không tăng vì link
    const zalo = s.page.locator('[data-testid^="conv-"]', { hasText: 'Chị Mai' })
    await zalo.first().click()
    await s.page.getByTestId('reply-text').fill(`Chào chị ${TAG}`)
    await s.page.getByTestId('reply-send').click()
    await expect(s.page.locator('.btoast.error').first()).toBeVisible()
    await expect(s.page.getByTestId('thread-log').locator('.bubble', { hasText: TAG })).toHaveCount(0)
    expect(unexpected(s)).toEqual([])
  })

  test('RBAC: thực tập và trưởng phòng không có quyền hộp thư; API 403', async () => {
    const i = await login(INTERN)
    expect((await raw(i, 'omnichannel.api.list_inbox', {}, 'GET')).status).toBe(403)
    const m = await login(SMGR)
    expect((await raw(m, 'omnichannel.api.send_reply', { conv: WEBCHAT, text: 'x' })).status).toBe(403)
    expect((await raw(m, 'omnichannel.api.save_ad_spend', { data: {} })).status).toBe(403)
    await i.page.goto('/vita/omnichannel')
    await expect(i.page.getByTestId('inbox')).toHaveCount(0)
    expect(i.errors.filter((e) => /pageerror/.test(e))).toEqual([])
  })

  test('ảnh 1440/768/390', async () => {
    const s = await login(CEO)
    await s.page.goto('/vita/omnichannel')
    mkdirSync(PROOF_DIR, { recursive: true })
    for (const [w, h] of WIDTHS) {
      await s.page.setViewportSize({ width: w, height: h })
      await s.page.goto('/vita/omnichannel')
      await s.page.getByTestId(`conv-${WEBCHAT}`).click()
      await expect(s.page.getByTestId('thread-log')).toBeVisible()
      await s.page.screenshot({ path: resolve(PROOF_DIR, `gapJ_inbox_${w}.png`) })
    }
    await s.page.setViewportSize({ width: 1440, height: 900 })
  })
})

test.describe('Kênh, quảng cáo, bài đăng', () => {
  test('nhập chi phí, CIR, F5, xoá; kênh bật/tắt; đồng bộ báo thiếu khoá', async () => {
    const s = await login(CEO)
    await s.page.goto('/vita/omnichannel/marketing')
    await s.page.getByTestId('mk-tab-ads').click()
    const cid = `CMP-${TAG}`
    await s.page.getByTestId('sp-id').fill(cid)
    await s.page.getByTestId('sp-name').fill(`Chiến dịch ${TAG}`)
    await s.page.getByTestId('sp-spend').fill('2500000')
    await s.page.getByTestId('sp-revenue').fill('10000000')
    await s.page.getByTestId('sp-leads').fill('5')
    await s.page.getByTestId('sp-save').click()
    const row = s.page.getByRole('row', { name: new RegExp(`Chiến dịch ${TAG}`) })
    await expect(row).toContainText('25.0%') // CIR = 2.5tr / 10tr
    await expect(row).toContainText('500.000') // chi phí/lead
    // F5 giữ dữ liệu
    await s.page.reload()
    await s.page.getByTestId('mk-tab-ads').click()
    await expect(s.page.getByRole('row', { name: new RegExp(`Chiến dịch ${TAG}`) })).toBeVisible()
    await expect(s.page.getByTestId('kpi-cir')).toContainText('%')
    // Nhập lại cùng ngày/chiến dịch: cập nhật, không nhân đôi
    await s.page.getByTestId('sp-id').fill(cid)
    await s.page.getByTestId('sp-name').fill(`Chiến dịch ${TAG}`)
    await s.page.getByTestId('sp-spend').fill('3000000')
    await s.page.getByTestId('sp-revenue').fill('10000000')
    await s.page.getByTestId('sp-save').click()
    await expect(s.page.getByRole('row', { name: new RegExp(`Chiến dịch ${TAG}`) })).toContainText('30.0%')
    // Đồng bộ Meta: thiếu khoá -> báo rõ, không dữ liệu giả
    await s.page.getByTestId('sync-yesterday').click()
    await expect(s.page.locator('.btoast.error', { hasText: /khoá|cấu hình/ }).first()).toBeVisible()
    // Xoá dòng vừa tạo
    await s.page.getByTestId(`sp-del-${cid}-${new Date().toISOString().slice(0, 10)}`).click()
    await s.page.getByRole('alertdialog').getByRole('button', { name: 'Xoá' }).click()
    await expect(s.page.getByRole('row', { name: new RegExp(`Chiến dịch ${TAG}`) })).toHaveCount(0)
    // Kênh: bật/tắt tài khoản, thêm rồi xoá
    await s.page.getByTestId('mk-tab-channels').click()
    await expect(s.page.getByTestId('ch-zalo')).toContainText('Chưa cấu hình khoá')
    await s.page.getByTestId('acc-channel').selectOption('webchat')
    await s.page.getByTestId('acc-id').fill(`site-${TAG}`)
    await s.page.getByTestId('acc-name').fill(`Webchat ${TAG}`)
    await s.page.getByTestId('acc-add').click()
    await expect(s.page.getByTestId('ch-webchat')).toContainText(`Webchat ${TAG}`)
    await s.page.getByTestId(`acc-toggle-site-${TAG}`).click()
    await expect(s.page.getByTestId('ch-webchat').locator('li', { hasText: `Webchat ${TAG}` })).toContainText('Tắt')
    await s.page.reload()
    await expect(s.page.getByTestId('ch-webchat')).toContainText(`Webchat ${TAG}`)
    await s.page.getByTestId('ch-webchat').locator('li', { hasText: `Webchat ${TAG}` }).getByRole('button', { name: 'Xoá' }).click()
    await s.page.getByRole('alertdialog').getByRole('button', { name: 'Xoá' }).click()
    await expect(s.page.getByTestId('ch-webchat')).not.toContainText(`Webchat ${TAG}`)
    // Bài đăng: chưa có khoá -> báo rõ
    await s.page.getByTestId('mk-tab-posts').click()
    await s.page.getByTestId('sync-posts').click()
    await expect(s.page.locator('.btoast.error', { hasText: /khoá|cấu hình/ }).first()).toBeVisible()
    expect(unexpected(s)).toEqual([])
  })

  test('RBAC: nhân viên không có quyền; ảnh', async () => {
    const m = await login(SMGR)
    expect((await raw(m, 'omnichannel.api.list_ad_spend', {}, 'GET')).status).toBe(403)
    const s = await login(CEO)
    await shots(s, 'marketing', '/vita/omnichannel/marketing', '[data-testid="marketing"]')
  })
})

test.describe('Tri thức nội bộ', () => {
  test('soạn, gửi duyệt, người khác duyệt, F5, cổng công khai', async () => {
    const author = await login(SALES)
    await author.page.goto('/vita/knowledge')
    await author.page.getByTestId('kb-new').click()
    const title = `Quy trình ${TAG}`
    await author.page.getByTestId('kb-title').fill(title)
    await author.page.getByTestId('kb-category').fill('GJ')
    await author.page.getByTestId('kb-body').fill(`Bước 1: nhận yêu cầu. Bước 2: báo giá. Mã ${TAG}.`)
    await author.page.getByTestId('kb-save').click()
    await expect(author.page.getByTestId('kb-doc-title')).toHaveText(title)
    await author.page.getByTestId('kb-submit').click()
    await expect(author.page.getByTestId('kb-reader')).toContainText('Chờ duyệt')
    // Tác giả không thấy panel duyệt của chính bài mình
    await expect(author.page.getByTestId('kb-review')).toHaveCount(0)
    const slug = `quy-trinh-${TAG.toLowerCase()}`
    // Nhân viên không có quyền duyệt qua API
    const list = (await raw(author, 'collab.api.knowledge.list_articles', { q: TAG }, 'GET')).msg
    const name = list.items.find((a: Json) => a.slug === slug).name
    expect((await raw(author, 'collab.api.knowledge.review_article', { name, decision: 'approve' })).status).toBe(403)
    // Bản nháp chưa duyệt không ra cổng công khai (guest/CEO đều 404 hoặc module tắt)
    const pre = await raw(author, 'portal_miniapp.api.kb_public_get', { slug }, 'GET')
    expect([403, 404]).toContain(pre.status)

    const boss = await login(CEO)
    await boss.page.goto('/vita/knowledge')
    await boss.page.getByTestId('kb-tab-pending_review').click()
    await boss.page.getByTestId(`kb-item-${slug}`).click()
    // Từ chối cần lý do
    await boss.page.getByTestId('kb-reject').click()
    await expect(boss.page.locator('.btoast.error').first()).toBeVisible()
    await boss.page.getByTestId('kb-reject-text').fill(`Thiếu số liệu ${TAG}`)
    await boss.page.getByTestId('kb-reject').click()
    await expect(boss.page.getByTestId('kb-reject-note')).toContainText(`Thiếu số liệu ${TAG}`)
    // Tác giả sửa và gửi lại
    await author.page.reload()
    await author.page.getByTestId(`kb-item-${slug}`).click()
    await expect(author.page.getByTestId('kb-reject-note')).toContainText(TAG)
    await author.page.getByTestId('kb-edit').click()
    await author.page.getByTestId('kb-body').fill(`Bước 1: nhận yêu cầu. Bước 2: báo giá. Bước 3: chốt đơn. Mã ${TAG}.`)
    await author.page.getByTestId('kb-save').click()
    await author.page.getByTestId('kb-submit').click()
    // CEO duyệt và công khai
    await boss.page.reload()
    await boss.page.getByTestId('kb-tab-pending_review').click()
    await boss.page.getByTestId(`kb-item-${slug}`).click()
    await boss.page.getByTestId('kb-public').check()
    await boss.page.getByTestId('kb-approve').click()
    await expect(boss.page.getByTestId('kb-reader')).toContainText('Đã xuất bản')
    await expect(boss.page.getByTestId('kb-reader')).toContainText('Công khai ra cổng khách')
    // F5 giữ trạng thái
    await boss.page.reload()
    await boss.page.getByTestId('kb-tab-published').click()
    await boss.page.getByTestId(`kb-item-${slug}`).click()
    await expect(boss.page.getByTestId('kb-reader')).toContainText('Bước 3: chốt đơn')
    // Cổng khách: đọc theo slug (chỉ khi module portal bật; tắt thì 403 ERR_MODULE_DISABLED)
    const pub = await raw(author, 'portal_miniapp.api.kb_public_get', { slug }, 'GET')
    if (pub.status === 200) expect(pub.msg.title).toBe(title)
    else expect(pub.status).toBe(403)
    expect(unexpected(author)).toEqual([])
    expect(unexpected(boss)).toEqual([])
  })

  test('RBAC thực tập: đọc bài đã xuất bản, không soạn; ảnh', async () => {
    const i = await login(INTERN)
    expect((await raw(i, 'collab.api.knowledge.save_article', { title: 'x', answer: 'y' })).status).toBe(403)
    await i.page.goto('/vita/knowledge')
    await expect(i.page.getByTestId('kb')).toBeVisible()
    await expect(i.page.getByTestId('kb-new')).toHaveCount(0)
    const items = (await raw(i, 'collab.api.knowledge.list_articles', {}, 'GET')).msg.items as Json[]
    expect(items.every((a) => a.status === 'published')).toBe(true) // nháp của người khác không lộ
    const s = await login(CEO)
    await shots(s, 'knowledge', '/vita/knowledge', '[data-testid="kb"]')
  })
})

test.describe('Lịch: RSVP', () => {
  test('người được mời trả lời, tổ chức thấy, F5 giữ', async () => {
    const ceo = await login(CEO)
    const sales = await login(SALES)
    // Seed đặt lịch theo NGÀY ĐỊA PHƯƠNG (TODAY + 2); cửa sổ truy vấn cũng phải theo ngày địa phương.
    const localDay = (d: Date): string => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
    const day = new Date(Date.now() + 2 * 86400000)
    const lo = `${localDay(day)}T00:00:00`
    const hi = `${localDay(new Date(day.getTime() + 86400000))}T00:00:00`
    const evs = (await raw(sales, 'collab.api.collab.list_events', { start: lo, end: hi }, 'GET')).msg as Json[]
    const ev = evs.find((e) => e.title === 'GJ Giao ban đầu tháng')
    expect(ev, 'sự kiện seed GJ').toBeTruthy()
    const open = async (): Promise<void> => {
      await sales.page.goto('/vita/calendar')
      const narrow = (sales.page.viewportSize()?.width ?? 1440) <= 768
      await sales.page.getByRole('tab', { name: narrow ? 'Tuần' : 'Tháng' }).click() // điện thoại: danh sách ngày nằm trong chế độ Tuần
      await sales.page.getByRole('button', { name: /GJ Giao ban/ }).first().click({ timeout: 10000 }) // mobile: lịch tháng ẩn chip, dùng danh sách ngày
      await expect(sales.page.getByTestId('event-detail')).toBeVisible()
    }
    await open()
    await expect(sales.page.getByTestId('rsvp-YES')).toBeVisible()
    await sales.page.getByTestId('rsvp-MAYBE').click()
    await expect(sales.page.getByTestId(`att-${SALES}`)).toHaveText('Có thể')
    await sales.page.getByTestId('rsvp-YES').click()
    await expect(sales.page.getByTestId(`att-${SALES}`)).toHaveText('Tham dự')
    await expect(sales.page.getByTestId('rsvp-YES')).toHaveAttribute('aria-pressed', 'true')
    // F5 giữ
    await open()
    await expect(sales.page.getByTestId(`att-${SALES}`)).toHaveText('Tham dự')
    // Người tổ chức thấy trả lời; không có nút RSVP với chính mình
    const d = (await raw(ceo, 'collab.api.collab.get_event', { name: ev.id }, 'GET')).msg
    expect(d.attendees.find((a: Json) => a.user === SALES).answer).toBe('YES')
    expect(d.can_rsvp).toBe(false)
    // Người không được mời: API từ chối
    const intern = await login(INTERN)
    const r = await raw(intern, 'collab.api.collab.rsvp', { name: ev.id, answer: 'YES' })
    expect([403, 404, 400]).toContain(r.status)
    // Trả lời không hợp lệ bị từ chối
    expect((await raw(sales, 'collab.api.collab.rsvp', { name: ev.id, answer: 'PERHAPS' })).status).toBe(400)
    // Ảnh
    mkdirSync(PROOF_DIR, { recursive: true })
    for (const [w, h] of WIDTHS) {
      await sales.page.setViewportSize({ width: w, height: h })
      await open()
      await sales.page.screenshot({ path: resolve(PROOF_DIR, `gapJ_calendar_rsvp_${w}.png`) })
    }
    expect(unexpected(sales)).toEqual([])
  })
})
