import { expect, test } from '@playwright/test'
import { installBackend, ParityBackend, SCREENS } from './parity_mock'
import { PARITY_KEYS } from '../../src/modules/settings/parity_settings'

for (const [module, path] of SCREENS) {
  test(`mở ${path} (${module}) không lỗi console, không bị chặn`, async ({ page }) => {
    const errors: string[] = []
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))

    const backend = new ParityBackend()
    for (const k of PARITY_KEYS) backend.requested[k] = true
    await installBackend(page, backend)
    await page.goto(path)

    await expect(page.locator('h1').first()).toBeVisible()
    await expect(page.getByTestId('forbidden')).toHaveCount(0)
    await page.waitForLoadState('networkidle')
    expect(errors).toEqual([])
    // module bật thì mọi lời gọi API của màn hình phải 200 (không có 403/404 ngầm)
    expect(backend.calls.filter(([, s]) => s !== 200)).toEqual([])
  })
}
