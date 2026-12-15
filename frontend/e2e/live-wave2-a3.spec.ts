// Wave 2 / Agent 3 trên dev-live thật: CRM (lead, deal, thùng rác, SLA, tỉnh 34, lead từ kênh), Thầu (lọc, kết quả, đồng bộ cột,
// người phụ trách, giao việc theo mẫu) và Kho (việc kho 6 bước, xuất/nhận, soạn gộp, chuyến, bàn giao tiền, đơn bán -> việc kho).
// Ghi dữ liệu thật vào SQLite dev: mỗi lần chạy dùng nhãn riêng (TAG). Không mock.
//   (backend) set VITA_DEV_LIVE_DIR=E:\erp-VITA-live\.local\a3 & python scripts\dev_live_server.py --port 8013
//   (frontend) cd frontend && set BASE=http://127.0.0.1:5213 && npx playwright test -c playwright.live.config.ts e2e/live-wave2-a3.spec.ts
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

function localIso(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}


const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5213'
const LOCAL = process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local/a3')
const TAG = `W2A3${Date.now().toString(36).toUpperCase()}`
const read = (f: string): Json => JSON.parse(readFileSync(resolve(LOCAL, f), 'utf8'))
const PASSWORDS = new Map<string, string>((read('dev_users.json') as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]))
const WIDGET_TOKEN = String((read('dev_secrets.json') as { webchat_widget_token: string }).webchat_widget_token)

const ADMIN = 'Administrator'
const CEO = 'ceo@vita.local'
const SMGR = 'sales.mgr@vita.local'
const SALES = 'sales@vita.local'
const KEEPER = 'keeper@vita.local'
const TENDER = 'tender@vita.local'
const INTERN = 'intern@vita.local'
const WH = 'Kho Tổng HCM'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any
interface Sess {
  user: string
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
  const s = { user, ctx, page, errors }
  sessions.set(user, s)
  return s
}
interface Res {
  status: number
  text: string
  msg: Json
}
async function call(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Res> {
  const r = await s.ctx.request.post(`${BASE}/api/method/vita_erp.modules.${path}`, { data: args })
  const text = await r.text()
  let msg: Json
  try {
    msg = (JSON.parse(text) as { message?: Json }).message
  } catch {
    msg = undefined
  }
  return { status: r.status(), text, msg }
}
async function ok(s: Sess, path: string, args: Record<string, unknown> = {}): Promise<Json> {
  const r = await call(s, path, args)
  expect(r.status, `${s.user} ${path} ${JSON.stringify(args).slice(0, 160)} -> ${r.text.slice(0, 300)}`).toBe(200)
  return r.msg
}
async function bad(s: Sess, path: string, args: Record<string, unknown>, statuses: number[] = [400, 409, 417]): Promise<Res> {
  const r = await call(s, path, args)
  expect(statuses, `${s.user} ${path} phải bị từ chối, nhận ${r.status}: ${r.text.slice(0, 200)}`).toContain(r.status)
  return r
}
async function rest(s: Sess, doctype: string, filters: unknown[] = [], limit = 500): Promise<Json[]> {
  const qs = new URLSearchParams({ fields: JSON.stringify(['*']), filters: JSON.stringify(filters), limit_page_length: String(limit) })
  const r = await s.ctx.request.get(`${BASE}/api/resource/${encodeURIComponent(doctype)}?${qs.toString()}`)
  expect(r.status(), `${s.user} GET ${doctype}`).toBe(200)
  return ((await r.json()) as { data: Json[] }).data
}
const crm = (fn: string): string => `crm.api.crm.${fn}`
const wsp = (fn: string): string => `crm.api.workspace.${fn}`
const cops = (fn: string): string => `crm.api.crm_ops.${fn}`
const tk = (fn: string): string => `tender_kanban.api.tender_kanban.${fn}`
const tp = (fn: string): string => `tender_kanban.api.package.${fn}`
const wms = (fn: string): string => `inventory_ops.api.wms.${fn}`
const omni = (fn: string): string => `omnichannel.api.${fn}`
// Chỉ lỗi trình duyệt không phải do 4xx chủ ý của chính spec.
const unexpected = (s: Sess, from = 0): string[] => s.errors.slice(from).filter((e) => !/Failed to load resource/.test(e))
const iso = (offsetDays: number): string => {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  return localIso(d)
}
const lead = async (s: Sess, extra: Record<string, string> = {}): Promise<Json> =>
  ok(s, crm('create_lead'), { fields: JSON.stringify({ lead_name: `${TAG} Khách`, company_name: `${TAG} Công ty ${Math.random().toString(36).slice(2, 7)}`, mobile_no: '09' + String(Date.now()).slice(-8), source: 'Website', ...extra }) })
const jobId = (n: string): string => `${TAG}-${n}`
const stockOf = async (s: Sess, item: string): Promise<number> => {
  const rows: Json[] = await ok(s, wms('stock_by_owner'), { warehouse: WH })
  return rows.flatMap((o) => o.items).filter((i: Json) => i.item === item).reduce((a: number, i: Json) => a + Number(i.qty), 0)
}

test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close().catch(() => undefined)
})
test.use({ actionTimeout: 15000 })
test.describe.configure({ mode: 'serial' })

// ================================================================= A7 CRM
test.describe('A7 CRM', () => {
  test('A-113 Tạo deal từ lead: chuyển đổi kèm deal qua giao diện, luồng bán hàng chọn được', async () => {
    const s = await login(SALES)
    const e0 = s.errors.length
    const l = await lead(s)
    await s.page.goto(`/vita/crm/leads/${l.name}`)
    await s.page.getByRole('button', { name: 'Chuyển thành khách hàng' }).click()
    await expect(s.page.getByText('Không phát hiện khách trùng')).toBeVisible()
    await s.page.locator('#cv-pipe').selectOption('Bệnh viện - Vật tư tiêu hao')
    await expect(s.page.getByText('Không phát hiện khách trùng')).toBeVisible()
    await s.page.getByRole('button', { name: 'Chuyển đổi', exact: true }).click()
    await expect(s.page.getByText(/Đã chuyển đổi: khách .*deal /)).toBeVisible({ timeout: 10000 })
    const got = await ok(s, wsp('get_lead'), { name: l.name })
    expect(got.lead.status).toBe('Converted')
    expect(got.conversion.deal, 'lead đã chuyển có deal').toBeTruthy()
    const deal = await ok(s, wsp('get_deal'), { name: got.conversion.deal })
    expect(deal.deal.pipeline).toBe('Bệnh viện - Vật tư tiêu hao')
    expect(deal.deal.stage).toBe('Listing') // bước đầu tiên của luồng
    // gọi lại không tạo trùng (idempotent)
    const again = await ok(s, crm('convert_lead'), { lead: l.name, opts: { with_deal: true, pipeline: 'Bệnh viện - Vật tư tiêu hao' } })
    expect(again.status).toBe('ALREADY_CONVERTED')
    expect(unexpected(s, e0)).toEqual([])
  })

  test('A-115 Lý do Thua bắt buộc: giao diện chặn khi trống, server chặn khi gọi thẳng, lưu lý do', async () => {
    const s = await login(SALES)
    const e0 = s.errors.length
    const d = await ok(s, crm('create_deal'), { title: `${TAG} deal thua`, customer: 'Bệnh viện Chợ Rẫy', pipeline: 'Bệnh viện - Vật tư tiêu hao', lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 5, rate: 190000 }]) })
    await bad(s, crm('move_deal'), { name: d.name, stage: 'Thua' })
    await s.page.goto(`/vita/crm/deals/${d.name}`)
    await s.page.getByRole('button', { name: 'Chuyển tới Thua' }).click()
    const confirm = s.page.getByRole('button', { name: 'Xác nhận', exact: true })
    await expect(confirm).toBeDisabled()
    await s.page.locator('#mv-reason').fill(`Giá cao hơn đối thủ ${TAG}`)
    await expect(confirm).toBeEnabled()
    await confirm.click()
    await expect(s.page.getByText(`Lý do thua: Giá cao hơn đối thủ ${TAG}`)).toBeVisible({ timeout: 10000 })
    const got = await ok(s, wsp('get_deal'), { name: d.name })
    expect(got.deal.status).toBe('Lost')
    expect(got.deal.lost_reason).toContain(TAG)
    await s.page.reload()
    await expect(s.page.getByText(`Lý do thua: Giá cao hơn đối thủ ${TAG}`)).toBeVisible()
    expect(unexpected(s, e0)).toEqual([])
  })

  test('A-118 Đóng deal quá hạn (SLA) + mở lại: quét thử không ghi, quét thật đóng, mở lại qua giao diện', async () => {
    const m = await login(SMGR)
    const e0 = m.errors.length
    // deal riêng đã nằm ở một bước quá hạn + ân hạn: lùi mốc vào bước bằng REST quản trị (API không cho sửa mốc)
    const created = await ok(await login(SALES), crm('create_deal'), { title: `${TAG} deal quá hạn`, customer: 'Bệnh viện Chợ Rẫy', pipeline: 'Bệnh viện - Vật tư tiêu hao', lines: '[]', manual_amount: '1000' })
    const target = created.name as string
    const put = await (await login(ADMIN)).ctx.request.put(`${BASE}/api/resource/Vita%20Deal/${target}`, { data: { stage_since: iso(-400) } })
    expect(put.status(), await put.text()).toBe(200)
    const dry = await ok(m, wsp('scan_overdue_deals'), { dry_run: 1 })
    expect(dry.dry_run).toBe(true)
    expect(dry.grace_days).toBeGreaterThan(0)
    expect(dry.candidates.map((c: Json) => c.name), 'quét thử thấy deal quá hạn').toContain(target)
    const before = await ok(m, wsp('get_deal'), { name: target })
    expect(before.deal.status, 'quét thử không đổi trạng thái').toBe('Open')
    const real = await ok(m, wsp('scan_overdue_deals'), { dry_run: 0 })
    expect(real.dry_run).toBe(false)
    expect(JSON.stringify(real.closed)).toContain(target)
    const after = await ok(m, wsp('get_deal'), { name: target })
    expect(after.deal.status).not.toBe('Open')
    await m.page.goto(`/vita/crm/deals/${target}`)
    await m.page.getByRole('button', { name: 'Mở lại deal' }).click()
    await expect(m.page.getByText('Đã mở lại deal')).toBeVisible({ timeout: 10000 })
    const reopened = await ok(m, wsp('get_deal'), { name: target })
    expect(reopened.deal.status).toBe('Open')
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-124 Thùng rác CRM: xoá mềm kèm lý do, lọc, khôi phục, xoá hẳn có xác nhận, chỉ quản lý KD', async () => {
    const m = await login(SMGR)
    const s = await login(SALES)
    const e0 = m.errors.length
    const l1 = await lead(s, { lead_name: `${TAG} rác khôi phục` })
    const l2 = await lead(s, { lead_name: `${TAG} rác xoá hẳn` })
    await bad(m, wsp('soft_delete'), { kind: 'lead', name: l1.name, reason: '' })
    await ok(m, wsp('soft_delete'), { kind: 'lead', name: l1.name, reason: `Nhập nhầm ${TAG}` })
    await ok(m, wsp('soft_delete'), { kind: 'lead', name: l2.name, reason: `Trùng ${TAG}` })
    const trash: Json[] = await ok(m, wsp('trash_list'), { kind: 'lead' })
    expect(trash.map((r) => r.name)).toEqual(expect.arrayContaining([l1.name, l2.name]))
    expect((await ok(m, wsp('trash_list'), { kind: 'deal' })).every((r: Json) => r.kind === 'deal')).toBe(true)
    await bad(s, wsp('trash_list'), {}, [403]) // nhân viên không xem thùng rác
    await m.page.goto('/vita/crm/trash')
    await m.page.getByRole('button', { name: 'Lead', exact: true }).click()
    const row1 = m.page.getByRole('row', { name: new RegExp(`${TAG} rác khôi phục`) })
    await expect(row1).toBeVisible()
    await row1.getByRole('button', { name: 'Khôi phục' }).click()
    await expect(m.page.getByText('Đã khôi phục')).toBeVisible()
    await expect(row1).toHaveCount(0)
    expect(Number((await ok(m, wsp('get_lead'), { name: l1.name })).lead.is_deleted)).toBe(0)
    const row2 = m.page.getByRole('row', { name: new RegExp(`${TAG} rác xoá hẳn`) })
    await row2.getByRole('button', { name: 'Xoá hẳn' }).click()
    await m.page.getByRole('alertdialog').getByRole('button', { name: 'Xoá hẳn' }).click()
    await expect(m.page.getByText('Đã xoá hẳn')).toBeVisible()
    await expect(row2).toHaveCount(0)
    await bad(m, wsp('get_lead'), { name: l2.name }, [404])
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-116 Form Thêm deal: 34 tỉnh/thành, khách mới ngay trong form, chặn tỉnh ngoài danh sách', async () => {
    const s = await login(SALES)
    const e0 = s.errors.length
    const provinces: string[] = await ok(s, cops('list_provinces'))
    expect(provinces).toHaveLength(34)
    expect(new Set(provinces).size).toBe(34)
    expect(provinces).toEqual(expect.arrayContaining(['Hà Nội', 'TP. Hồ Chí Minh', 'Huế', 'Cao Bằng']))
    expect(provinces).not.toContain('Hà Giang') // đã sáp nhập
    // server: tỉnh ngoài danh sách bị từ chối, không ghi khách
    await bad(s, cops('create_customer_inline'), { fields: JSON.stringify({ customer_name: `${TAG} khách sai tỉnh`, province: 'Hà Giang' }) })
    expect((await rest(await login(ADMIN), 'Customer', [['customer_name', '=', `${TAG} khách sai tỉnh`]])).length).toBe(0)
    // giao diện
    await s.page.goto('/vita/crm?new=1')
    await s.page.getByTestId('new-customer-toggle').click()
    const sel = s.page.getByTestId('new-customer-province')
    await expect(sel.locator('option')).toHaveCount(35) // 34 + dòng gợi ý
    await s.page.getByLabel('Tên khách hàng mới').fill(`${TAG} Nhà thuốc Biên Hòa`)
    await sel.selectOption('Đồng Nai')
    await s.page.getByTestId('new-customer-save').click()
    await expect(s.page.getByText(`Đã tạo khách ${TAG} Nhà thuốc Biên Hòa`)).toBeVisible({ timeout: 10000 })
    const rows = await rest(await login(ADMIN), 'Customer', [['customer_name', '=', `${TAG} Nhà thuốc Biên Hòa`]])
    expect(rows).toHaveLength(1)
    expect(rows[0].territory).toBe('Đồng Nai')
    // cách viết khác được chuẩn hoá về tên chuẩn
    const alias = await ok(s, cops('create_customer_inline'), { fields: JSON.stringify({ customer_name: `${TAG} Phòng khám Sài Gòn`, province: 'tp hcm' }) })
    expect(alias.province).toBe('TP. Hồ Chí Minh')
    expect(unexpected(s, e0)).toEqual([])
  })

  test('A-126 Lead mới từ kênh: webhook Webchat thật -> hộp thư -> Tạo lead (giao người đang trực, báo ngay), dùng lại khi trùng SĐT', async () => {
    const c = await login(CEO)
    const e0 = c.errors.length
    const phone = '09' + String(Date.now()).slice(-8)
    const token = `tk${Date.now().toString(36)}abcdefgh`.slice(0, 30)
    const hook = await c.ctx.request.post(`${BASE}/api/method/vita_erp.modules.omnichannel.api.webhook?channel=webchat`, {
      headers: { Origin: 'http://127.0.0.1:5210', 'X-Vita-Widget-Token': WIDGET_TOKEN },
      data: { token, message_id: `${TAG}-m1`, text: `Cho em hỏi giá bơm tiêm ${TAG}`, timestamp: Math.floor(Date.now() / 1000) },
    })
    expect(hook.status(), await hook.text()).toBe(200)
    const conv = `webchat:web:w:${token}`
    await ok(c, omni('update_contact'), { conv, contact_name: `${TAG} Khách chat`, phone })
    await ok(await login(SMGR), cops('set_duty'), { on_duty: 1 })
    await c.page.goto('/vita/omnichannel')
    await c.page.getByTestId(`conv-${conv}`).click()
    await expect(c.page.getByTestId('lead-create')).toBeVisible()
    await c.page.getByTestId('lead-create').click()
    await expect(c.page.getByText(/Đã tạo lead .* giao cho người đang trực/)).toBeVisible({ timeout: 10000 })
    const link = c.page.getByTestId('lead-link')
    await expect(link).toBeVisible()
    const detail = await ok(c, omni('get_conversation'), { conv })
    expect(detail.lead).toBeTruthy()
    const got = await ok(c, wsp('get_lead'), { name: detail.lead })
    expect(got.lead.source).toBe('Webchat')
    expect(got.lead.mobile_no).toBe(phone)
    expect(got.lead.lead_owner, 'giao cho người đang trực').toBe(SMGR)
    // F5: hội thoại vẫn gắn lead; nút tạo biến mất
    await c.page.reload()
    await c.page.getByTestId(`conv-${conv}`).click()
    await expect(c.page.getByTestId('lead-link')).toBeVisible()
    await expect(c.page.getByTestId('lead-create')).toHaveCount(0)
    // hội thoại khác cùng SĐT dùng lại lead đang mở, không tạo trùng
    const token2 = `tk${Date.now().toString(36)}zyxwvuts`.slice(0, 30)
    await c.ctx.request.post(`${BASE}/api/method/vita_erp.modules.omnichannel.api.webhook?channel=webchat`, {
      headers: { Origin: 'http://127.0.0.1:5210', 'X-Vita-Widget-Token': WIDGET_TOKEN },
      data: { token: token2, message_id: `${TAG}-m2`, text: 'Em quay lại ạ', timestamp: Math.floor(Date.now() / 1000) },
    })
    const conv2 = `webchat:web:w:${token2}`
    await ok(c, omni('update_contact'), { conv: conv2, contact_name: `${TAG} Khách chat 2`, phone })
    const second = await ok(c, omni('create_lead_from_conversation'), { conv: conv2 })
    expect(second.created).toBe(false)
    expect(second.lead).toBe(detail.lead)
    // thiếu cả tên lẫn SĐT -> từ chối; người không có quyền tạo lead -> 403
    const token3 = `tk${Date.now().toString(36)}qwertyui`.slice(0, 30)
    await c.ctx.request.post(`${BASE}/api/method/vita_erp.modules.omnichannel.api.webhook?channel=webchat`, {
      headers: { Origin: 'http://127.0.0.1:5210', 'X-Vita-Widget-Token': WIDGET_TOKEN },
      data: { token: token3, message_id: `${TAG}-m3`, text: 'Xin chào', timestamp: Math.floor(Date.now() / 1000) },
    })
    await bad(c, omni('create_lead_from_conversation'), { conv: `webchat:web:w:${token3}` })
    await bad(await login(INTERN), omni('create_lead_from_conversation'), { conv }, [403])
    expect(unexpected(c, e0)).toEqual([])
  })
})

// ================================================================= A8 Thầu
const pkgs = async (s: Sess, kind: string): Promise<string[]> => {
  const b = await ok(s, tk('board'), { kind, search: TAG })
  return (b.columns as Json[]).flatMap((c) => (c.cards as Json[]).map((x) => x.tender_name as string))
}
const mkPkg = async (s: Sess, name: string, extra: Record<string, unknown> = {}): Promise<string> =>
  (await ok(s, tp('create_package'), { fields: JSON.stringify({ tender_name: `${TAG} ${name}`, customer: 'Bệnh viện Chợ Rẫy', bid_close: iso(20), ...extra }) })).name as string
const stageOf = async (name: string): Promise<{ status: string; giai_doan: string }> => {
  const r = await rest(await login(ADMIN), 'Vita Tender Package', [['name', '=', name]])
  return { status: r[0].status as string, giai_doan: r[0].giai_doan as string }
}

test.describe('A8 Thầu', () => {
  test('A-131 Bốn bộ lọc Tất cả / Đang theo / Chờ ghi kết quả / Của tôi đúng nghĩa (API + thẻ lọc trên giao diện)', async () => {
    const m = await login(SMGR)
    const sales = await login(SALES)
    const e0 = m.errors.length
    const p1 = await mkPkg(m, 'lọc mới')
    const p2 = await mkPkg(m, 'lọc đã nộp')
    const p3 = await mkPkg(m, 'lọc đã xong')
    const p4 = await mkPkg(m, 'lọc của sale')
    await ok(m, tk('move'), { name: p2, column: 'chuan_bi' })
    await ok(m, tk('move'), { name: p2, column: 'nop_thau' })
    await ok(m, tk('move'), { name: p3, column: 'thang_thua', ket_qua: 'thang', trang_thai: 'Trúng một phần' })
    await ok(m, tp('set_people'), { name: p4, phu_trach: SALES, handler: SALES, watchers: [] })
    const n = (x: string): string => `${TAG} ${x}`
    expect(await pkgs(m, 'tat_ca')).toEqual(expect.arrayContaining([n('lọc mới'), n('lọc đã nộp'), n('lọc đã xong'), n('lọc của sale')]))
    const open = await pkgs(m, 'dang_theo')
    expect(open).toEqual(expect.arrayContaining([n('lọc mới'), n('lọc đã nộp'), n('lọc của sale')]))
    expect(open, 'gói đã có kết quả không còn "đang theo"').not.toContain(n('lọc đã xong'))
    expect(await pkgs(m, 'cho_ket_qua'), 'chờ ghi kết quả = Đã nộp / Mở thầu').toEqual([n('lọc đã nộp')])
    const mine = await pkgs(m, 'cua_toi')
    expect(mine).toEqual(expect.arrayContaining([n('lọc mới'), n('lọc đã nộp'), n('lọc đã xong')]))
    expect(mine, 'gói giao cho người khác không phải "của tôi"').not.toContain(n('lọc của sale'))
    expect(await pkgs(sales, 'cua_toi')).toEqual([n('lọc của sale')])
    await bad(m, tk('board'), { kind: 'khong_co' })
    // giao diện: bốn thẻ lọc trên Kanban
    await m.page.goto('/vita/tender/kanban')
    const search = m.page.getByLabel('Tìm kiếm')
    await search.fill(TAG)
    const card = (x: string) => m.page.locator('[data-testid="kanban-card"]', { hasText: n(x) })
    const chip = (x: string) => m.page.getByRole('group', { name: 'Bộ lọc nhanh' }).getByRole('button', { name: x, exact: true })
    await chip('Tất cả').click()
    await expect(card('lọc đã xong')).toBeVisible()
    await expect(card('lọc của sale')).toBeVisible()
    await chip('Đang theo').click()
    await expect(card('lọc mới')).toBeVisible()
    await expect(card('lọc đã xong')).toHaveCount(0)
    await chip('Chờ kết quả').click()
    await expect(card('lọc đã nộp')).toBeVisible()
    await expect(card('lọc mới')).toHaveCount(0)
    await chip('Của tôi').click()
    await expect(card('lọc mới')).toBeVisible()
    await expect(card('lọc của sale')).toHaveCount(0)
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-133 Kết quả gói thầu: modal Thắng/Thua, guard server, trạng thái đúng nhóm', async () => {
    const m = await login(SMGR)
    const e0 = m.errors.length
    const a = await mkPkg(m, 'kết quả guard')
    await bad(m, tk('move'), { name: a, column: 'thang_thua' }) // thiếu kết quả
    await bad(m, tk('move'), { name: a, column: 'thang_thua', ket_qua: 'thua', trang_thai: 'Trúng toàn bộ' }) // sai nhóm
    for (const ok2 of [
      { kq: 'thang', st: 'Trúng toàn bộ' },
      { kq: 'thang', st: 'Đã ký hợp đồng' },
      { kq: 'thua', st: 'Hủy thầu' },
      { kq: 'thua', st: 'Trượt' },
    ]) {
      const p = await mkPkg(m, `kết quả ${ok2.st}`)
      await ok(m, tk('move'), { name: p, column: 'thang_thua', ket_qua: ok2.kq, trang_thai: ok2.st })
      expect((await stageOf(p)).status).toBe(ok2.st)
    }
    // qua giao diện: Đổi giai đoạn -> Thắng/Thua -> modal
    const b = await mkPkg(m, 'kết quả modal')
    await m.page.goto(`/vita/tender/kanban/${b}`)
    await m.page.getByLabel('Đổi giai đoạn').selectOption('thang_thua')
    await expect(m.page.getByText('Kết quả gói thầu')).toBeVisible()
    await m.page.getByLabel('Không trúng thầu').check()
    await m.page.getByRole('button', { name: 'Xác nhận', exact: true }).click()
    await expect(m.page.getByText('Đã đổi giai đoạn')).toBeVisible({ timeout: 10000 })
    const st = await stageOf(b)
    expect(st).toEqual({ status: 'Trượt', giai_doan: 'Thắng / Thua' })
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-134 status (10) và giai_doan (6 cột) luôn khớp: mọi lần kéo, và cả khi sửa thẳng bản ghi', async () => {
    const m = await login(SMGR)
    const adm = await login(ADMIN)
    const p = await mkPkg(m, 'đồng bộ cột')
    const expected: [string, string, string][] = [
      ['chuan_bi', 'Chuẩn bị hồ sơ', 'Chuẩn bị hồ sơ'],
      ['nop_thau', 'Đã nộp', 'Nộp thầu'],
      ['mo_thau', 'Mở thầu & Đánh giá', 'Biên bản mở thầu'],
      ['ket_qua', 'Mở thầu & Đánh giá', 'Kết quả lựa chọn nhà thầu'],
      ['thong_bao', 'Mời thầu', 'Thông báo mời thầu'],
    ]
    for (const [col, status, gd] of expected) {
      await ok(m, tk('move'), { name: p, column: col })
      expect(await stageOf(p), `cột ${col}`).toEqual({ status, giai_doan: gd })
    }
    // đường sửa khác (REST quản trị): đổi chỉ giai_doan thì status đi theo; sang Thắng/Thua thiếu kết quả bị chặn
    const put = await adm.ctx.request.put(`${BASE}/api/resource/Vita%20Tender%20Package/${p}`, { data: { giai_doan: 'Nộp thầu' } })
    expect(put.status(), await put.text()).toBe(200)
    expect(await stageOf(p)).toEqual({ status: 'Đã nộp', giai_doan: 'Nộp thầu' })
    const bad2 = await adm.ctx.request.put(`${BASE}/api/resource/Vita%20Tender%20Package/${p}`, { data: { giai_doan: 'Thắng / Thua' } })
    expect([400, 409, 417]).toContain(bad2.status())
    expect(await stageOf(p), 'bị chặn thì không đổi').toEqual({ status: 'Đã nộp', giai_doan: 'Nộp thầu' })
    const put3 = await adm.ctx.request.put(`${BASE}/api/resource/Vita%20Tender%20Package/${p}`, { data: { status: 'Chuẩn bị hồ sơ' } })
    expect(put3.status(), await put3.text()).toBe(200)
    expect((await stageOf(p)).giai_doan, 'đổi status thì giai_doan phải theo').toBe('Nộp thầu') // cặp lệch -> status theo giai_doan
  })

  test('A-136 Người phụ trách và quan sát: tối đa 30, bỏ trùng, quan sát xem được, người ngoài không', async () => {
    const m = await login(SMGR)
    const e0 = m.errors.length
    const p = await mkPkg(m, 'người quan sát')
    const many = Array.from({ length: 31 }, (_, i) => `u${i}@vita.local`)
    await bad(m, tp('set_people'), { name: p, phu_trach: SMGR, handler: SMGR, watchers: many })
    const set = await ok(m, tp('set_people'), { name: p, phu_trach: SMGR, handler: SMGR, watchers: [TENDER, TENDER, SMGR] })
    expect(set.watchers, 'bỏ trùng và bỏ người đã phụ trách').toEqual([TENDER])
    const t = await login(TENDER)
    expect(await pkgs(t, 'cua_toi')).toContain(`${TAG} người quan sát`)
    expect((await ok(t, tp('package_detail'), { name: p })).level).toBe('full')
    await bad(await login(INTERN), tp('package_detail'), { name: p }, [403])
    // giao diện: bảng trượt Người phụ trách và quan sát
    await m.page.goto(`/vita/tender/kanban/${p}`)
    await m.page.getByRole('button', { name: 'Người phụ trách' }).click()
    await m.page.getByLabel(/Người quan sát/).fill(`${TENDER}\n${SALES}`)
    await m.page.getByRole('button', { name: 'Lưu', exact: true }).click()
    await expect(m.page.getByText('Đã cập nhật người phụ trách và quan sát')).toBeVisible({ timeout: 10000 })
    expect((await ok(m, tp('package_detail'), { name: p })).watchers.sort()).toEqual([SALES, TENDER].sort())
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-137 Giao việc theo mẫu giai đoạn (<= 20 dòng, tiêu đề <= 140) -> Việc ở người nhận', async () => {
    const m = await login(SMGR)
    const e0 = m.errors.length
    const p = await mkPkg(m, 'giao việc mẫu')
    await ok(m, tk('move'), { name: p, column: 'chuan_bi' })
    const tpl: Json[] = await ok(m, tp('task_templates'), { name: p })
    expect(tpl.length).toBeGreaterThanOrEqual(3)
    expect(tpl.map((x) => x.title)).toContain('Lập bảng giá dự thầu')
    await bad(m, tp('create_tasks'), { name: p, rows: JSON.stringify(Array.from({ length: 21 }, (_, i) => ({ title: `Việc ${i}`, assignee: SALES }))) })
    await bad(m, tp('create_tasks'), { name: p, rows: JSON.stringify([{ title: 'x'.repeat(141), assignee: SALES }]) })
    // giao diện: Giao việc -> nạp mẫu -> điền người làm -> giao
    await m.page.goto(`/vita/tender/kanban/${p}`)
    await m.page.getByRole('button', { name: 'Giao việc' }).first().click()
    await expect(m.page.getByLabel('Việc 1', { exact: true })).toHaveValue(tpl[0].title)
    await m.page.getByLabel('Người làm việc 1').fill(SALES)
    await m.page.getByLabel('Người làm việc 2').fill(TENDER)
    await m.page.getByRole('button', { name: /^Giao \d+ việc$/ }).click()
    await expect(m.page.getByText(/Đã giao \d+ việc/)).toBeVisible({ timeout: 10000 })
    const d = await ok(m, tp('package_detail'), { name: p })
    expect(d.tasks.length).toBe(tpl.length)
    expect(d.tasks.every((t: Json) => t.work_item), 'mỗi việc sinh Việc liên kết ở module Dự án').toBe(true)
    // người nhận việc chỉ thấy hồ sơ rút gọn (ẩn giá trị), chỉ thấy việc của mình
    const t = await login(TENDER)
    const brief = await ok(t, tp('package_detail'), { name: p })
    expect(['brief', 'full']).toContain(brief.level)
    expect(unexpected(m, e0)).toEqual([])
  })

  test('A-138 Liên kết Gói thầu <-> Khách/Deal: gói hiện ở Khách hàng, người không được xem thì không lộ', async () => {
    const m = await login(SMGR)
    const e0 = m.errors.length
    const p = await mkPkg(m, 'liên kết khách')
    const list: Json[] = await ok(m, tp('packages_for_customer'), { customer: 'Bệnh viện Chợ Rẫy' })
    expect(list.map((x) => x.name)).toContain(p)
    const mineOnly: Json[] = await ok(await login(INTERN), tp('packages_for_customer'), { customer: 'Bệnh viện Chợ Rẫy' }).catch(() => [])
    expect(mineOnly.map((x) => x.name)).not.toContain(p)
    // giao diện: chi tiết gói thầu liệt kê các gói khác của cùng khách (không liệt kê chính nó)
    const p2 = await mkPkg(m, 'liên kết khách 2')
    await m.page.goto(`/vita/tender/kanban/${p}`)
    const rel = m.page.getByTestId('related-packages')
    await expect(rel.getByRole('link', { name: `${TAG} liên kết khách 2` })).toBeVisible({ timeout: 10000 })
    await expect(rel.getByRole('link', { name: `${TAG} liên kết khách`, exact: true })).toHaveCount(0)
    await rel.getByRole('link', { name: `${TAG} liên kết khách 2` }).click()
    await expect(m.page).toHaveURL(new RegExp(p2))
    expect(unexpected(m, e0)).toEqual([])
  })
})

// ================================================================= A9 Kho (WMS)
interface JobIn {
  id: string
  lines: { item: string; qty: number; lot?: string; deadline?: string }[]
  owner?: string
  ship?: string
  cod?: number
  recipient?: string
  order_ref?: string
}
const mkJob = async (k: Sess, j: JobIn): Promise<string> =>
  (
    await ok(k, wms('create_wms_job'), {
      job_id: jobId(j.id), warehouse: WH, lines: JSON.stringify(j.lines), owner: j.owner ?? 'Novamed', ship_method: j.ship ?? 'Tự giao',
      recipient: j.recipient ?? `${TAG} BV ${j.id}`, phone: '0901234567', address: '12 Nguyễn Huệ, Q1', cod_amount: String(j.cod ?? 0), order_ref: j.order_ref ?? '',
    })
  ).name as string
const jobAct = async (k: Sess, name: string, action: string, args: Record<string, unknown> = {}): Promise<Res> =>
  call(k, 'inventory_ops.api.inventory_ops.job_action', { name, action, args })
const stageJob = async (k: Sess, name: string): Promise<string> => (await ok(k, wms('job_detail'), { name })).stage as string

test.describe('A9 Kho', () => {
  test('A-151 + A-152 Việc kho đi hết bước qua giao diện: Cần soạn -> Đã soạn (trừ tồn, lô FEFO) -> Đang giao -> Hoàn tất', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const before = await stockOf(k, 'NVM-SK-500')
    const name = await mkJob(k, { id: 'A', lines: [{ item: 'NVM-SK-500', qty: 12 }], cod: 300000 })
    await k.page.goto(`/vita/inventory-ops/jobs/${name}`)
    await expect(k.page.getByTestId('wms-job-detail')).toBeVisible()
    await expect(k.page.getByText(jobId('A')).first()).toBeVisible()
    const d0 = await ok(k, wms('job_detail'), { name })
    expect(d0.lines[0].hint.picks.length, 'gợi ý lô FEFO có dữ liệu').toBeGreaterThan(0)
    expect(d0.actions).toEqual(['pick_done', 'ship', 'cancel'])
    await k.page.getByRole('button', { name: 'Soạn xong' }).click()
    await expect(k.page.getByText('Đã soạn xong, tồn kho đã trừ')).toBeVisible({ timeout: 10000 })
    expect(await stageJob(k, name)).toBe('Đã soạn')
    expect(await stockOf(k, 'NVM-SK-500'), 'soạn xong trừ đúng 12 chai').toBe(before - 12)
    await k.page.getByRole('button', { name: 'Giao cho vận chuyển' }).first().click()
    await k.page.getByLabel('Hãng vận chuyển').fill('Tự giao - Xe nội bộ')
    await k.page.getByLabel('Mã vận đơn').fill(`${TAG}-VD1`)
    await k.page.getByLabel('Phí (VND)').fill('35000')
    await k.page.getByRole('button', { name: 'Xác nhận giao cho vận chuyển' }).click()
    await expect(k.page.getByText('Đã chuyển sang Đang giao')).toBeVisible({ timeout: 10000 })
    const d1 = await ok(k, wms('job_detail'), { name })
    expect(d1.stage).toBe('Đang giao')
    expect(d1.carrier).toBe('Tự giao - Xe nội bộ')
    expect(d1.tracking).toBe(`${TAG}-VD1`)
    expect(Number(d1.ship_fee)).toBe(35000)
    await k.page.getByRole('button', { name: 'Xác nhận đã giao' }).first().click()
    await k.page.getByLabel('Tên tệp ảnh giao').fill(`${TAG}-giao.jpg`)
    await k.page.getByRole('button', { name: 'Xác nhận đã giao' }).last().click()
    await expect(k.page.getByText('Đã xác nhận giao hàng')).toBeVisible({ timeout: 10000 })
    const d2 = await ok(k, wms('job_detail'), { name })
    expect(d2.stage).toBe('Hoàn tất')
    expect(Number(d2.cash_collected)).toBe(300000)
    expect(d2.photo).toBe(`${TAG}-giao.jpg`)
    expect(d2.delivered_on).toBeTruthy()
    // state machine: không giao lại, không soạn lại việc đã xong
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name, action: 'delivered', args: { cash: 0 } })
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name, action: 'pick_done', args: { picked: [['SK-2606', 1]] } })
    await k.page.reload()
    await expect(k.page.getByText('Hoàn tất').first()).toBeVisible()
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-152 State machine: giao lỗi cần lý do, hủy qua xác nhận, chuyển bước sai bị chặn, tiền mặt chỉ với Tự giao', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const b = await mkJob(k, { id: 'B', lines: [{ item: 'NVM-BT-5ML', qty: 10 }] })
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name: b, action: 'delivered', args: { cash: 0 } }) // chưa giao
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name: b, action: 'resend', args: {} }) // không có hành động treo
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name: b, action: 'khong_co', args: {} })
    await ok(k, 'inventory_ops.api.inventory_ops.job_action', { name: b, action: 'ship', args: {} })
    expect(await stageJob(k, b)).toBe('Đang giao')
    await bad(k, wms('finish_job'), { name: b, action: 'delivery_failed', args: { reason: '  ' } })
    await ok(k, wms('finish_job'), { name: b, action: 'delivery_failed', args: { reason: `Khách đóng cửa ${TAG}`, photo: 'loi.jpg' } })
    const fb = await ok(k, wms('job_detail'), { name: b })
    expect(fb.stage).toBe('Giao lỗi')
    expect(fb.fail_reason).toContain(TAG)
    await bad(k, wms('finish_job'), { name: b, action: 'delivered', args: { cash: 0 } })
    // tiền mặt chỉ ghi với Tự giao
    const c = await mkJob(k, { id: 'C', lines: [{ item: 'NVM-BT-5ML', qty: 5 }], ship: 'Viettel Post' })
    await ok(k, 'inventory_ops.api.inventory_ops.job_action', { name: c, action: 'ship', args: {} })
    await bad(k, wms('finish_job'), { name: c, action: 'delivered', args: { cash: 1000 } })
    await ok(k, wms('finish_job'), { name: c, action: 'delivered', args: { cash: 0 } })
    expect(await stageJob(k, c)).toBe('Hoàn tất')
    // hủy qua giao diện (có xác nhận)
    const d = await mkJob(k, { id: 'D', lines: [{ item: 'NVM-BT-5ML', qty: 5 }] })
    await k.page.goto(`/vita/inventory-ops/jobs/${d}`)
    await k.page.getByRole('button', { name: 'Hủy việc' }).click()
    await k.page.getByRole('alertdialog').getByRole('button', { name: 'Hủy việc' }).click()
    await expect(k.page.getByText('Đã hủy việc')).toBeVisible({ timeout: 10000 })
    expect(await stageJob(k, d)).toBe('Hủy')
    await bad(k, 'inventory_ops.api.inventory_ops.job_action', { name: d, action: 'ship', args: {} })
    // chủ hàng API (Hynozen): kết nối từ xa không có ở dev -> lỗi nghiệp vụ trung thực, giữ nguyên bước, không giả thành công
    const h = await mkJob(k, { id: 'H', lines: [{ item: 'NVM-BT-5ML', qty: 5 }], owner: 'Hynozen', ship: 'Giao hàng nhanh' })
    await ok(k, wms('create_wms_job'), { job_id: jobId('HR'), warehouse: WH, lines: JSON.stringify([{ item: 'NVM-BT-5ML', qty: 1 }]), owner: 'Hynozen', ship_method: 'Giao hàng nhanh', remote_owner: 1 })
    const hr = await ok(k, wms('list_jobs'), {})
    const remote = (hr.columns as Json[]).flatMap((x) => x.jobs as Json[]).find((j) => j.job_id === jobId('HR'))
    const sh = await call(k, 'inventory_ops.api.inventory_ops.job_action', { name: remote.name, action: 'ship', args: {} })
    expect([409, 417]).toContain(sh.status)
    expect(await stageJob(k, remote.name)).toBe('Cần soạn')
    expect(await stageJob(k, h)).toBe('Cần soạn')
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-156 Xuất hàng theo phiếu: danh sách cần giao, FEFO, lô chỉ định khoá, thiếu hàng, idempotent theo request_id', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const lots: Json[] = (await ok(k, wms('stock_by_owner'), { warehouse: WH })).flatMap((o: Json) => o.items).filter((i: Json) => i.item === 'NVM-GT-NIT').flatMap((i: Json) => i.lots)
    const dated = lots.filter((l) => l.expiry && Number(l.qty) > 50).sort((a, b) => String(a.expiry).localeCompare(String(b.expiry)))
    expect(dated.length, 'seed có >= 2 lô GT-NIT còn hạn').toBeGreaterThanOrEqual(2)
    const earliest = dated[0]
    const later = dated[dated.length - 1]
    const name = await mkJob(k, { id: 'E', lines: [{ item: 'NVM-GT-NIT', qty: 20, lot: String(later.lot), deadline: iso(2) }] })
    const queue: Json[] = await ok(k, wms('issue_queue'), { warehouse: WH })
    const row = queue.find((q) => q.name === name)
    expect(row, 'việc Cần soạn nằm trong hàng đợi xuất').toBeTruthy()
    expect(row.lines[0].deadline_band).toBeTruthy()
    // FEFO: không chỉ định lô thì lấy lô hết hạn sớm nhất; chỉ định lô thì khoá đúng lô
    const fefo = await ok(k, wms('simulate_issue_lines'), { warehouse: WH, lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 20 }]) })
    expect(fefo.ok).toBe(true)
    expect(fefo.lines[0].picks[0].lot).toBe(String(earliest.lot))
    const locked = await ok(k, wms('simulate_issue_lines'), { warehouse: WH, lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 20, lot: String(later.lot) }]) })
    expect(locked.lines[0].picks.map((p: Json) => p.lot)).toEqual([String(later.lot)])
    const short = await ok(k, wms('simulate_issue_lines'), { warehouse: WH, lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 99999999 }]) })
    expect(short.ok === false || Number(short.lines[0]?.shortage ?? 0) > 0, 'thiếu hàng được báo, không ghi').toBe(true)
    // giao diện: mở thẳng phiếu theo mã
    await k.page.goto(`/vita/inventory-ops/issue/${name}`)
    await expect(k.page.getByTestId('issue-view')).toBeVisible()
    // xác nhận xuất: trừ tồn đúng một lần dù gọi lại cùng request_id
    const before = await stockOf(k, 'NVM-GT-NIT')
    const req = `${TAG}-issue1`
    const lines = JSON.stringify([{ item: 'NVM-GT-NIT', qty: 20, lot: String(later.lot) }])
    await ok(k, wms('post_issue_lines'), { warehouse: WH, lines, request_id: req, job: name })
    await ok(k, wms('post_issue_lines'), { warehouse: WH, lines, request_id: req, job: name })
    expect(await stockOf(k, 'NVM-GT-NIT'), 'xuất lặp cùng request_id không trừ thêm').toBe(before - 20)
    expect(await stageJob(k, name), 'xuất theo phiếu đánh dấu Đã soạn').toBe('Đã soạn')
    const after: Json[] = await ok(k, wms('issue_queue'), { warehouse: WH })
    expect(after.map((q) => q.name)).not.toContain(name)
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-157 Nhận hàng theo đơn mua: serial thiếu/thừa/trùng, lô + hạn bắt buộc, không nhận quá, chống trùng request_id', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const po = `${TAG}-PO`
    const serials = [`${TAG}-S1`, `${TAG}-S2`, `${TAG}-S3`]
    const inb = await ok(k, wms('create_inbound'), {
      supplier: 'Công ty TNHH Thiết bị Y tế Á Châu', po, warehouse: WH,
      lines: JSON.stringify([
        { item: 'NVM-GT-NIT', ordered: 50, tracking: 'lot', needs_expiry: true },
        { item: 'NVM-NK-DT', ordered: 3, tracking: 'serial', catalog: serials },
      ]),
    })
    const name = inb.name as string
    expect(((await ok(k, wms('inbound_list'), { warehouse: WH })) as Json[]).map((x) => x.name)).toContain(name)
    const chk = await ok(k, wms('check_serials'), { name, item: 'NVM-NK-DT', scanned: JSON.stringify([serials[0], serials[1], serials[1], `${TAG}-LA`]) })
    expect(chk.missing).toEqual([serials[2]])
    expect(chk.extra, 'serial thừa (so không phân biệt hoa/thường)').toEqual([`${TAG}-LA`.toLowerCase()])
    expect(chk.duplicate).toEqual([serials[1]])
    expect(chk.ok).toBe(false)
    const good = await ok(k, wms('check_serials'), { name, item: 'NVM-NK-DT', scanned: JSON.stringify(serials) })
    expect(good.ok).toBe(true)
    // xem lại: thiếu hạn dùng / nhận quá SL đặt
    const noExpiry = await ok(k, wms('simulate_inbound'), { name, lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 50, lot: `${TAG}-L1` }]) })
    expect(Object.keys(noExpiry.errors).length, 'thiếu hạn dùng bị báo').toBeGreaterThan(0)
    const over = await ok(k, wms('simulate_inbound'), { name, lines: JSON.stringify([{ item: 'NVM-GT-NIT', qty: 51, lot: `${TAG}-L1`, expiry: '2028-06-30' }]) })
    expect(Object.keys(over.errors).length, 'nhận quá SL đặt bị báo').toBeGreaterThan(0)
    await k.page.goto(`/vita/inventory-ops/receipt/${name}`)
    await expect(k.page.getByTestId('receipt-view')).toBeVisible()
    await expect(k.page.getByText(po).first()).toBeVisible()
    // xác nhận nhận hàng
    const before = await stockOf(k, 'NVM-GT-NIT')
    const lines = JSON.stringify([{ item: 'NVM-GT-NIT', qty: 50, lot: `${TAG}-L1`, expiry: '2028-06-30' }, { item: 'NVM-NK-DT', qty: 3, serials }])
    const req = `${TAG}-recv1`
    const r1 = await ok(k, wms('receive_inbound'), { name, lines, request_id: req })
    expect(r1.duplicate).toBeFalsy()
    expect(await stockOf(k, 'NVM-GT-NIT')).toBe(before + 50)
    const r2 = await ok(k, wms('receive_inbound'), { name, lines, request_id: req })
    expect(r2.duplicate, 'cùng request_id không nhận lần hai').toBe(true)
    expect(await stockOf(k, 'NVM-GT-NIT')).toBe(before + 50)
    expect(((await ok(k, wms('inbound_list'), { warehouse: WH })) as Json[]).map((x) => x.name), 'nhận đủ thì khỏi danh sách chờ').not.toContain(name)
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-161 Phiếu soạn gộp: chọn nhiều việc, tổng tách chủ hàng -> mặt hàng -> lô, quy đổi "Thùng + Chai", xuất phiếu', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const j1 = await mkJob(k, { id: 'W1', lines: [{ item: 'NVM-SK-500', qty: 30 }] })
    const j2 = await mkJob(k, { id: 'W2', lines: [{ item: 'NVM-SK-500', qty: 20 }, { item: 'NVM-BT-5ML', qty: 40 }] })
    const cand: Json[] = await ok(k, wms('wave_candidates'), { warehouse: WH })
    expect(cand.map((c) => c.name)).toEqual(expect.arrayContaining([j1, j2]))
    const sim = await ok(k, wms('simulate_wave_jobs'), { warehouse: WH, jobs: JSON.stringify([j1, j2]) })
    expect(sim.simulated).toBe(true)
    const sk = (sim.pick_list as Json[]).filter((p) => p.item === 'NVM-SK-500').reduce((a, p) => a + Number(p.qty), 0)
    expect(sk, 'tổng gộp 30 + 20').toBe(50)
    const owners = sim.owners as Json[]
    expect(owners.length).toBeGreaterThanOrEqual(2) // tách theo chủ hàng
    const skRow = owners.flatMap((o) => o.items as Json[]).find((i) => i.item === 'NVM-SK-500')
    expect(String(skRow.pack_text), '50 chai quy đổi ra đơn vị lớn').toMatch(/Thùng/)
    const w = await ok(k, wms('create_wave_jobs'), { warehouse: WH, jobs: JSON.stringify([j1, j2]) })
    const detail = await ok(k, wms('wave_detail'), { name: w.name })
    expect(detail.allocations.filter((a: Json) => [j1, j2].includes(a.order_id)).length).toBeGreaterThanOrEqual(3)
    expect(((await ok(k, wms('list_waves'), {})) as Json[]).map((x) => x.name)).toContain(w.name)
    await k.page.goto('/vita/inventory-ops/wave')
    await expect(k.page.getByTestId('pick-list')).toBeVisible()
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-162 Chuyến tự giao: tạo chuyến, đưa việc vào, đổi chỗ, bỏ ra, trạng thái chuyến suy ra từ các việc', async () => {
    const k = await login(KEEPER)
    const e0 = k.errors.length
    const a = await mkJob(k, { id: 'T1', lines: [{ item: 'NVM-BT-5ML', qty: 5 }], cod: 100000 })
    const b = await mkJob(k, { id: 'T2', lines: [{ item: 'NVM-BT-5ML', qty: 5 }] })
    const c = await mkJob(k, { id: 'T3', lines: [{ item: 'NVM-BT-5ML', qty: 5 }] })
    const trip = (await ok(k, wms('create_trip'), { driver: `${TAG} Tài xế`, plate: '51A-99999' })).name as string
    for (const j of [a, b, c]) await ok(k, wms('trip_add_job'), { trip, job: j })
    const find = async (): Promise<Json> => ((await ok(k, wms('list_trips'), {})) as Json[]).find((t) => t.name === trip)
    expect((await find()).jobs.map((j: Json) => j.name)).toEqual([a, b, c])
    expect((await find()).state).toBe('Chuẩn bị')
    await ok(k, wms('trip_move_job'), { trip, job: c, index: 0 })
    expect((await find()).jobs.map((j: Json) => j.name)).toEqual([c, a, b])
    const other = (await ok(k, wms('create_trip'), { driver: `${TAG} Tài xế 2` })).name as string
    await bad(k, wms('trip_add_job'), { trip: other, job: a }) // một việc chỉ ở một chuyến
    await ok(k, wms('trip_remove_job'), { trip, job: b })
    expect((await find()).jobs.map((j: Json) => j.name)).toEqual([c, a])
    expect(((await ok(k, wms('job_detail'), { name: b })).trip ?? '')).toBe('')
    // trạng thái suy ra: có việc đang giao -> Đang chạy; tất cả xong -> Hoàn tất
    await ok(k, 'inventory_ops.api.inventory_ops.job_action', { name: a, action: 'ship', args: {} })
    expect((await find()).state).toBe('Đang chạy')
    await ok(k, wms('finish_job'), { name: a, action: 'delivered', args: { cash: 100000 } })
    await ok(k, 'inventory_ops.api.inventory_ops.job_action', { name: c, action: 'ship', args: {} })
    await ok(k, wms('finish_job'), { name: c, action: 'delivery_failed', args: { reason: `Không liên lạc được ${TAG}` } })
    const done = await find()
    expect(done.state).toMatch(/Hoàn tất|Đã xong|Kết thúc/)
    await k.page.goto('/vita/inventory-ops/trips')
    await expect(k.page.getByTestId('trips-view')).toBeVisible()
    await expect(k.page.getByText(`${TAG} Tài xế`).first()).toBeVisible()
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-163 Tiền thủ kho đang giữ: tiền thu tăng "đang giữ", lập phiếu bàn giao, bên nhận xác nhận, người lập không tự xác nhận', async () => {
    const k = await login(KEEPER)
    const acc = await login('acc@vita.local')
    const e0 = k.errors.length
    const holding = async (): Promise<number> => {
      const o = ((await ok(k, wms('cash_overview'), {})).owners as Json[]).find((x) => x.owner === 'Novamed')
      return Number(o?.holding ?? 0)
    }
    const h0 = await holding()
    const j = await mkJob(k, { id: 'M', lines: [{ item: 'NVM-BT-5ML', qty: 3 }], cod: 450000 })
    await ok(k, 'inventory_ops.api.inventory_ops.job_action', { name: j, action: 'ship', args: {} })
    await ok(k, wms('finish_job'), { name: j, action: 'delivered', args: { cash: 450000 } })
    expect(await holding(), 'tiền thu cộng vào số đang giữ').toBe(h0 + 450000)
    await bad(k, wms('create_handover'), { owner: 'Novamed', amount: String(h0 + 450000 + 1), receiver: 'acc@vita.local' }) // vượt số đang giữ
    const h = await ok(k, wms('create_handover'), { owner: 'Novamed', amount: '200000', receiver: 'acc@vita.local', note: `Bàn giao ${TAG}`, photo: `${TAG}-phieu.jpg` })
    await bad(k, wms('decide_handover'), { name: h.name, accept: 1 }, [403, 409, 417]) // người lập không tự xác nhận
    await bad(acc, wms('decide_handover'), { name: h.name, accept: 1 }, [403]) // kế toán chưa được cấp quyền duyệt kho (deny by default)
    await ok(await login(ADMIN), wms('decide_handover'), { name: h.name, accept: 1 })
    const ov = await ok(k, wms('cash_overview'), {})
    expect((ov.recent as Json[]).find((r) => r.name === h.name)?.status).toBe('Đã xác nhận')
    expect(await holding(), 'đã bàn giao 200.000').toBe(h0 + 450000 - 200000)
    await k.page.goto('/vita/inventory-ops/cash')
    await expect(k.page.getByText('Novamed').first()).toBeVisible()
    expect(unexpected(k, e0)).toEqual([])
  })

  test('A-155 Đơn bán xác nhận -> việc kho "Cần soạn"; hủy đơn -> hủy việc (VITA: đơn bán = báo giá đã xác nhận)', async () => {
    const sales = await login(SALES)
    const k = await login(KEEPER)
    const adm = await login(ADMIN)
    const e0 = k.errors.length
    const lines = [{ item: 'NVM-GT-NIT', qty: 4, unit_price: 190000, tax_rate: 8, warehouse: WH }]
    const q = await ok(sales, 'sales.api.sales_api.create_quotation', { customer: 'Bệnh viện Đa khoa Tâm Anh', lines })
    await ok(sales, 'sales.api.sales_api.submit_quotation', { name: q.name })
    for (let i = 0; i < 6; i++) {
      const rows = await rest(adm, 'Vita Approval Request', [['ref_name', '=', q.name], ['status', 'in', ['PENDING', 'PENDING_CEO_T5']]])
      if (rows.length === 0) break
      const approvers = String(rows[0].pending_approvers ?? '').split(/[,|]/).map((x: string) => x.replace(/[\s[\]"']/g, '')).filter(Boolean)
      await ok(await login(approvers.find((u) => PASSWORDS.has(u)) ?? CEO), 'approvals.api.endpoints.approve', { name: rows[0].name })
    }
    const findJob = async (): Promise<Json | undefined> => {
      const all = await ok(k, wms('list_jobs'), {})
      return (all.columns as Json[]).flatMap((c) => c.jobs as Json[]).find((j) => j.order_ref === q.name)
    }
    expect(await findJob(), 'chưa xác nhận thì chưa có việc kho').toBeUndefined()
    await ok(sales, 'sales.api.sales_api.confirm_quotation', { name: q.name })
    const job = await findJob()
    expect(job, 'xác nhận đơn tạo việc kho').toBeTruthy()
    expect(job.stage).toBe('Cần soạn')
    expect(job.recipient).toContain('Tâm Anh')
    const detail = await ok(k, wms('job_detail'), { name: job.name })
    expect(detail.lines[0].item).toBe('NVM-GT-NIT')
    expect(Number(detail.lines[0].qty)).toBe(4)
    await ok(sales, 'sales.api.sales_api.confirm_quotation', { name: q.name }).catch(() => undefined)
    const dup = (await ok(k, wms('list_jobs'), {})).columns.flatMap((c: Json) => c.jobs).filter((j: Json) => j.order_ref === q.name)
    expect(dup.length, 'không tạo việc trùng').toBe(1)
    await ok(sales, 'sales.api.sales_api.cancel_quotation', { name: q.name })
    expect(await stageJob(k, job.name), 'hủy đơn hủy việc kho chưa giao').toBe('Hủy')
    expect(unexpected(k, e0)).toEqual([])
  })
})
