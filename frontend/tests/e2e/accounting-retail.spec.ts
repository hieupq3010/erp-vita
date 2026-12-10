import { expect, test, type Page } from '@playwright/test'
import { api, apiOk, asUser, M, seed } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
const invoiceLines = (rows: { qty: string; price: string; disc?: string; tax?: string }[]) =>
  JSON.stringify(rows.map((r) => ({ item: 'GANG-TAY', qty: r.qty, unit_price: r.price, discount_percent: r.disc ?? '0', tax_percent: r.tax ?? '0' })))

async function draft(page: Page, customer: string, qty: string, price: string): Promise<string> {
  const r = await apiOk(page, 'demo@vita', `${M.ACC}create_invoice_draft`, { customer, lines_json: invoiceLines([{ qty, price }]), tax_inclusive: 0 })
  return String(r['name'])
}

test('hoá đơn nháp: xem trước do server tính, lưu rồi xem chi tiết với chiết khấu và thuế theo dòng', async ({ page }) => {
  await seed(page, { path: '/vita/accounting/new' })
  await page.locator('[data-field="customer"]').fill('Bệnh viện A')
  const row = page.getByTestId('line-row').first()
  await row.locator('[data-col="item"]').fill('GANG-TAY')
  await row.locator('[data-col="qty"]').fill('2')
  await row.locator('[data-col="unit_price"]').fill('1000')
  await row.locator('[data-col="discount"]').fill('10')
  await row.locator('[data-col="tax_rate"]').fill('10')
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('simulate-result')).toContainText('1.980')
  await expect(page.getByTestId('simulate-result')).toContainText('Thuế: 180')
  await page.getByTestId('save-btn').click()
  await expect(page.getByTestId('doc-detail')).toContainText('Bệnh viện A')
  await expect(page.getByTestId('doc-detail')).toContainText('1.980')
  await page.locator('[data-tab="lines"]').click()
  await expect(page.getByTestId('line-row')).toHaveCount(1)
  await expect(page.getByTestId('line-row')).toContainText('10')
})

test('hoá đơn nháp: dòng sai bị chặn ở client, không gọi server', async ({ page }) => {
  await seed(page, { path: '/vita/accounting/new' })
  await page.locator('[data-field="customer"]').fill('A')
  const row = page.getByTestId('line-row').first()
  await row.locator('[data-col="qty"]').fill('-1')
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await expect(page.getByTestId('simulate-result')).toHaveCount(0)
})

test('phân bổ FIFO: hoá đơn cũ nhất được trả trước, tiền thừa hiện riêng', async ({ page }) => {
  await seed(page)
  const first = await draft(page, 'Khách 1', '1', '1000')
  const second = await draft(page, 'Khách 2', '1', '2000')
  await page.goto('/vita/accounting/payments')
  await expect(page.getByTestId('due-row')).toHaveCount(2)
  await expect(page.getByTestId('due-row').first()).toContainText(first)
  await page.locator('[data-field="payment"]').fill('2500')
  await page.getByTestId('payment-simulate').click()
  const rows = page.getByTestId('alloc-row')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText(first)
  await expect(rows.first()).toContainText('1.000')
  await expect(rows.nth(1)).toContainText(second)
  await expect(rows.nth(1)).toContainText('1.500')
  await expect(page.getByTestId('alloc-unapplied')).toContainText('0 ₫')

  await page.locator('[data-field="payment"]').fill('5000')
  await page.getByTestId('payment-simulate').click()
  await expect(page.getByTestId('alloc-unapplied')).toContainText('2.000')

  await page.locator('[data-field="payment"]').fill('-5')
  await page.getByTestId('payment-simulate').click()
  await expect(page.getByTestId('payment-error')).toBeVisible()
})

test('kế toán: RBAC và tắt module', async ({ page }) => {
  await seed(page)
  await draft(page, 'A', '1', '1000')
  await asUser(page, 'viewer@vita', '/vita/accounting')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('create-btn')).toHaveCount(0)
  await page.goto('/vita/accounting/new')
  await expect(code(page)).toHaveText('ERR_PERMISSION_DENIED')
  expect(await api(page, 'viewer@vita', `${M.ACC}create_invoice_draft`, { customer: 'x', lines_json: invoiceLines([{ qty: '1', price: '1' }]) })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })

  await seed(page, { modules: { mod_accounting: false }, path: '/vita/accounting' })
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  await page.goto('/vita/accounting/payments')
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  await expect(page.locator('[data-nav="accounting"]')).toHaveCount(0)
})

test('kế toán responsive: 390 không tràn ngang ở danh sách, tạo mới và phân bổ', async ({ page }) => {
  await seed(page)
  await draft(page, 'A', '1', '1000')
  await page.setViewportSize({ width: 390, height: 844 })
  for (const path of ['/vita/accounting', '/vita/accounting/new', '/vita/accounting/payments']) {
    await page.goto(path)
    await expect(page.locator('main, .content').first()).toBeVisible()
    expect(await overflow(page)).toBeLessThanOrEqual(0)
  }
})

test('khuyến mại: trình soạn hiện danh sách luật và vùng xem trước', async ({ page }) => {
  await seed(page, { path: '/vita/retail/promotions' })
  await expect(page.getByTestId('promotions')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
})

test('bảng luật giá hiện chế độ giá, không có nút tạo', async ({ page }) => {
  await seed(page, { path: '/vita/retail' })
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await expect(page.getByTestId('list-row').filter({ hasText: 'Giá cố định' })).toHaveCount(1)
  await expect(page.getByTestId('create-btn')).toHaveCount(0)
})

test('tính giá đơn hàng: giá theo luật rồi chồng khuyến mại; lỗi nhập hiện ngay', async ({ page }) => {
  await seed(page, { path: '/vita/retail/pricing' })
  await page.getByTestId('pricing-run').click()
  await expect(page.getByTestId('pricing-error')).toContainText('khách hàng')
  await page.locator('[data-field="customer"]').fill('Bệnh viện A')
  await page.locator('[data-line-item]').first().fill('GANG-TAY')
  await page.locator('[data-line-qty]').first().fill('10')
  await page.getByTestId('pricing-run').click()
  await expect(page.getByTestId('priced-line')).toHaveCount(1)
  await expect(page.getByTestId('priced-line')).toContainText('GANG-TAY')
  await expect(page.getByTestId('pricing-total')).toContainText('₫')
  const res = await apiOk(page, 'demo@vita', `${M.RET}simulate_order`, { customer: 'Bệnh viện A', lines: JSON.stringify([{ item: 'GANG-TAY', qty_tui: '10' }]) })
  const unit = String((res['lines'] as { unit_price: string }[])[0]?.unit_price)
  await expect(page.getByTestId('priced-unit')).toContainText(`${unit.replace(/\B(?=(\d{3})+(?!\d))/g, '.')} ₫`)
  await page.locator('[data-line-qty]').first().fill('0')
  await page.getByTestId('pricing-run').click()
  await expect(page.getByTestId('pricing-error')).toContainText('lớn hơn 0')
})

test('tích luỹ Túi: quy đổi qua UOM, trả hàng trừ ngược, SKU thiếu quy đổi bị bỏ và cảnh báo', async ({ page }) => {
  await seed(page, { path: '/vita/retail/pricing' })
  await page.locator('[data-field="customer"]').fill('Bệnh viện A')
  await page.locator('[data-field="program"]').selectOption({ label: 'Khuyến mại mùa dịch' })
  await page.locator('[data-field="date_from"]').fill('2026-01-01')
  await page.locator('[data-field="date_to"]').fill('2026-12-31')
  await page.getByTestId('acc-run').click()
  await expect(page.getByTestId('acc-bags')).toHaveText('300')
  await expect(page.getByTestId('acc-tier')).toHaveText('Bạc')
  await page.locator('[data-field="program"]').selectOption({ label: 'Giảm thêm khách quen' })
  await page.getByTestId('acc-run').click()
  await expect(page.getByTestId('acc-tier')).toHaveText('Chưa đạt bậc nào')
  await expect(page.getByTestId('acc-skipped')).toContainText('CON-70')
  await page.locator('[data-field="date_to"]').fill('2025-01-01')
  await page.getByTestId('acc-run').click()
  await expect(page.getByTestId('acc-error')).toContainText('không được trước')
})

test('bán lẻ: RBAC không thấy giá vốn, tắt module chặn route', async ({ page }) => {
  await seed(page, { path: '/vita/' })
  const asDemo = await apiOk(page, 'demo@vita', `${M.RET}simulate_order`, { customer: 'Bệnh viện A', lines: JSON.stringify([{ item: 'GANG-TAY', qty_tui: '1' }]) })
  const asManager = await apiOk(page, 'manager@vita', `${M.RET}simulate_order`, { customer: 'Bệnh viện A', lines: JSON.stringify([{ item: 'GANG-TAY', qty_tui: '1' }]) })
  expect((asDemo['lines'] as Record<string, unknown>[])[0]).toHaveProperty('cost')
  expect((asManager['lines'] as Record<string, unknown>[])[0]).not.toHaveProperty('cost')
  await asUser(page, 'viewer@vita', '/vita/retail/pricing')
  await expect(page.getByTestId('pricing')).toBeVisible()

  await seed(page, { modules: { mod_inventory: true, mod_retail: false }, path: '/vita/retail/pricing' })
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  await page.goto('/vita/retail/promotions')
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
})

test('bán lẻ responsive: 390 không tràn ngang', async ({ page }) => {
  await seed(page, { path: '/vita/retail/pricing' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.locator('[data-field="customer"]').fill('Bệnh viện A')
  await page.locator('[data-line-item]').first().fill('GANG-TAY')
  await page.locator('[data-line-qty]').first().fill('3')
  await page.getByTestId('pricing-run').click()
  await expect(page.getByTestId('priced-line')).toHaveCount(1)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await page.goto('/vita/retail/promotions')
  await expect(page.getByTestId('promotions')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
})
