import { expect, test } from '@playwright/test'

// Chỉ chạy khi E2E_MODE=live (site Frappe thật). Ở chế độ mock toàn bộ bị bỏ qua.
test.skip(process.env['E2E_MODE'] !== 'live', 'chỉ chạy với E2E_MODE=live')

test('khách chưa đăng nhập vào /vita/ bị chuyển về trang đăng nhập', async ({ page }) => {
  await page.goto('/vita/')
  await expect(page).toHaveURL(/\/login/)
  expect(page.url()).toContain('redirect-to')
})

test('/api/vita/health trả 200 JSON với db true', async ({ request }) => {
  const res = await request.get('/api/vita/health')
  expect(res.status()).toBe(200)
  const body = (await res.json()) as { db?: boolean; message?: { db?: boolean } }
  expect(body.db ?? body.message?.db).toBe(true)
})
