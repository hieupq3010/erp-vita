import { expect, test, type Page } from '@playwright/test'
import { installBackend, ParityBackend, SCREENS } from './parity_mock'
import { PARITY_KEYS } from '../../src/modules/settings/parity_settings'

const SETTINGS = '/vita/settings/parity'
const toggle = (page: Page, m: string) => page.getByTestId(`parity-toggle-${m}`)

async function open(page: Page, backend = new ParityBackend()): Promise<ParityBackend> {
  await installBackend(page, backend)
  await page.goto(SETTINGS)
  await expect(page.getByTestId('parity-settings')).toBeVisible()
  await expect(toggle(page, 'mod_crm')).toBeVisible()
  return backend
}

/** Gọi API module như FE (POST /api/method/...), trả status + mã lỗi. */
async function callApi(page: Page, module: string): Promise<{ status: number; text: string }> {
  const fn = module.replace('mod_', '')
  return page.evaluate(async (m) => {
    const res = await fetch(`/api/method/vita_erp.modules.${m}.api.probe.ping`, { method: 'POST', body: '{}' })
    return { status: res.status, text: await res.text() }
  }, fn)
}

test('panel: 12 module trong 4 nhóm, mặc định tắt hết', async ({ page }) => {
  await open(page)
  for (const g of ['Kinh doanh & Kênh bán', 'Tài chính & Hóa đơn', 'Vận hành Kho & Thầu', 'Nhân sự, Cộng tác & AI']) {
    await expect(page.getByTestId(`parity-group-${g}`)).toBeVisible()
  }
  for (const m of PARITY_KEYS) {
    await expect(toggle(page, m)).toHaveAttribute('aria-checked', 'false')
    await expect(page.getByTestId(`parity-state-${m}`)).toHaveText('Tắt')
  }
  await expect(page.locator('[data-nav]:not([data-nav="settings-parity"])')).toHaveCount(0)
})

for (const module of PARITY_KEYS) {
  const routes = SCREENS.filter(([m]) => m === module).map(([, p]) => p)
  test(`bật/tắt ${module}: menu + route + API ẩn/hiện tức thì`, async ({ page }) => {
    await open(page)
    const first = routes[0] ?? ''
    const navLink = page.locator(`a[href="${first}"]`)

    // tắt: menu ẩn, API 403
    await expect(navLink).toHaveCount(0)
    const off = await callApi(page, module)
    expect(off.status).toBe(403)
    expect(off.text).toContain('ERR_MODULE_DISABLED')

    // bật: menu hiện ngay (không reload), API 200
    await toggle(page, module).click()
    await expect(toggle(page, module)).toHaveAttribute('aria-checked', 'true')
    await expect(navLink).toBeVisible()
    expect((await callApi(page, module)).status).toBe(200)
    await navLink.click()
    await expect(page).toHaveURL(new RegExp(`${first}$`))
    await expect(page.getByTestId('forbidden')).toHaveCount(0)

    // tắt lại: menu ẩn ngay, vào thẳng route bị chặn, API 403
    await page.locator('a[data-nav="settings-parity"]').click()
    await toggle(page, module).click()
    await expect(toggle(page, module)).toHaveAttribute('aria-checked', 'false')
    await expect(navLink).toHaveCount(0)
    for (const r of routes) {
      await page.goto(r)
      await expect(page.getByTestId('forbidden-code')).toHaveText('ERR_MODULE_DISABLED')
    }
    const again = await callApi(page, module)
    expect(again.status).toBe(403)
    expect(again.text).toContain('ERR_MODULE_DISABLED')
  })
}

test('phụ thuộc: bật treasury khi mod_accounting tắt -> cảnh báo, bật kèm phụ thuộc', async ({ page }) => {
  const backend = new ParityBackend()
  backend.core['mod_accounting'] = false
  await open(page, backend)

  await toggle(page, 'mod_treasury').click()
  await expect(page.getByTestId('parity-dep-warning')).toBeVisible()
  await expect(page.getByTestId('parity-dep-list')).toContainText('mod_accounting')
  expect(backend.requested['mod_treasury']).toBeUndefined() // chưa gọi server
  await page.getByTestId('parity-dep-cancel').click()
  await expect(page.getByTestId('parity-dep-warning')).toHaveCount(0)
  await expect(toggle(page, 'mod_treasury')).toHaveAttribute('aria-checked', 'false')

  await toggle(page, 'mod_treasury').click()
  await page.getByTestId('parity-dep-confirm').click()
  await expect(toggle(page, 'mod_treasury')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('parity-state-mod_treasury')).toHaveText('Bật')
  await expect(page.locator('a[href="/vita/treasury"]')).toBeVisible()
  expect(backend.core['mod_accounting']).toBe(true)
})

test('phụ thuộc cứng: module đã bật bị ẩn khi dependency lõi tắt, hiện lại khi bật', async ({ page }) => {
  const backend = new ParityBackend()
  backend.requested['mod_einvoice'] = true
  await open(page, backend)
  await expect(page.locator('a[href="/vita/einvoice"]')).toBeVisible()

  backend.core['mod_accounting'] = false
  await page.reload()
  await expect(page.getByTestId('parity-hidden-mod_einvoice')).toBeVisible()
  await expect(page.getByTestId('parity-state-mod_einvoice')).toHaveText('Tắt')
  await expect(page.locator('a[href="/vita/einvoice"]')).toHaveCount(0)
  await page.goto('/vita/einvoice')
  await expect(page.getByTestId('forbidden-code')).toHaveText('ERR_MODULE_DISABLED')
  expect((await callApi(page, 'mod_einvoice')).status).toBe(403)

  backend.core['mod_accounting'] = true
  await page.goto('/vita/einvoice')
  await expect(page.getByTestId('forbidden')).toHaveCount(0)
})

test('sub-feature của omnichannel: chỉ hiện khi module bật và lưu theo từng cờ', async ({ page }) => {
  const backend = await open(page)
  await expect(page.getByTestId('parity-subs-mod_omnichannel')).toHaveCount(0)
  await toggle(page, 'mod_omnichannel').click()
  for (const f of ['zalo', 'facebook', 'fb_ads', 'webchat', 'telephony']) {
    await expect(page.getByTestId(`parity-sub-mod_omnichannel-${f}`)).not.toBeChecked()
  }
  await page.getByTestId('parity-sub-mod_omnichannel-zalo').check()
  await expect(page.getByTestId('parity-sub-mod_omnichannel-zalo')).toBeChecked()
  expect(backend.subs['mod_omnichannel']).toEqual({ zalo: true })
  await page.getByTestId('parity-sub-mod_omnichannel-zalo').uncheck()
  expect(backend.subs['mod_omnichannel']).toEqual({ zalo: false })
})
