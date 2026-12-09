import { expect, test } from '@playwright/test'

// Chỉ chạy khi E2E_MODE=live (site Frappe thật). Ở chế độ mock toàn bộ bị bỏ qua.
test.skip(process.env['E2E_MODE'] !== 'live', 'chỉ chạy với E2E_MODE=live')

test('khách chưa đăng nhập vào /vita/ bị chuyển về trang đăng nhập', async ({ page }) => {
  await page.goto('/vita/')
  await expect(page).toHaveURL(/\/login/)
  expect(page.url()).toContain('redirect-to')
})

// health là whitelisted allow_guest: khách chỉ nhận { status }, chi tiết (db, redis...) dành cho người đã đăng nhập.
for (const path of ['/api/method/vita_erp.vita_core.frappe_api.health', '/api/vita/health']) {
  test(`${path} trả 200 JSON với status ok hoặc degraded`, async ({ request }) => {
    const res = await request.get(path)
    expect(res.status()).toBe(200)
    const body = (await res.json()) as { status?: string; message?: { status?: string } }
    expect(['ok', 'degraded']).toContain(body.status ?? body.message?.status)
  })
}
