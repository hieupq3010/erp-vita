import { expect, test, type Page } from '@playwright/test'
import { api, apiOk, asUser, isoDate, M, seed, workdayAfter } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
const HCM = { latitude: 10.7769, longitude: 106.7009 }
const HANOI = { latitude: 21.0285, longitude: 105.8542 }

test('chấm công: trong bán kính hàng rào, chỉ gửi lat,lng', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation(HCM)
  await seed(page, { path: '/vita/hrm/my-day' })
  await expect(page.getByTestId('punch-count')).toHaveText('0')
  // mock mirror chữ ký backend checkin(lat, lng, accuracy): khoá thừa bị từ chối, nên chấm công thành công nghĩa là FE chỉ gửi toạ độ
  expect(await api(page, 'demo@vita', `${M.HRM}checkin`, { lat: 10.7769, lng: 106.7009, address: 'x' })).toMatchObject({ ok: false, code: 'ERR_BAD_ARGUMENT' })
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('checkin-inside')).toContainText('Văn phòng TP.HCM')
  await expect(page.getByTestId('punch-count')).toHaveText('1')
  await expect(page.getByTestId('checkin-result')).toContainText('Kiểm tra nhanh trên máy: trong phạm vi')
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

const leaveRow = (page: Page) => page.locator('tbody tr')
const drawer = (page: Page) => page.getByRole('dialog')

test('đơn nghỉ: xem trước, gửi, quỹ phép giữ chỗ rồi hoàn lại khi huỷ', async ({ page }) => {
  await seed(page)
  const before = (await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {}))['remaining']
  await page.goto('/vita/hrm/leave?new=1')
  await page.locator('#lv-type').selectOption('Phép năm')
  await page.locator('#lv-from').fill('2026-12-14')
  await page.locator('#lv-to').fill('2026-12-15')
  await page.getByRole('button', { name: 'Tính thử' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Số ngày nghỉ: 2' })).toContainText('Phép còn lại sau khi nghỉ')
  await page.getByRole('button', { name: 'Gửi đơn nghỉ' }).click()
  await expect(page.locator('.btoast')).toContainText('Đã gửi đơn nghỉ')
  await expect(leaveRow(page)).toHaveCount(1)
  await expect(leaveRow(page).first()).toContainText('Chờ duyệt')
  const mid = await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {})
  expect(Number(mid['pending_reserved'])).toBe(2)
  expect(Number(mid['remaining'])).toBe(Number(before) - 2)

  await leaveRow(page).first().click()
  await page.getByRole('button', { name: 'Huỷ đơn' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Huỷ đơn' }).click()
  await expect(page.locator('.btoast').filter({ hasText: 'hoàn phép' })).toBeVisible()
  await expect(leaveRow(page).first()).toContainText('Bị từ chối')
  expect(Number((await apiOk(page, 'demo@vita', `${M.HRM}my_balance`, {}))['remaining'])).toBe(Number(before))
})

test('đơn nghỉ: kiểm tra ngày ở client và loại nghỉ không trừ phép năm', async ({ page }) => {
  await seed(page, { path: '/vita/hrm/leave?new=1' })
  await page.getByRole('button', { name: 'Gửi đơn nghỉ' }).click()
  await expect(drawer(page).getByRole('alert').first()).toBeVisible()
  await page.locator('#lv-type').selectOption('Ốm đau')
  await page.locator('#lv-from').fill('2026-12-15')
  await page.locator('#lv-to').fill('2026-12-14')
  await page.getByRole('button', { name: 'Gửi đơn nghỉ' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'không được trước' })).toBeVisible()
  const r = await apiOk(page, 'demo@vita', `${M.HRM}simulate_leave_request`, { leave_type: 'Ốm đau', from_date: '2026-12-14', to_date: '2026-12-15', from_half: 0, to_half: 0 })
  expect(r['remaining_after']).toBeDefined()
})

test('đơn nghỉ: quản lý duyệt từ ngăn chi tiết, nhân viên chỉ thấy đơn của mình', async ({ page }) => {
  await seed(page, { user: 'staff@vita' })
  const r = await apiOk(page, 'staff@vita', `${M.HRM}request_leave`, { leave_type: 'Việc riêng có lương', from_date: workdayAfter(5), to_date: workdayAfter(5), from_half: 0, to_half: 0 })
  await asUser(page, 'staff@vita', '/vita/hrm/leave')
  await expect(leaveRow(page)).toHaveCount(1)
  await leaveRow(page).first().click()
  await expect(page.getByRole('button', { name: 'Duyệt đơn' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Huỷ đơn' })).toHaveCount(0)

  await asUser(page, 'manager@vita', '/vita/hrm/leave')
  await page.getByRole('button', { name: 'Theo phạm vi quyền' }).click()
  await leaveRow(page).filter({ hasText: String(r['name']) }).click()
  await page.getByRole('button', { name: 'Duyệt đơn' }).click()
  await expect(page.locator('.btoast')).toContainText('Đã duyệt')
  await expect(leaveRow(page).filter({ hasText: String(r['name']) })).toContainText('Đã duyệt')
})

test('công tác: gửi qua approvals, chặn trên 62 ngày và đảo ngày', async ({ page }) => {
  await seed(page, { path: '/vita/hrm/requests?new=1' })
  await page.locator('#tr-from').fill('2026-12-20')
  await page.locator('#tr-to').fill('2026-12-10')
  await page.getByRole('button', { name: 'Gửi yêu cầu công tác' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'không được trước' })).toBeVisible()
  await page.locator('#tr-to').fill('2027-03-01')
  await page.getByRole('button', { name: 'Gửi yêu cầu công tác' }).click()
  await expect(page.getByRole('alert').filter({ hasText: '62' })).toBeVisible()
  await page.locator('#tr-to').fill('2026-12-24')
  await page.getByRole('button', { name: 'Gửi yêu cầu công tác' }).click()
  await expect(page.locator('.btoast')).toContainText('AR-')
  await expect(page.locator('tbody tr').first()).toContainText('BUSINESS_TRIP')
})

test('công tác: ẩn khi module duyệt tắt hoặc vị trí chỉ đọc duyệt, API và route bị chặn', async ({ page }) => {
  await seed(page, { user: 'viewer@vita', path: '/vita/hrm/requests?new=1' })
  await expect(page.getByTestId('requests')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Gửi yêu cầu công tác' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Xin đi công tác' })).toHaveCount(0)
  expect(await api(page, 'viewer@vita', `${M.A}submit_business_trip`, { trip_from: isoDate(5), trip_to: isoDate(6) })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })

  // module duyệt tắt: không có nút tạo, danh sách rỗng (REST lọc 1=0), API gửi phiếu bị 403 ERR_MODULE_DISABLED
  await seed(page, { modules: { mod_hrm: true }, path: '/vita/hrm/requests?new=1' })
  await expect(page.getByTestId('requests')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Gửi yêu cầu công tác' })).toHaveCount(0)
  await expect(page.locator('tbody tr')).toHaveCount(0)
  expect(await api(page, 'demo@vita', `${M.A}submit_business_trip`, { trip_from: isoDate(5), trip_to: isoDate(6) })).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
  await page.goto('/vita/hrm/trip')
  await expect(page.getByRole('button', { name: 'Gửi yêu cầu công tác' })).toHaveCount(0)
})

test('nhân sự: tắt module chặn mọi route và API, giữ dữ liệu', async ({ page }) => {
  await seed(page)
  await apiOk(page, 'demo@vita', `${M.HRM}request_leave`, { leave_type: 'Việc riêng có lương', from_date: workdayAfter(5), to_date: workdayAfter(5), from_half: 0, to_half: 0 })
  await page.evaluate(() => localStorage.setItem('vita_mock_modules', JSON.stringify({ mod_approvals: true })))
  for (const path of ['/vita/hrm', '/vita/hrm/my-day', '/vita/hrm/leave', '/vita/hrm/leave?new=1', '/vita/hrm/requests']) {
    await page.goto(path)
    await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  }
  expect(await api(page, 'demo@vita', `${M.HRM}my_day`, {})).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
  await page.evaluate(() => localStorage.setItem('vita_mock_modules', JSON.stringify({ mod_approvals: true, mod_hrm: true })))
  await page.goto('/vita/hrm/leave')
  await expect(page.locator('tbody tr')).toHaveCount(1)
})

test('nhân sự responsive: 390 không tràn ngang', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation(HCM)
  await seed(page, { path: '/vita/hrm' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByTestId('checkin-btn').click()
  await expect(page.getByTestId('checkin-inside')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  for (const path of ['/vita/hrm/leave', '/vita/hrm/leave?new=1', '/vita/hrm/requests?new=1']) {
    await page.goto(path)
    expect(await overflow(page)).toBeLessThanOrEqual(0)
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/vita/hrm')
  await expect(page.getByTestId('balance-card')).toBeVisible()
})
