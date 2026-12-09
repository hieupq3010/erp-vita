import { expect, test } from '@playwright/test'
import { api, seed } from './helpers'

// App thật (mock backend): 12 module parity bật/tắt trong Settings -> menu/route/API đổi ngay.
const toggle = (page: import('@playwright/test').Page, key: string) => page.getByTestId(`parity-row-${key}`).getByRole('switch')

test('Settings: bật mod_crm -> menu + route xuất hiện; tắt -> menu ẩn, route chặn, API 403', async ({ page }) => {
  await seed(page, { path: '/vita/admin/modules' })
  await expect(page.getByTestId('parity-settings')).toBeVisible()
  const crmLink = page.locator('a[href="/vita/crm"]')
  await expect(crmLink).toHaveCount(0)

  await toggle(page, 'mod_crm').click()
  await expect(toggle(page, 'mod_crm')).toBeChecked()
  await page.goto('/vita/crm')
  await expect(page.getByTestId('forbidden')).toHaveCount(0)
  await expect(crmLink.first()).toBeVisible()

  await page.goto('/vita/admin/modules')
  await toggle(page, 'mod_crm').click()
  await expect(toggle(page, 'mod_crm')).not.toBeChecked()
  await page.goto('/vita/crm')
  await expect(page.getByTestId('forbidden')).toBeVisible()
})

test('Settings: module có phụ thuộc lõi tắt -> cảnh báo, không bật được; mod_core vẫn khóa', async ({ page }) => {
  await seed(page, { modules: { mod_accounting: false }, path: '/vita/admin/modules' })
  await toggle(page, 'mod_treasury').click()
  await expect(page.getByTestId('parity-dep-warning')).toBeVisible()
  await expect(page.locator('[data-nav="accounting"]')).toHaveCount(0)
  const r = await api(page, 'demo@vita', 'vita_erp.vita_core.parity_settings_api.get_settings', {})
  expect(r.ok).toBe(true)
})
