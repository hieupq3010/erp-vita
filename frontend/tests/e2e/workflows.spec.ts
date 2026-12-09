import { expect, test, type Page } from '@playwright/test'
import { api, apiOk, asUser, expectStatus, isoDate, M, mockHook, seed } from './helpers'

const act = (page: Page, id: string) => page.locator(`[data-action="${id}"]`)

async function createSalesQuotation(page: Page): Promise<string> {
  await page.goto('/vita/sales/new')
  await page.locator('[data-field="customer"]').fill('Bệnh viện Đa khoa A')
  const row = page.getByTestId('line-row').first()
  await row.locator('[data-col="item"]').fill('GANG-TAY')
  await row.locator('[data-col="qty"]').fill('100')
  await row.locator('[data-col="unit_price"]').fill('100000')
  await row.locator('[data-col="tax_rate"]').fill('10')
  await expect(page.locator('[data-total="total"]')).toHaveText('11.000.000 ₫')
  await page.getByTestId('save-btn').click()
  await expect(page).toHaveURL(/\/vita\/sales\/SQ-0001$/)
  return 'SQ-0001'
}

async function approveBothLevels(page: Page, path: string): Promise<void> {
  await asUser(page, 'manager@vita', path)
  await act(page, 'approve').click()
  await expect(page.getByTestId('approval-progress')).toContainText('CEO (T5)')
  await asUser(page, 'director@vita', path)
  await act(page, 'approve').click()
  await expectStatus(page, 'Đã duyệt')
}

test('1. tạo yêu cầu mua hàng >= ngưỡng, duyệt đủ cấp -> Đã duyệt (sẵn sàng lập PO)', async ({ page }) => {
  await seed(page, { path: '/vita/purchase/new' })
  await page.locator('[data-field="title"]').fill('Găng tay quý 1')
  await page.locator('[data-field="supplier"]').fill('Công ty Y tế Việt')
  const row = page.getByTestId('line-row').first()
  await row.locator('[data-col="item"]').fill('GANG-TAY')
  await row.locator('[data-col="qty"]').fill('10')
  await row.locator('[data-col="unit_price"]').fill('600000')
  await expect(page.locator('[data-total="total"]')).toHaveText('6.000.000 ₫')
  // ngưỡng lấy từ bootstrap (server), FE chỉ hiển thị
  await expect(page.getByTestId('create-note')).toContainText('5.000.000 ₫')
  await page.getByTestId('save-btn').click()
  await expect(page).toHaveURL(/\/vita\/purchase\/PR-0001$/)
  await expectStatus(page, 'Nháp')

  await act(page, 'submit').click()
  await expectStatus(page, 'Chờ duyệt')
  await expect(page.getByTestId('approval-progress')).toContainText('1/2')

  const path = '/vita/purchase/PR-0001'
  await asUser(page, 'manager@vita', path)
  await act(page, 'approve').click()
  await expect(page.getByTestId('approval-progress')).toContainText('Đang chờ CEO (T5)')
  await expect(page.getByTestId('t5-reminder')).toContainText('không tự duyệt')
  await asUser(page, 'director@vita', path)
  await act(page, 'approve').click()
  await expectStatus(page, 'Đã duyệt')
  await expect(page.getByTestId('action-note')).toContainText('PO')
})

test('1b. yêu cầu dưới ngưỡng được duyệt ngay khi gửi', async ({ page }) => {
  await seed(page)
  const r = await apiOk(page, 'demo@vita', `${M.P}create_request`, { title: 'Nhỏ', supplier: 'X', lines_json: JSON.stringify([{ item: 'CON-70', qty: '1', unit_price: '4999999.99' }]) })
  await apiOk(page, 'demo@vita', `${M.P}submit_request`, { name: r['name'] })
  await page.goto(`/vita/purchase/${String(r['name'])}`)
  await expectStatus(page, 'Đã duyệt')
})

test('2-3. đơn bán: xác nhận giữ chỗ RESERVED, huỷ -> RELEASED và tồn khả dụng hồi 100%', async ({ page }) => {
  await seed(page)
  await createSalesQuotation(page)
  await act(page, 'submit').click()
  await expectStatus(page, 'Chờ duyệt')
  const path = '/vita/sales/SQ-0001'
  await approveBothLevels(page, path)

  await asUser(page, 'demo@vita', path)
  await page.locator('[data-tab="stock"]').click()
  await expect(page.getByTestId('stock-GANG-TAY')).toHaveAttribute('data-available', '500')
  await act(page, 'confirm').click()
  await expectStatus(page, 'Đã xác nhận (đơn bán)')
  await page.locator('[data-tab="stock"]').click()
  await expect(page.getByTestId('reservation').locator('[data-status="RESERVED"]')).toBeVisible()
  await expect(page.getByTestId('stock-GANG-TAY')).toHaveAttribute('data-available', '400')

  await act(page, 'cancel').click()
  await expect(page.getByTestId('confirm-text')).toContainText('giải phóng')
  await page.getByTestId('confirm-yes').click()
  await expectStatus(page, 'Đã huỷ')
  await page.locator('[data-tab="stock"]').click()
  await expect(page.getByTestId('reservation').locator('[data-status="RELEASED"]')).toBeVisible()
  await expect(page.getByTestId('reservation').locator('[data-status="RESERVED"]')).toHaveCount(0)
  await expect(page.getByTestId('stock-GANG-TAY')).toHaveAttribute('data-available', '500')
  await expect(act(page, 'cancel')).toHaveCount(0)
})

test('4. hợp đồng: tạo, kích hoạt, sắp hết hạn, scheduler chuyển Expired', async ({ page }) => {
  await seed(page, { path: '/vita/contracts/new' })
  await page.locator('[data-field="title"]').fill('Hợp đồng cung ứng 2027')
  await page.locator('[data-field="party"]').fill('Công ty Dược B')
  await page.locator('[data-field="value"]').fill('120000000')
  await page.locator('[data-field="start_date"]').fill(isoDate(0))
  await page.locator('[data-field="end_date"]').fill(isoDate(-1))
  await page.getByTestId('save-btn').click()
  await expect(page.getByRole('alert').filter({ hasText: 'không được trước' })).toBeVisible()
  await page.locator('[data-field="end_date"]').fill(isoDate(2))
  await page.getByTestId('save-btn').click()
  await expect(page).toHaveURL(/\/vita\/contracts\/CT-0001$/)
  await expectStatus(page, 'Nháp')

  await act(page, 'activate').click()
  await expectStatus(page, 'Đang hiệu lực')
  await page.getByTestId('expiry-badge').first().waitFor()
  await expect(page.getByTestId('expiry-badge').first()).toContainText('Sắp hết hạn')

  await mockHook(page, 'advanceDays', 5)
  await mockHook(page, 'runScheduler')
  await page.goto('/vita/contracts')
  await expect(page.getByTestId('list-table').getByTestId('expiry-badge')).toHaveText('Đã hết hạn')
  await page.goto('/vita/contracts/CT-0001')
  await expectStatus(page, 'Đã hết hạn')
  await expect(act(page, 'terminate')).toHaveCount(0)
})

test('4b. chấm dứt hợp đồng đang hiệu lực cần xác nhận', async ({ page }) => {
  await seed(page)
  await apiOk(page, 'demo@vita', `${M.C}create_contract`, { title: 'HĐ', party: 'P', value: '1000', start_date: isoDate(0), end_date: null })
  await apiOk(page, 'demo@vita', `${M.C}activate_contract`, { name: 'CT-0001' })
  await page.goto('/vita/contracts/CT-0001')
  await expect(page.getByTestId('expiry-badge').first()).toHaveText('Không thời hạn')
  await act(page, 'terminate').click()
  await page.getByTestId('confirm-yes').click()
  await expectStatus(page, 'Đã chấm dứt')
})

test('3b. không đủ tồn thì xác nhận đơn bị chặn; giá dưới giá vốn cần quyền override_price', async ({ page }) => {
  await seed(page)
  const q = await apiOk(page, 'demo@vita', `${M.S}create_quotation`, { customer: 'K', lines: JSON.stringify([{ item: 'CON-70', qty: '101', unit_price: '150000', tax_rate: '0' }]), tax_inclusive: 0 })
  await apiOk(page, 'demo@vita', `${M.S}submit_quotation`, { name: q['name'] })
  await apiOk(page, 'manager@vita', `${M.A}approve`, { name: 'AR-0001' })
  await apiOk(page, 'director@vita', `${M.A}approve`, { name: 'AR-0001' })
  await page.goto('/vita/sales/SQ-0001')
  await act(page, 'confirm').click()
  await expect(page.getByTestId('action-error')).toContainText('ERR_INSUFFICIENT_STOCK')
  const r = await api(page, 'staff@vita', `${M.S}create_quotation`, { customer: 'K', lines: JSON.stringify([{ item: 'CON-70', qty: '1', unit_price: '1' }]) })
  expect(r).toMatchObject({ ok: false, code: 'ERR_QUOTATION' })
})
