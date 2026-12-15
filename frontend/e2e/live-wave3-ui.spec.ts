// Wave 3.2 trên dev-live thật (API 8010 + Vite 5210): Chính sách nội bộ, Quy tắc lương + Mô phỏng, Nhập sao kê sổ quỹ,
// Vòng đời hóa đơn điện tử. CRUD qua UI thật, F5 giữ dữ liệu, 0 console.error, RBAC, ảnh chụp 1440/768/390.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts live-wave3-ui
// Ghi dữ liệu thật vào SQLite dev; mỗi lần chạy dùng nhãn TAG riêng nên chạy lại được.
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const PROOF_DIR = resolve(process.cwd(), '../reports/live_visual_proof')
const TAG = `W3${Date.now().toString(36).toUpperCase()}`
const PASSWORDS = new Map<string, string>(
  (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users.map((u) => [u.user, u.password]),
)
const HR = 'hr@vita.local'
const ACC = 'acc@vita.local'
const SALES = 'sales@vita.local'
const WIDTHS: readonly (readonly [number, number])[] = [
  [1440, 900],
  [768, 1024],
  [390, 844],
]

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
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 }, acceptDownloads: true })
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

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any
async function call(s: Sess, path: string, args: Record<string, unknown> = {}, method: 'GET' | 'POST' = 'POST'): Promise<{ status: number; msg: Json }> {
  const url = `${BASE}/api/method/vita_erp.modules.${path}`
  const r = method === 'POST' ? await s.ctx.request.post(url, { data: args }) : await s.ctx.request.get(url, { params: args as Record<string, string> })
  const text = await r.text()
  let msg: Json
  try {
    msg = (JSON.parse(text) as { message?: Json }).message
  } catch {
    msg = undefined
  }
  return { status: r.status(), msg }
}

const digits = (t: string | null): number => Number((t ?? '').replace(/\D/g, ''))
const toast = (p: Page, re: RegExp) => expect(p.getByRole('status').getByText(re).first()).toBeVisible()

async function shots(page: Page, name: string): Promise<void> {
  mkdirSync(PROOF_DIR, { recursive: true })
  // chờ toast tắt để ảnh không bị che
  await page.waitForFunction(() => (document.querySelector('.btoasts')?.children.length ?? 0) === 0, null, { timeout: 15_000 }).catch(() => undefined)
  for (const [w, h] of WIDTHS) {
    await page.setViewportSize({ width: w, height: h })
    await page.waitForTimeout(450)
    await page.screenshot({ path: join(PROOF_DIR, `${name}_${w}.png`) })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.waitForTimeout(250)
}

const sameDay = (offset: number): string => {
  const d = new Date(Date.now() - offset * 86_400_000)
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`
}

test.describe.configure({ mode: 'serial' })
test.beforeAll(async ({ browser: b }) => {
  browser = b
})
test.afterAll(async () => {
  for (const s of sessions.values()) await s.ctx.close()
})

// ---------------------------------------------------------------- 1. Chính sách nội bộ
test('hrm: soạn chính sách, phát hành, nhân viên bấm Đã đọc, theo dõi đã đọc', async () => {
  const hr = await login(HR)
  const p = hr.page
  const code = `T-${TAG}`
  await p.goto('/vita/hrm/policy-admin')
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Soạn và theo dõi chính sách')
  await expect(p.getByRole('row', { name: /ATLD-KHO/ })).toBeVisible()

  // Soạn mới bằng trình soạn văn bản
  await p.getByTestId('cta').click()
  await p.getByTestId('policy-code').fill(code)
  await p.getByTestId('policy-title').fill(`Quy chế kiểm thử ${TAG}`)
  await p.getByTestId('policy-positions').getByRole('button', { name: 'Nhân viên', exact: true }).click()
  const editor = p.locator('.rte-area')
  await editor.click()
  await p.keyboard.type(`Nội dung kiểm thử ${TAG}. `)
  await p.getByRole('button', { name: 'In đậm' }).click()
  await p.keyboard.type('Phần quan trọng')
  await p.getByRole('button', { name: 'In đậm' }).click()
  await expect(editor.locator('b, strong')).toContainText('Phần quan trọng')
  await p.getByTestId('policy-save').click()
  await toast(p, /Đã lưu nháp/)
  await expect(p.getByTestId('policy-editor')).toBeVisible()

  // Bản nháp còn sửa được; phát hành khóa nội dung
  await p.getByTestId('policy-publish').click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Phát hành' }).click()
  await toast(p, /Đã phát hành/)
  await expect(p.getByTestId('policy-read-stat')).toContainText(/Đã đọc 0\/\d+/)
  await expect(p.locator('.policy-prose strong, .policy-prose b').first()).toContainText('Phần quan trọng')
  await expect(p.getByTestId('policy-new-version')).toBeVisible()
  await shots(p, 'hrm_policy')

  // F5: dữ liệu còn nguyên
  await p.reload()
  const row = p.getByRole('row', { name: new RegExp(code) })
  await expect(row).toBeVisible()
  await row.click()
  await expect(p.getByTestId('policy-read-stat')).toContainText(/Đã đọc 0\/\d+/)
  await p.getByTestId('policy-new-version').click()
  await toast(p, /Đã tạo bản nháp v2/)
  await p.getByRole('button', { name: /Xóa nháp/ }).click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Xóa nháp' }).click()
  await toast(p, /Đã xóa bản nháp/)

  // Chống XSS: nội dung độc hại gửi thẳng API bị làm sạch ở server và không chạy ở UI
  const evil = await call(hr, 'hrm_comp.api.hrm_comp.policy_create_draft', {
    policy_code: `X-${TAG}`,
    title: `XSS ${TAG}`,
    body: '<p>an toàn</p><script>window.__xss=1</script><img src=x onerror="window.__xss=1"><a href="javascript:window.__xss=1">bẫy</a>',
    required_positions: JSON.stringify(['Nhân viên']),
  })
  expect(evil.status).toBe(200)
  const got = await call(hr, 'hrm_comp.api.hrm_comp.policy_get', { policy_code: `X-${TAG}`, version: 1 }, 'GET')
  expect(got.status).toBe(200)
  expect(String(got.msg.body_html)).not.toMatch(/script|onerror|javascript:/i)
  await p.reload()
  await p.getByRole('row', { name: new RegExp(`X-${TAG}`) }).click()
  await expect(p.locator('.rte-area')).toContainText('an toàn')
  expect(await p.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined()
  await call(hr, 'hrm_comp.api.hrm_comp.policy_discard_draft', { policy_code: `X-${TAG}`, version: 1 })

  // Nhân viên: xem nội dung đã định dạng và bấm Đã đọc
  const emp = await login(SALES)
  const ep = emp.page
  await ep.goto('/vita/hrm/pay')
  await ep.getByRole('tab', { name: /Chính sách nội bộ/ }).click()
  const erow = ep.getByRole('row', { name: new RegExp(`Quy chế kiểm thử ${TAG}`) })
  await expect(erow).toContainText('Cần xác nhận đã đọc')
  await erow.click()
  await expect(ep.locator('.policy-prose strong, .policy-prose b').first()).toContainText('Phần quan trọng')
  await ep.getByTestId('policy-ack').click()
  await toast(ep, /đã đọc chính sách/)
  await ep.reload()
  await ep.getByRole('tab', { name: /Chính sách nội bộ/ }).click()
  await expect(ep.getByRole('row', { name: new RegExp(`Quy chế kiểm thử ${TAG}`) })).toContainText(/Đã đọc \d{4}/)

  // Người soạn thấy số người đã đọc tăng
  await p.reload()
  await p.getByRole('row', { name: new RegExp(code) }).click()
  await expect(p.getByTestId('policy-read-stat')).toContainText(/Đã đọc [1-9]\d*\/\d+/)

  // RBAC: nhân viên không mở được màn soạn và API soạn/báo cáo
  await ep.goto('/vita/hrm/policy-admin')
  await expect(ep.getByTestId('policy-admin')).toHaveCount(0)
  expect((await call(emp, 'hrm_comp.api.hrm_comp.policy_overview', {}, 'GET')).status).toBe(403)
  expect((await call(emp, 'hrm_comp.api.hrm_comp.policy_create_draft', { policy_code: `Z-${TAG}`, title: 'x', body: 'x', required_positions: '[]' })).status).toBe(403)
  expect(hr.errors, hr.errors.join('\n')).toEqual([])
  expect(emp.errors, emp.errors.join('\n')).toEqual([])
})

// ---------------------------------------------------------------- 2. Quy tắc lương + Mô phỏng
test('hrm: cấu hình quy tắc, Mô phỏng không ghi DB, lưu và F5', async () => {
  const hr = await login(HR)
  const p = hr.page
  hr.errors.length = 0
  const code = `K_${TAG}`
  await p.goto('/vita/hrm/pay-rules')
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Quy tắc lương thưởng')
  await expect(p.getByRole('row', { name: /HOA_HONG_BAC/ }).first()).toBeVisible()

  // Mô phỏng nhanh trên trang: quy tắc đang hiệu lực, có lương cứng và chỉ tiêu
  const page = p.locator('section.sim[aria-labelledby="sim-page-h"]')
  await page.getByLabel('Vị trí').selectOption('Nhân viên')
  await page.getByTestId('sim-metric-doanh_so').fill('200000000')
  await page.getByTestId('sim-metric-cong_chuan').fill('22')
  await page.getByTestId('sim-run').click()
  await expect(page.getByTestId('sim-result')).toBeVisible()
  await expect(page.getByTestId('sim-result')).toContainText('HOA_HONG_BAC')
  const gross0 = digits(await page.getByTestId('sim-gross').textContent())
  expect(gross0).toBeGreaterThan(10_000_000)

  // Soạn quy tắc mới trong drawer: mô phỏng kèm bản nháp, chưa lưu thì không có trong danh sách
  await p.getByTestId('cta').click()
  await p.getByTestId('rule-code').fill(code)
  await p.getByTestId('rule-kind').selectOption('FIXED')
  await p.getByTestId('rule-rate').fill('777000')
  const dr = p.locator('section.sim[aria-labelledby="sim-drawer-h"]')
  await dr.getByLabel('Vị trí').selectOption('')
  await dr.getByTestId('sim-run').click()
  await expect(dr.getByTestId('sim-result')).toContainText(code)
  await expect(dr.getByText('Kết quả đã gồm quy tắc đang soạn.')).toBeVisible()
  await dr.getByTestId('sim-result').scrollIntoViewIfNeeded()
  await shots(p, 'hrm_rules')
  expect((await call(hr, 'hrm_comp.api.hrm_comp.comp_rule_versions', {}, 'GET')).msg.some((r: Json) => r.code === code)).toBe(false)

  // Kiểm tra form: mã rỗng bị chặn ở client
  await p.getByTestId('rule-code').fill('')
  await p.getByTestId('rule-save').click()
  await expect(p.getByRole('alert').filter({ hasText: 'Mã gồm chữ, số' })).toBeVisible()
  await p.getByTestId('rule-code').fill(code)
  await p.getByTestId('rule-save').click()
  await toast(p, new RegExp(`Đã lưu quy tắc ${code}`))
  await expect(p.getByRole('row', { name: new RegExp(code) })).toContainText('Đang hiệu lực')

  // F5 giữ dữ liệu; mở quy tắc lũy tiến có sẵn: các bậc và điều kiện hiện đúng
  await p.reload()
  await expect(p.getByRole('row', { name: new RegExp(code) })).toBeVisible()
  await p.getByRole('row', { name: /HOA_HONG_BAC/ }).first().click()
  await expect(p.getByTestId('rule-code')).toHaveValue('HOA_HONG_BAC')
  await expect(p.getByTestId('rule-code')).toHaveJSProperty('readOnly', true)
  await expect(p.locator('input[aria-label="Bậc 3: giá trị"]')).toHaveValue(/1\.[58]/)
  await expect(p.locator('input[aria-label="Điều kiện 1: chỉ tiêu"]')).toHaveValue('cong_chuan')

  // RBAC: nhân viên không có view_cost_margin
  const emp = await login(SALES)
  expect((await call(emp, 'hrm_comp.api.hrm_comp.comp_rule_versions', {}, 'GET')).status).toBe(403)
  expect((await call(emp, 'hrm_comp.api.hrm_comp.comp_simulate_employee', { period: '2026-12', base_salary: '1', metrics: '{}', position: '' })).status).toBe(403)
  await emp.page.goto('/vita/hrm/pay-rules')
  await expect(emp.page.getByTestId('rule-config')).toHaveCount(0)
  expect(hr.errors, hr.errors.join('\n')).toEqual([])
})

// ---------------------------------------------------------------- 3. Nhập sao kê sổ quỹ
test('treasury: nhập sao kê Dry-Run, ghi sổ, nhập lại idempotent, F5', async () => {
  const acc = await login(ACC)
  const p = acc.page
  acc.errors.length = 0
  const books = (await call(acc, 'treasury.api.treasury.book_list', {}, 'GET')).msg as Json[]
  const before = Number(books.find((b) => b.code === 'NH-VCB').ending_balance)

  const file = join(tmpdir(), `sao-ke-${TAG}.csv`)
  const csv = [
    'Ngày giao dịch,Nội dung,Số tham chiếu,Ghi nợ,Ghi có',
    `${sameDay(3)},Thu tien KH ${TAG} A,FT-${TAG}-1,,5000000`,
    `${sameDay(3)},Chi phi ${TAG} B,FT-${TAG}-2,1200000,`,
    'khong-phai-ngay,Dong loi,FT-X,100000,',
    `${sameDay(10)},Long Chau thanh toan cong no,FT010,,28500000`,
  ].join('\n')
  writeFileSync(file, `﻿${csv}`, 'utf8')

  await p.goto('/vita/treasury/import')
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Nhập sao kê vào sổ quỹ')
  await p.getByTestId('import-book').selectOption('NH-VCB')
  await p.getByTestId('import-file').setInputFiles(file)
  await expect(p.getByTestId('import-map-date')).toHaveValue('0')
  await p.getByTestId('import-preview').click()
  await expect(p.getByTestId('import-ok')).toHaveText('2')
  await expect(p.getByTestId('import-dup')).toHaveText('1')
  await expect(p.getByTestId('import-err')).toHaveText('1')
  expect(digits(await p.getByTestId('import-closing').textContent())).toBe(before + 3_800_000)
  await p.getByRole('button', { name: /^Lỗi \(1\)/ }).click()
  await expect(p.getByRole('row', { name: /khong-phai-ngay|Dong loi/ }).first()).toContainText('Ngày không hợp lệ')
  await p.getByRole('button', { name: /^Trùng \(1\)/ }).click()
  await expect(p.getByRole('row', { name: /Long Chau/ }).first()).toContainText('Đã có')
  await p.getByRole('button', { name: /^Tất cả/ }).click()
  await shots(p, 'treasury_import')
  // Dry-Run không ghi sổ
  expect(Number(((await call(acc, 'treasury.api.treasury.book_list', {}, 'GET')).msg as Json[]).find((b) => b.code === 'NH-VCB').ending_balance)).toBe(before)

  await p.getByTestId('import-commit').click()
  await p.getByRole('alertdialog').getByRole('button', { name: 'Ghi sổ' }).click()
  await expect(p.getByTestId('import-done')).toBeVisible()
  await expect(p.getByTestId('import-written')).toHaveText('2')
  expect(digits(await p.getByTestId('import-ending').textContent())).toBe(before + 3_800_000)
  const after = Number(((await call(acc, 'treasury.api.treasury.book_list', {}, 'GET')).msg as Json[]).find((b) => b.code === 'NH-VCB').ending_balance)
  expect(after).toBe(before + 3_800_000)

  // Nhập lại đúng tệp: mọi dòng hợp lệ đã trùng -> không ghi thêm, số dư không đổi
  await p.getByRole('button', { name: 'Nhập tệp khác' }).click()
  await p.getByTestId('import-book').selectOption('NH-VCB')
  await p.getByTestId('import-file').setInputFiles(file)
  await p.getByTestId('import-preview').click()
  await expect(p.getByTestId('import-ok')).toHaveText('0')
  await expect(p.getByTestId('import-dup')).toHaveText('3')
  await expect(p.getByTestId('import-commit')).toBeDisabled()
  expect(Number(((await call(acc, 'treasury.api.treasury.book_list', {}, 'GET')).msg as Json[]).find((b) => b.code === 'NH-VCB').ending_balance)).toBe(after)

  // Khoản chi vượt quỹ bị chặn trước khi ghi
  const big = join(tmpdir(), `sao-ke-lon-${TAG}.csv`)
  writeFileSync(big, `Ngày giao dịch,Nội dung,Ghi nợ,Ghi có\n${sameDay(2)},Chi vuot quy ${TAG},9999999999,\n`, 'utf8')
  await p.getByRole('button', { name: 'Ghép lại cột' }).click()
  await p.getByRole('button', { name: 'Chọn tệp khác' }).click()
  await p.getByTestId('import-book').selectOption('QT-HCM')
  await p.getByTestId('import-file').setInputFiles(big)
  await p.getByTestId('import-preview').click()
  await expect(p.getByText(/Quỹ không đủ/)).toBeVisible()
  await expect(p.getByTestId('import-commit')).toBeDisabled()

  // F5 sang sổ quỹ: số dư và dòng vừa nhập còn đó, đánh dấu nguồn Nhập sao kê
  await p.goto('/vita/treasury?book=NH-VCB')
  await expect(p.getByTestId('cashbook-ending')).toHaveText(new RegExp(String(after).replace(/\B(?=(\d{3})+(?!\d))/g, '\\.')))
  await expect(p.getByRole('row', { name: new RegExp(`Thu tien KH ${TAG} A`) })).toContainText('Nhập sao kê')
  await p.reload()
  await expect(p.getByRole('row', { name: new RegExp(`Chi phi ${TAG} B`) })).toBeVisible()

  // RBAC: nhân viên không có module quỹ
  const emp = await login(SALES)
  expect((await call(emp, 'treasury.api.treasury.statement_parse', { filename: 'a.csv', content_base64: '' })).status).toBe(403)
  expect((await call(emp, 'treasury.api.treasury.book_list', {}, 'GET')).status).toBe(403)
  await emp.page.goto('/vita/treasury/import')
  await expect(emp.page.getByTestId('statement-import')).toHaveCount(0)
  expect(acc.errors, acc.errors.join('\n')).toEqual([])
})

// ---------------------------------------------------------------- 4. Vòng đời hóa đơn điện tử
test('einvoice: lập, phát hành, điều chỉnh, thay thế, hủy, PDF/XML, nhật ký CQT', async () => {
  const acc = await login(ACC)
  const p = acc.page
  acc.errors.length = 0
  await p.goto('/vita/einvoice')
  await expect(p.getByRole('heading', { level: 1 })).toHaveText('Hóa đơn điện tử')
  await expect(p.getByRole('row', { name: /Tâm Anh/ }).first()).toBeVisible()

  // Lập và phát hành
  await p.getByTestId('cta').click()
  await p.getByTestId('inv-source').fill(`SO-${TAG}`)
  await p.getByTestId('inv-customer').fill(`Công ty TNHH ${TAG}`)
  await p.getByTestId('inv-taxcode').fill('0312345680')
  await p.getByTestId('inv-line').first().getByLabel('Dòng 1: tên hàng').fill('Găng tay nitrile')
  await p.getByTestId('inv-line').first().getByLabel('Dòng 1: số lượng').fill('2')
  await p.getByTestId('inv-price').first().fill('1000000')
  expect(digits(await p.getByTestId('inv-grand').textContent())).toBe(2_160_000)
  await p.getByTestId('inv-taxcode').fill('123')
  await expect(p.getByRole('alert').filter({ hasText: 'Mã số thuế gồm 10 số' })).toBeVisible()
  await p.getByTestId('inv-taxcode').fill('0312345680')
  await p.getByTestId('inv-create-issue').click()
  await toast(p, /Đã lập và phát hành/)
  const d = p.getByTestId('einvoice-detail')
  await expect(d).toContainText('Đã phát hành')
  await expect(p.getByTestId('detail-grand')).toContainText('2.160.000')
  await expect(p.getByTestId('tax-log')).toContainText('CQT tiếp nhận')

  // PDF/XML qua nhà cung cấp chạy thử (offline)
  const [pdf] = await Promise.all([p.waitForEvent('download'), p.getByRole('button', { name: 'Tải PDF' }).click()])
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/)
  const pdfBytes = readFileSync((await pdf.path()) as string)
  expect(pdfBytes.subarray(0, 5).toString('latin1')).toBe('%PDF-')
  expect(pdfBytes.length).toBeGreaterThan(600)
  const [xml] = await Promise.all([p.waitForEvent('download'), p.getByTestId('file-xml').click()])
  expect(xml.suggestedFilename()).toMatch(/\.xml$/)
  expect(readFileSync((await xml.path()) as string, 'utf8')).toContain('<HDon')
  const [popup] = await Promise.all([p.context().waitForEvent('page'), p.getByTestId('file-pdf').click()])
  expect(popup.url()).toMatch(/^blob:/)
  await popup.close()

  // Điều chỉnh: thiếu lý do / không đổi gì bị chặn; tăng số lượng -> Điều chỉnh tăng
  await p.getByTestId('inv-adjust').click()
  await p.getByTestId('inv-adjust-go').click()
  await expect(p.getByTestId('inv-form-error')).toContainText('Chưa có thay đổi')
  await p.getByTestId('inv-line').first().getByLabel('Dòng 1: số lượng').fill('3')
  await expect(p.getByTestId('adjust-kind')).toContainText('Điều chỉnh tăng')
  await p.getByTestId('inv-adjust-go').click()
  await expect(p.getByTestId('inv-form-error')).toContainText('lý do')
  await p.getByTestId('inv-reason').fill('Bổ sung 1 hộp theo đơn bổ sung')
  await p.getByTestId('inv-adjust-go').click()
  await toast(p, /điều chỉnh tăng/i)
  await expect(d).toContainText('Đã điều chỉnh')
  await expect(p.getByTestId('detail-grand')).toContainText('3.240.000')
  await expect(p.getByTestId('adjust-history')).toContainText('Điều chỉnh tăng')
  expect(await p.getByTestId('tax-log').locator('li').count()).toBeGreaterThanOrEqual(6)

  // Thay thế: hóa đơn mới liên kết original_invoice_id; hóa đơn gốc thành Đã thay thế
  await p.getByTestId('inv-replace').click()
  await p.getByTestId('inv-price').first().fill('1100000')
  await p.getByTestId('inv-reason').fill('Sai đơn giá trên hóa đơn gốc')
  await p.getByTestId('inv-replace-go').click()
  await toast(p, /hóa đơn thay thế/)
  await expect(d).toContainText('Hóa đơn thay thế')
  await expect(p.getByText(/Thay thế cho hóa đơn/)).toBeVisible()
  await p.locator('.bnote .linkbtn').first().click()
  await expect(d).toContainText('Đã thay thế')
  await expect(p.getByTestId('allowed-actions')).toContainText('không có')
  await expect(p.getByText(/Đã được thay thế bằng hóa đơn/)).toBeVisible()
  await p.locator('.bnote .linkbtn').first().click()
  await expect(d).toContainText('Hóa đơn thay thế')
  await shots(p, 'einvoice_lifecycle')

  // Hủy: bắt buộc lý do và số biên bản
  await p.getByTestId('inv-cancel').click()
  await p.getByTestId('cancel-reason').fill('Khách hủy hợp đồng')
  await p.getByTestId('act-cancel').click()
  await expect(p.getByTestId('inv-form-error')).toContainText('biên bản')
  await p.getByTestId('cancel-minutes').fill(`BB-${TAG}`)
  await p.getByTestId('act-cancel').click()
  await toast(p, /Đã hủy hóa đơn/)
  await expect(d).toContainText('Đã hủy')
  await expect(d).toContainText(`BB-${TAG}`)

  // F5: danh sách và chi tiết còn nguyên
  await p.reload()
  const row = p.getByRole('row', { name: new RegExp(`Công ty TNHH ${TAG}`) })
  await expect(row.first()).toBeVisible()
  expect(await row.count()).toBe(2)
  await expect(p.getByRole('button', { name: /^Đã hủy \(\d+\)/ })).toBeVisible()

  // CQT từ chối (MST sai) -> gửi lại
  await p.getByRole('row', { name: /Hoàn Mỹ/ }).first().click()
  await expect(p.getByTestId('tax-log')).toContainText('CQT từ chối')
  await p.getByTestId('tax-resend').click()
  await toast(p, /gửi lại cơ quan thuế/i)

  // RBAC: nhân viên không có module hóa đơn
  const emp = await login(SALES)
  expect((await call(emp, 'einvoice.api.einvoice.list_invoices', {}, 'GET')).status).toBe(403)
  expect((await call(emp, 'einvoice.api.einvoice.cancel', { name: 'x', reason: 'x', cancel_date: '2026-12-10', agreement_no: 'x' })).status).toBe(403)
  await emp.page.goto('/vita/einvoice')
  await expect(emp.page.getByTestId('einvoice')).toHaveCount(0)
  expect(acc.errors, acc.errors.join('\n')).toEqual([])
})
