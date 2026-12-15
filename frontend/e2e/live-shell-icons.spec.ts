// Kiểm tra live (dev-live thật): App Shell + Tổng quan. Mọi `.nav-item` (rail, sidebar phân hệ, popover ứng dụng, thanh dưới)
// và mọi ô ứng dụng `.hm-tile` phải có icon SVG; không tràn ngang ở 1440/768/390.
//   cd frontend && BASE=http://127.0.0.1:5210 npx playwright test -c playwright.live.config.ts
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env['BASE'] ?? 'http://127.0.0.1:5210'
const users = (JSON.parse(readFileSync(resolve(process.env['VITA_DEV_LIVE_DIR'] ?? resolve(process.cwd(), '../.local'), 'dev_users.json'), 'utf8')) as { users: { user: string; password: string }[] }).users
const ADMIN = 'Administrator'

async function missingIcons(page: Page): Promise<{ total: number; missing: string[] }> {
  return page.evaluate(() => {
    const els = [...document.querySelectorAll<HTMLElement>('.nav-item, .hm-tile')]
    const missing = els.filter((e) => e.querySelector('svg') === null).map((e) => e.getAttribute('data-nav') ?? e.getAttribute('data-app') ?? (e.textContent ?? '').trim().slice(0, 30))
    return { total: els.length, missing }
  })
}

test('live: mọi mục rail, ô ứng dụng, sidebar phân hệ, popover ứng dụng đều có icon SVG; rail 64px; không tràn ngang', async ({ browser }) => {
  const ctx = await browser.newContext({ baseURL: BASE, viewport: { width: 1440, height: 900 } })
  const login = await ctx.request.post(`${BASE}/api/method/login`, { form: { usr: ADMIN, pwd: users.find((u) => u.user === ADMIN)?.password ?? '' } })
  expect(login.ok()).toBe(true)
  const page = await ctx.newPage()
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))

  await page.goto('/vita/home')
  await expect(page.getByTestId('home-apps')).toBeVisible()
  const tiles = await page.locator('.hm-tile').count()
  expect(tiles).toBeGreaterThan(5)
  const rail = await page.getByTestId('rail').boundingBox()
  expect(rail?.width).toBe(64)
  const home = await missingIcons(page)
  expect(home.missing, `thiếu icon ở Tổng quan (${home.total} phần tử)`).toEqual([])

  // popover lưới ứng dụng
  await page.getByTestId('app-switcher-btn').click()
  const pop = page.getByRole('dialog', { name: 'Chuyển ứng dụng' })
  await expect(pop).toBeVisible()
  expect(await pop.locator('a.nav-item').count()).toBeGreaterThan(5)
  expect((await missingIcons(page)).missing).toEqual([])
  await page.keyboard.press('Escape')

  // sidebar phân hệ của từng ứng dụng trên rail
  const hrefs = await page.locator('.brail-list a[data-nav]').evaluateAll((as) => as.map((a) => a.getAttribute('href') ?? ''))
  expect(hrefs.length).toBeGreaterThan(5)
  let sideItems = 0
  for (const href of hrefs) {
    await page.goto(href)
    await expect(page.getByTestId('shell')).toBeVisible()
    if (href !== '/vita/home') await expect(page.locator('.bside-link').first()).toBeVisible()
    const r = await missingIcons(page)
    expect(r.missing, `thiếu icon tại ${href}`).toEqual([])
    sideItems += await page.locator('.bside-link').count()
  }
  expect(sideItems).toBeGreaterThan(20)

  for (const [w, h] of [[1440, 900], [768, 1024], [390, 844]] as const) {
    await page.setViewportSize({ width: w, height: h })
    for (const path of ['/vita/home', '/vita/hrm/timesheet']) {
      await page.goto(path)
      await expect(page.getByTestId('shell')).toBeVisible()
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(over, `${path} tràn ngang ở ${w}`).toBeLessThanOrEqual(0)
    }
  }
  expect(errors).toEqual([])
  await ctx.close()
})
