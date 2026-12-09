import { expect, test, type Page } from '@playwright/test'
import { apiOk, asUser, bigLines, M, seed } from './helpers'

const kpi = (page: Page, id: string) => page.locator(`[data-kpi="${id}"]`)
const app = (page: Page, id: string) => page.locator(`[data-app="${id}"]`)
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

async function pendingPurchase(page: Page): Promise<void> {
  const r = await apiOk(page, 'demo@vita', `${M.P}create_request`, { title: 'Mua găng tay', supplier: 'NCC A', lines_json: bigLines('10', '600000') })
  await apiOk(page, 'demo@vita', `${M.P}submit_request`, { name: String(r['name']) })
}

test('Tổng quan: thẻ KPI chỉ cho module bật, số đếm theo dữ liệu thật', async ({ page }) => {
  await seed(page, { path: '/vita/' })
  await pendingPurchase(page)
  await page.goto('/vita/')
  for (const id of ['approvals', 'purchase', 'sales', 'contracts', 'inventory', 'accounting', 'retail', 'hrm', 'tender']) await expect(kpi(page, id)).toBeVisible()
  await expect(kpi(page, 'purchase')).toContainText('1')
  await expect(kpi(page, 'retail')).toContainText('2')
  await expect(kpi(page, 'tender')).toContainText('1')
  await expect(app(page, 'sales')).toBeVisible()
  await expect(app(page, 'home')).toHaveCount(0)
})

test('Tổng quan: tắt module thì thẻ KPI và ô ứng dụng biến mất, kể cả module phụ thuộc cứng', async ({ page }) => {
  await seed(page, { path: '/vita/' })
  await expect(kpi(page, 'retail')).toBeVisible()
  await page.goto('/vita/admin/modules')
  const toggle = page.getByTestId('toggle-mod_inventory')
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await page.goto('/vita/')
  await expect(kpi(page, 'inventory')).toHaveCount(0)
  await expect(kpi(page, 'retail')).toHaveCount(0)
  await expect(kpi(page, 'tender')).toHaveCount(0)
  await expect(app(page, 'tender')).toHaveCount(0)
  await expect(kpi(page, 'sales')).toBeVisible()
})

test('Tổng quan: hàng đợi duyệt của tôi lấy từ my_queue và dẫn tới phiếu', async ({ page }) => {
  await seed(page, { path: '/vita/' })
  await pendingPurchase(page)
  await asUser(page, 'manager@vita', '/vita/')
  await expect(page.getByTestId('home-queue-row')).toHaveCount(1)
  await expect(kpi(page, 'approvals')).toContainText('1')
  await page.getByTestId('home-queue-row').locator('a').click()
  await expect(page).toHaveURL(/\/vita\/approvals\/AR-0001/)

  // người tạo không có phiếu nào chờ mình
  await asUser(page, 'demo@vita', '/vita/')
  await expect(page.getByTestId('home-queue-empty')).toBeVisible()
})

test('Tổng quan: vị trí chỉ đọc không thấy hàng đợi khi module duyệt tắt, và không có mục quản trị', async ({ page }) => {
  await seed(page, { user: 'viewer@vita', modules: { mod_sales: true }, path: '/vita/' })
  await expect(page.getByTestId('home-queue')).toHaveCount(0)
  await expect(kpi(page, 'sales')).toBeVisible()
  await expect(kpi(page, 'purchase')).toHaveCount(0)
  await expect(page.locator('[data-nav="admin-modules"]')).toHaveCount(0)
  await expect(page.locator('[data-nav="sales"]')).toBeVisible()
})

test('Tổng quan: không có module nghiệp vụ nào thì báo trống, không lỗi', async ({ page }) => {
  await seed(page, { modules: {}, path: '/vita/' })
  await expect(page.getByTestId('kpi-empty')).toBeVisible()
})

test('Tổng quan: 1440 xếp lưới nhiều cột, 390 một cột và không tràn ngang', async ({ page }) => {
  await seed(page, { path: '/vita/' })
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/vita/')
  const a = await kpi(page, 'approvals').boundingBox()
  const b = await kpi(page, 'purchase').boundingBox()
  expect(a && b && Math.abs(a.y - b.y) < 2).toBe(true)
  expect(await overflow(page)).toBeLessThanOrEqual(0)

  await page.setViewportSize({ width: 390, height: 844 })
  const c = await kpi(page, 'approvals').boundingBox()
  const d = await kpi(page, 'purchase').boundingBox()
  expect(c && d && d.y > c.y).toBe(true)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
})
