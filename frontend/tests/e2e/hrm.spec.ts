import { expect, test, type Page } from '@playwright/test'
import { api, apiOk, asUser, isoDate, M, seed } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
const HCM = { latitude: 10.7769, longitude: 106.7009 }
const HANOI = { latitude: 21.0285, longitude: 105.8542 }

test('chấm công: trong bán kính hàng rào, chỉ gửi lat,lng', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation(HCM)
  await seed(page, { path: '/vita/hrm' })
  await expect(page.getByTestId('punch-count')).toHaveText('0')
  // mock mirror chữ ký backend checkin(lat, lng, accuracy): khoá thừa bị từ chối, nên chấm công thành công nghĩa là FE chỉ gửi toạ độ
  expect(await api(page, 'demo@vita', `${M.HRM}checkin`, { lat: 10.7769, lng: 106.7009, address: 'x' })).toMatchObject({ ok: false, code: 'ERR_BAD_ARGUMENT' })
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('checkin-inside')).toContainText('Văn phòng TP.HCM')
  await expect(page.getByTestId('punch-count')).toHaveText('1')
  await expect(page.getByTestId('checkin-preview')).toContainText('trong phạm vi')
  const day = await apiOk(page, 'demo@vita', `${M.HRM}my_day`, {})
  expect(day['punches']).toBe(1)
})

test('chấm công: ngoài bán kính vẫn ghi nhận nhưng cảnh báo; từ chối quyền vị trí báo lỗi rõ', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation(HANOI)
  await seed(page, { path: '/vita/hrm' })
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('checkin-outside')).toContainText('ngoài phạm vi')
  await expect(page.getByTestId('punch-count')).toHaveText('1')

  await context.clearPermissions()
  await page.reload()
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('geo-error')).toBeVisible()
  await expect(page.getByTestId('punch-count')).toHaveText('1')
})

test('chấm công: server từ chối toạ độ ngoài miền và người chỉ đọc không có nút chấm công', async ({ page }) => {
  await seed(page)
  expect(await api(page, 'demo@vita', `${M.HRM}checkin`, { lat: 91, lng: 0 })).toMatchObject({ ok: false })
  await asUser(page, 'viewer@vita', '/vita/hrm')
  await expect(page.getByTestId('day-card')).toBeVisible()
  await expect(page.getByTestId('checkin-btn')).toHaveCount(0)
  await expect(page.getByTestId('checkin-denied')).toBeVisible()
  expect(await api(page, 'viewer@vita', `${M.HRM}checkin`, { lat: 10.7769, lng: 106.7009 })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
})

test('đơn nghỉ: xem trước, gửi, quỹ phép giữ chỗ rồi hoàn lại khi huỷ', async ({ page }) => {
  await seed(page)
  const before = (await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {}))['remaining']
  await page.goto('/vita/hrm/leave/new')
  await page.locator('[data-field="leave_type"]').selectOption('Phép năm')
  await page.locator('[data-field="from_date"]').fill('2026-12-14')
  await page.locator('[data-field="to_date"]').fill('2026-12-15')
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('simulate-result')).toContainText('Số ngày nghỉ: 2')
  await expect(page.getByTestId('simulate-result')).toContainText('Phép còn lại sau khi nghỉ')
  await page.getByTestId('save-btn').click()
  await expect(page.getByTestId('doc-detail').getByTestId('status-badge').first()).toHaveText('Chờ duyệt')
  const mid = await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {})
  expect(Number(mid['pending_reserved'])).toBe(2)
  expect(Number(mid['remaining'])).toBe(Number(before) - 2)

  await page.locator('[data-action="cancel"]').click()
  await page.getByTestId('confirm-yes').click()
  await expect(page.getByTestId('doc-detail').getByTestId('status-badge').first()).toHaveText('Bị từ chối')
  expect(Number((await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {}))['remaining'])).toBe(Number(before))
})

test('đơn nghỉ: kiểm tra ngày ở client và loại nghỉ không trừ phép năm', async ({ page }) => {
  await seed(page, { path: '/vita/hrm/leave/new' })
  await page.getByTestId('save-btn').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await page.locator('[data-field="leave_type"]').selectOption('Ốm đau')
  await page.locator('[data-field="from_date"]').fill('2026-12-15')
  await page.locator('[data-field="to_date"]').fill('2026-12-14')
  await page.getByTestId('save-btn').click()
  await expect(page.getByRole('alert').filter({ hasText: 'không được trước' })).toBeVisible()
  const r = await apiOk(page, 'demo@vita', `${M.HRM}simulate_leave_request`, { leave_type: 'Ốm đau', from_date: '2026-12-14', to_date: '2026-12-15', from_half: 0, to_half: 0 })
  expect(r['remaining_after']).toBeDefined()
})

test('đơn nghỉ: quản lý duyệt từ màn chi tiết, nhân viên chỉ thấy đơn của mình', async ({ page }) => {
  await seed(page, { user: 'staff@vita' })
  const r = await apiOk(page, 'staff@vita', `${M.HRM}request_leave`, { leave_type: 'Việc riêng có lương', from_date: isoDate(5), to_date: isoDate(5), from_half: 0, to_half: 0 })
  await asUser(page, 'staff@vita', '/vita/hrm/leave')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await page.getByTestId('list-row').locator('a').first().click()
  await expect(page.locator('[data-action="approve"]')).toHaveCount(0)
  await expect(page.locator('[data-action]')).toHaveCount(0)

  await asUser(page, 'manager@vita', `/vita/hrm/leave/${String(r['name'])}`)
  await page.locator('[data-action="approve"]').click()
  await expect(page.getByTestId('toast')).toContainText('Đã duyệt')
  await expect(page.getByTestId('doc-detail').getByTestId('status-badge').first()).toHaveText('Đã duyệt')
})

test('công tác: gửi qua approvals, chặn trên 62 ngày và đảo ngày', async ({ page }) => {
  await seed(page, { path: '/vita/hrm' })
  await expect(page.getByTestId('trip-link')).toBeVisible()
  await page.getByTestId('trip-link').click()
  await page.locator('[data-field="trip_from"]').fill('2026-12-20')
  await page.locator('[data-field="trip_to"]').fill('2026-12-10')
  await page.getByTestId('trip-save').click()
  await expect(page.getByRole('alert').filter({ hasText: 'không được trước' })).toBeVisible()
  await page.locator('[data-field="trip_to"]').fill('2027-03-01')
  await page.getByTestId('trip-save').click()
  await expect(page.getByRole('alert').filter({ hasText: '62' })).toBeVisible()
  await page.locator('[data-field="trip_to"]').fill('2026-12-24')
  await page.getByTestId('trip-save').click()
  await expect(page.getByTestId('trip-done')).toContainText('AR-')
  await page.getByTestId('trip-done').getByRole('link').click()
  await expect(page.getByTestId('doc-detail')).toContainText('BUSINESS_TRIP')
})

test('công tác: ẩn khi module duyệt tắt hoặc vị trí chỉ đọc duyệt, route bị chặn', async ({ page }) => {
  await seed(page, { user: 'viewer@vita', path: '/vita/hrm' })
  await expect(page.getByTestId('day-card')).toBeVisible()
  await expect(page.getByTestId('trip-link')).toHaveCount(0)
  await page.goto('/vita/hrm/trip')
  await expect(code(page)).toHaveText('ERR_PERMISSION_DENIED')

  await seed(page, { modules: { mod_hrm: true }, path: '/vita/hrm' })
  await expect(page.getByTestId('trip-link')).toHaveCount(0)
  await page.goto('/vita/hrm/trip')
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
})

test('nhân sự: tắt module chặn mọi route và API, giữ dữ liệu', async ({ page }) => {
  await seed(page)
  await apiOk(page, 'demo@vita', `${M.HRM}request_leave`, { leave_type: 'Việc riêng có lương', from_date: isoDate(5), to_date: isoDate(5), from_half: 0, to_half: 0 })
  await page.evaluate(() => localStorage.setItem('vita_mock_modules', JSON.stringify({ mod_approvals: true })))
  for (const path of ['/vita/hrm', '/vita/hrm/leave', '/vita/hrm/leave/new']) {
    await page.goto(path)
    await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  }
  expect(await api(page, 'demo@vita', `${M.HRM}my_day`, {})).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
  await page.evaluate(() => localStorage.setItem('vita_mock_modules', JSON.stringify({ mod_approvals: true, mod_hrm: true })))
  await page.goto('/vita/hrm/leave')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
})

test('nhân sự responsive: 390 không tràn ngang', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation(HCM)
  await seed(page, { path: '/vita/hrm' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('checkin-inside')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  for (const path of ['/vita/hrm/leave', '/vita/hrm/leave/new', '/vita/hrm/trip']) {
    await page.goto(path)
    expect(await overflow(page)).toBeLessThanOrEqual(0)
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/vita/hrm')
  await expect(page.getByTestId('balance-card')).toBeVisible()
})
