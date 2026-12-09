import { expect, test, type Page } from '@playwright/test'
import { api, apiOk, asUser, M, seed } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
const row = (page: Page, text: string) => page.getByTestId('list-row').filter({ hasText: text })

async function reserve(page: Page, qty = '400', reservedFor = 'SO-9'): Promise<void> {
  await apiOk(page, 'demo@vita', `${M.INV}reserve`, { item: 'GANG-TAY', warehouse: 'Kho chính', qty, reserved_for: reservedFor })
}

test('giữ chỗ FEFO: lô hết hạn sớm trước, hiện RESERVED; giải phóng đưa mọi dòng cùng chứng từ về RELEASED', async ({ page }) => {
  await seed(page)
  await reserve(page)
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await expect(row(page, 'LOT-GT-02')).toContainText('Đang giữ chỗ')
  await expect(row(page, 'LOT-GT-01')).toContainText('SO-9')

  await row(page, 'LOT-GT-02').locator('a').first().click()
  await expect(page.getByTestId('action-note')).toContainText('Đang giữ chỗ')
  await page.locator('[data-action="release"]').click()
  await expect(page.getByTestId('confirm-text')).toContainText('cùng chứng từ nguồn')
  await page.getByTestId('confirm-yes').click()
  await expect(page.getByTestId('toast')).toContainText('Đã giải phóng')
  await expect(page.locator('[data-action="release"]')).toHaveCount(0)
  await expect(page.getByTestId('doc-detail').getByTestId('status-badge').first()).toHaveText('Đã giải phóng')

  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-row').locator('[data-status="RELEASED"]')).toHaveCount(2)
  await expect(page.getByTestId('list-row').locator('[data-status="RESERVED"]')).toHaveCount(0)
})

test('lọc theo trạng thái và tìm theo lô', async ({ page }) => {
  await seed(page)
  await reserve(page, '100', 'SO-1')
  await reserve(page, '50', 'SO-2')
  await apiOk(page, 'demo@vita', `${M.INV}release`, { reserved_for: 'SO-2', reason: 'MANUAL' })
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await page.getByRole('button', { name: 'Đã giải phóng' }).click()
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('list-row')).toContainText('SO-2')
  await page.getByTestId('chip-all').click()
  await page.getByTestId('list-search').fill('LOT-GT-02')
  await expect(page.getByTestId('list-row')).toHaveCount(2)
})

test('lô: hạn dùng và trạng thái CO/CQ, lô thiếu hồ sơ hoặc hết hạn bị đánh dấu', async ({ page }) => {
  await seed(page, { path: '/vita/inventory/batches' })
  await expect(page.getByTestId('list-row')).toHaveCount(5)
  await expect(row(page, 'LOT-GT-01')).toContainText('Đủ điều kiện xuất')
  await expect(row(page, 'LOT-GT-02')).toContainText('Chờ xác minh')
  await expect(row(page, 'LOT-GT-02')).toContainText('Thiếu hồ sơ CO/CQ')
  await expect(row(page, 'LOT-GT-02').getByTestId('expiry-badge')).toContainText('Sắp hết hạn')
  await expect(row(page, 'LOT-GT-03')).toContainText('Đã hết hạn')
  await expect(row(page, 'LOT-CO-01')).toContainText('Thiếu hồ sơ CO/CQ')
  await expect(row(page, 'LOT-GT-03').getByTestId('expiry-badge')).toContainText('Quá hạn')

  await row(page, 'LOT-GT-02').locator('a').first().click()
  await expect(page.getByTestId('doc-detail')).toContainText('CQ (chất lượng)')
  await expect(page.getByTestId('cocq-badge')).toHaveCount(2)
  await expect(page.getByTestId('doc-detail')).toContainText('Thiếu hồ sơ CO/CQ')
})

test('lô lọc theo điều kiện xuất', async ({ page }) => {
  await seed(page, { path: '/vita/inventory/batches' })
  await page.getByRole('button', { name: 'Đã hết hạn' }).click()
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('list-row')).toContainText('LOT-GT-03')
})

test('RBAC: vị trí chỉ đọc thấy danh sách nhưng không có nút giải phóng; server cũng từ chối', async ({ page }) => {
  await seed(page)
  await reserve(page)
  await asUser(page, 'viewer@vita', '/vita/inventory')
  await expect(page.getByTestId('list-row')).toHaveCount(2)
  await page.getByTestId('list-row').first().locator('a').first().click()
  await expect(page.getByTestId('doc-detail')).toBeVisible()
  await expect(page.locator('[data-action]')).toHaveCount(0)
  expect(await api(page, 'viewer@vita', `${M.INV}release`, { reserved_for: 'SO-9' })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
  expect(await api(page, 'viewer@vita', `${M.INV}reserve`, { item: 'GANG-TAY', warehouse: 'Kho chính', qty: '1', reserved_for: 'X' })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
  // quản lý có quyền ghi thì thấy nút
  await asUser(page, 'manager@vita', '/vita/inventory')
  await page.getByTestId('list-row').first().locator('a').first().click()
  await expect(page.locator('[data-action="release"]')).toBeVisible()
})

test('tắt module kho: menu ẩn, route bị chặn ERR_MODULE_DISABLED, kéo theo retail và tender', async ({ page }) => {
  await seed(page, { modules: { mod_inventory: false, mod_retail: true, mod_tender_moq: true } , path: '/vita/'})
  await expect(page.locator('[data-nav="inventory"]')).toHaveCount(0)
  await expect(page.locator('[data-nav="retail"]')).toHaveCount(0)
  for (const path of ['/vita/inventory', '/vita/inventory/batches', '/vita/retail', '/vita/tender']) {
    await page.goto(path)
    await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  }
  expect(await api(page, 'demo@vita', `${M.INV}simulate_reserve`, { item: 'GANG-TAY', warehouse: 'Kho chính', qty: '1' })).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
})

test('responsive: 1440 là bảng, 390 là thẻ không tràn ngang', async ({ page }) => {
  await seed(page, { path: '/vita/inventory/batches' })
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(page.getByTestId('list-table')).toBeVisible()
  await expect(page.getByTestId('list-cards')).toBeHidden()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('list-cards')).toBeVisible()
  await expect(page.getByTestId('list-card')).toHaveCount(5)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
})
