import { expect, test, type Page } from '@playwright/test'
import { api, asUser, isoDate, M, seed } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

async function fefo(page: Page, qty: string, opts: { full?: boolean } = {}): Promise<void> {
  await page.locator('[data-field="item"]').fill('GANG-TAY')
  await page.locator('[data-field="qty"]').fill(qty)
  await page.locator('[data-field="delivery_date"]').fill(isoDate(30))
  const full = page.locator('[data-field="full"]')
  if (opts.full === false) await full.uncheck()
  await page.getByTestId('fefo-simulate').click()
}

test('gói thầu: danh sách, hạn mức hiệu lực kèm dung sai ở chi tiết', async ({ page }) => {
  await seed(page, { path: '/vita/tender' })
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await page.getByTestId('list-row').filter({ hasText: 'khẩu trang' }).locator('a').first().click()
  await expect(page.getByTestId('action-note').first()).toContainText('250')
  await expect(page.getByTestId('action-note').first()).toContainText('262.5')
  await expect(page.getByTestId('create-btn')).toHaveCount(0)
})

test('đơn gọi hàng: mô phỏng quota, vượt hạn mức bị từ chối 409, tạo rồi huỷ trả lại hạn mức', async ({ page }) => {
  await seed(page, { path: '/vita/tender/call-offs/new' })
  await page.locator('[data-field="tender"]').selectOption('TND-0002')
  await page.locator('[data-field="qty"]').fill('200')
  await page.locator('[data-field="delivery_date"]').fill(isoDate(10))
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('server-error')).toBeVisible()
  expect(await api(page, 'demo@vita', `${M.TND}create_call_off`, { tender: 'TND-0002', qty: '200', delivery_date: isoDate(10) })).toMatchObject({ ok: false, code: 'ERR_TENDER_QUOTA_EXCEEDED' })

  await page.locator('[data-field="qty"]').fill('150')
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('simulate-result')).toContainText('Tối đa được gọi: 262.5')
  await expect(page.getByTestId('simulate-result')).toContainText('Tổng đã gọi sau đơn này: 250')
  await page.getByTestId('save-btn').click()
  await expect(page.getByTestId('doc-detail')).toContainText('150')
  await expect(page.getByTestId('doc-detail').getByTestId('status-badge').first()).toHaveText('Đang mở')

  await page.locator('[data-action="cancel"]').click()
  await page.getByTestId('confirm-yes').click()
  await expect(page.locator('[data-action="cancel"]')).toHaveCount(0)
  const again = await api(page, 'demo@vita', `${M.TND}simulate_call_off`, { tender: 'TND-0002', qty: '150' })
  expect(again).toMatchObject({ ok: true })
})

test('đơn gọi hàng: kiểm tra ở client và RBAC (chỉ đọc không tạo được, không huỷ được)', async ({ page }) => {
  await seed(page, { path: '/vita/tender/call-offs/new' })
  await page.getByTestId('save-btn').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await asUser(page, 'viewer@vita', '/vita/tender/call-offs')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('create-btn')).toHaveCount(0)
  await page.getByTestId('list-row').locator('a').first().click()
  await expect(page.locator('[data-action]')).toHaveCount(0)
  await page.goto('/vita/tender/call-offs/new')
  await expect(code(page)).toHaveText('ERR_PERMISSION_DENIED')
  expect(await api(page, 'viewer@vita', `${M.TND}create_call_off`, { tender: 'TND-0001', qty: '1', delivery_date: isoDate(5) })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
})

test('FEFO: lô hết hạn sớm trước, lô thiếu CQ hoặc hết hạn bị loại kèm lý do, phần thiếu thành đề nghị mua', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await fefo(page, '400')
  await expect(page.getByTestId('fefo-reserved')).toHaveText('300')
  await expect(page.getByTestId('fefo-shortage')).toHaveText('100')
  await expect(page.getByTestId('fefo-mr')).toHaveText('100')
  await expect(page.getByTestId('fefo-alloc-row')).toHaveCount(1)
  await expect(page.getByTestId('fefo-alloc-row')).toContainText('LOT-GT-01')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-02' })).toContainText('Thiếu CQ đã xác minh')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-03' })).toContainText('Hết hạn trước ngày giao')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-CO-01' })).toHaveCount(0)
})

test('FEFO: bỏ yêu cầu hồ sơ đầy đủ thì lô chờ CQ được dùng, đủ hàng thì không còn đề nghị mua', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await fefo(page, '400', { full: false })
  await expect(page.getByTestId('fefo-shortage')).toHaveText('0')
  await expect(page.getByTestId('fefo-mr')).toHaveText('0')
  await expect(page.getByTestId('fefo-alloc-row')).toHaveCount(2)
  await expect(page.getByTestId('fefo-alloc-row').first()).toContainText('LOT-GT-02')
  // mô phỏng không ghi dữ liệu
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-empty')).toBeVisible()
})

test('FEFO: yêu cầu hạn dùng tối thiểu loại lô cận date; giữ chỗ thật ghi giữ chỗ tồn', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.locator('[data-field="min_months"]').fill('6')
  await fefo(page, '100', { full: false })
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-02' })).toContainText('Hạn dùng còn ít hơn')
  await expect(page.getByTestId('fefo-alloc-row')).toContainText('LOT-GT-01')
  await page.getByTestId('fefo-reserve').click()
  await expect(page.getByTestId('fefo-result')).toContainText('Đã giữ chỗ')
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('list-row')).toContainText('LOT-GT-01')
})

test('FEFO: kiểm tra đầu vào và RBAC (chỉ đọc mô phỏng được nhưng không giữ chỗ thật)', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.getByTestId('fefo-simulate').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await page.locator('[data-field="min_ratio"]').fill('150')
  await page.getByTestId('fefo-simulate').click()
  await expect(page.getByRole('alert').filter({ hasText: '0 đến 100' })).toBeVisible()

  await asUser(page, 'viewer@vita', '/vita/tender/fefo')
  await expect(page.getByTestId('fefo-simulate')).toBeVisible()
  await expect(page.getByTestId('fefo-reserve')).toHaveCount(0)
})

test('rổ mua chung: tiến độ MOQ/MOV, chia chi phí Largest Remainder không lệch đồng nào', async ({ page }) => {
  await seed(page, { path: '/vita/tender/pools' })
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await page.getByTestId('list-row').filter({ hasText: 'Công ty Nhập khẩu Đông Á' }).locator('a').first().click()
  await expect(page.getByTestId('pool-detail')).toContainText('Mua chung với đối tác')
  await page.locator('[data-pool-qty]').first().fill('250')
  await page.locator('[data-pool-amount]').first().fill('100000000')
  await expect(page.getByTestId('moq-bar')).toHaveAttribute('value', '25')
  await expect(page.getByTestId('mov-bar')).toHaveAttribute('value', '20')

  await page.getByTestId('pool-add').click()
  await page.locator('[data-pool-qty]').nth(1).fill('2')
  await page.locator('[data-pool-qty]').first().fill('1')
  await page.locator('[data-field="shared_cost"]').fill('1000')
  const rows = page.getByTestId('alloc-row')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText('333')
  await expect(rows.nth(1)).toContainText('667')
  await page.locator('[data-field="shared_cost"]').fill('10,5')
  await expect(page.getByTestId('alloc-error')).toBeVisible()
})

test('rổ mua chung: khoá rổ cần đủ điều kiện, lý do hiện bằng tiếng Việt, khoá xong không sửa được', async ({ page }) => {
  await seed(page, { path: '/vita/tender/pools' })
  await page.getByTestId('list-row').filter({ hasText: 'Công ty Nhập khẩu Đông Á' }).locator('a').first().click()
  await page.locator('select[name="p-type-0"]').selectOption('EXTERNAL_PARTNER')
  await page.locator('[data-pool-qty]').first().fill('500')
  await page.locator('[data-pool-amount]').first().fill('100000000')
  await page.getByTestId('pool-lock').click()
  await expect(page.getByTestId('lock-reasons')).toContainText('chưa xác nhận')
  await expect(page.getByTestId('lock-reasons')).toContainText('MOQ')

  await page.locator('select[name="p-status-0"]').selectOption('CONFIRMED')
  await page.locator('[data-pool-qty]').first().fill('1000')
  await page.locator('[data-pool-amount]').first().fill('500000000')
  await page.getByTestId('pool-lock').click()
  await expect(page.getByTestId('pool-locked')).toBeVisible()
  await expect(page.getByTestId('pool-lock')).toHaveCount(0)
  await expect(page.locator('[data-pool-qty]').first()).toBeDisabled()
  await page.goto('/vita/tender/pools')
  await expect(page.getByTestId('list-row').filter({ hasText: 'Công ty Nhập khẩu Đông Á' })).toContainText('Đã khoá rổ')
})

test('rổ mua chung: không có pháp nhân nhập khẩu thì không khoá được; thiếu quyền lock_unlock không thấy nút', async ({ page }) => {
  await seed(page, { path: '/vita/tender/pools' })
  expect(await api(page, 'demo@vita', `${M.TND}lock_pool`, { pool: 'PP-0002', total_qty: '1', total_amount: '1', lines: '[]' })).toBeDefined()
  await asUser(page, 'manager@vita', '/vita/tender/pools')
  await page.getByTestId('list-row').first().locator('a').first().click()
  await expect(page.getByTestId('pool-detail')).toBeVisible()
  await expect(page.getByTestId('pool-lock')).toHaveCount(0)
  expect(await api(page, 'manager@vita', `${M.TND}lock_pool`, { pool: 'PP-0001', total_qty: '1000', total_amount: '999999999', lines: '[]' })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
})

test('thầu: tắt module chặn mọi route và API; kéo theo khi kho tắt', async ({ page }) => {
  await seed(page, { modules: { mod_inventory: true, mod_tender_moq: false }, path: '/vita/' })
  await expect(page.locator('[data-nav="tender"]')).toHaveCount(0)
  for (const path of ['/vita/tender', '/vita/tender/call-offs', '/vita/tender/fefo', '/vita/tender/pools', '/vita/tender/pools/PP-0001']) {
    await page.goto(path)
    await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  }
  expect(await api(page, 'demo@vita', `${M.TND}simulate_call_off`, { tender: 'TND-0001', qty: '1' })).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
  await seed(page, { modules: { mod_inventory: false, mod_tender_moq: true }, path: '/vita/tender' })
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
})

test('thầu responsive: 390 không tràn ngang, bảng thành thẻ', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.setViewportSize({ width: 390, height: 844 })
  await fefo(page, '400')
  await expect(page.getByTestId('fefo-result')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await page.goto('/vita/tender')
  await expect(page.getByTestId('list-card')).toHaveCount(2)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await page.goto('/vita/tender/pools')
  await page.getByTestId('list-card').first().locator('a').first().click()
  await expect(page.getByTestId('pool-detail')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(page.getByTestId('pool-lines').locator('thead')).toBeVisible()
})
