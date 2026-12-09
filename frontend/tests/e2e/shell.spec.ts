import { expect, test, type Page } from '@playwright/test'

const nav = (page: Page, id: string) => page.locator(`[data-nav="${id}"]`)

test.beforeEach(async ({ page }) => {
  await page.goto('/vita/')
  await page.evaluate(() => localStorage.clear())
  await page.goto('/vita/')
})

test('1. mặc định chỉ thấy Tổng quan + mục quản trị (mọi module nghiệp vụ tắt)', async ({ page }) => {
  await expect(page.getByTestId('shell')).toBeVisible()
  await expect(nav(page, 'home')).toBeVisible()
  await expect(nav(page, 'admin-modules')).toBeVisible()
  for (const id of ['sales', 'purchase', 'retail', 'tender', 'hrm']) await expect(nav(page, id)).toHaveCount(0)
})

test('2. bật rồi tắt module: menu hiện/ẩn và route bị chặn khi tắt', async ({ page }) => {
  await page.goto('/vita/admin/modules')
  await page.getByTestId('toggle-mod_sales').click()
  await expect(nav(page, 'sales')).toBeVisible()
  await nav(page, 'sales').click()
  await expect(page.getByTestId('module-list')).toBeVisible()

  await page.goto('/vita/admin/modules')
  await page.getByTestId('toggle-mod_sales').click()
  await expect(nav(page, 'sales')).toHaveCount(0)
  await page.goto('/vita/sales')
  await expect(page.getByTestId('forbidden-code')).toHaveText('ERR_MODULE_DISABLED')
})

test('3. phụ thuộc cứng: retail chỉ hiệu lực khi inventory bật', async ({ page }) => {
  await page.goto('/vita/admin/modules')
  await page.getByTestId('toggle-mod_retail').click()
  await expect(nav(page, 'retail')).toHaveCount(0)
  await page.getByTestId('toggle-mod_inventory').click()
  await expect(nav(page, 'inventory')).toBeVisible()
  await expect(nav(page, 'retail')).toBeVisible()
  await page.getByTestId('toggle-mod_inventory').click()
  await expect(nav(page, 'retail')).toHaveCount(0)
})

test('4. mobile 390: menu thu thành drawer, không tràn ngang', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/vita/')
  await expect(page.getByTestId('menu-btn')).toBeVisible()
  await expect(page.getByTestId('rail')).not.toBeInViewport()
  await page.getByTestId('menu-btn').click()
  await expect(page.getByTestId('rail')).toBeInViewport()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})

test('5. desktop 1440 và tablet 768: bố cục đúng breakpoint', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/vita/')
  await expect(page.getByTestId('menu-btn')).toBeHidden()
  await expect(page.getByTestId('rail')).toBeInViewport()
  await page.setViewportSize({ width: 768, height: 1024 })
  await expect(page.getByTestId('menu-btn')).toBeVisible()
})

test('tải lại route sâu vẫn dựng được trang (mọi route nằm dưới /vita)', async ({ page }) => {
  await page.goto('/vita/admin/modules')
  await page.getByTestId('toggle-mod_sales').click()
  await nav(page, 'sales').click()
  await expect(page.getByTestId('module-list')).toBeVisible()
  await page.reload()
  await expect(page).toHaveURL(/\/vita\/sales$/)
  await expect(page.getByTestId('module-list')).toBeVisible()
  await page.goto('/vita')
  await expect(page).toHaveURL(/\/vita\/home$/)
  await expect(page.getByTestId('shell')).toBeVisible()
})
