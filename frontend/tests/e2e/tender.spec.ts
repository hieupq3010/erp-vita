import { expect, test, type Page } from '@playwright/test'
import { api, asUser, isoDate, M, seed } from './helpers'

const code = (page: Page) => page.getByTestId('forbidden-code')
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

async function fefo(page: Page, qty: string, opts: { full?: boolean } = {}): Promise<void> {
  await page.locator('[data-field="item"]').fill('GANG-TAY')
  await page.locator('[data-field="qty"]').fill(qty)
  await page.locator('[data-field="delivery_date"]').fill(isoDate(30))
  const full = page.locator('[data-field="full"]')
  if (opts.full === false) await full.uncheck()
  await page.getByTestId('fefo-simulate').click()
}

test('hợp đồng thầu: danh sách, chi tiết có 4 tab; AI tắt thì không có nút Đọc PDF', async ({ page }) => {
  await seed(page, { path: '/vita/tender/contracts' })
  await expect(page.getByTestId('contracts-list')).toBeVisible()
  await expect(page.locator('table.btable tbody tr')).toHaveCount(2)
  await page.locator('table.btable tbody tr').filter({ hasText: 'khẩu trang' }).click()
  await expect(page.getByTestId('contract-detail')).toBeVisible()
  await expect(page.getByTestId('badge-standard')).toBeVisible()
  await expect(page.getByTestId('badge-sla')).toBeVisible()
  await expect(page.getByRole('tab')).toHaveCount(4)
  await page.getByRole('tab', { name: 'Đơn gọi hàng' }).click()
  await expect(page.getByRole('tabpanel')).toContainText('TCO-0001')
  await expect(page.getByTestId('ai-read-pdf')).toHaveCount(0)
})

test('đơn gọi hàng: tạo qua form kiểm quota 409, mở chi tiết, giữ chỗ FEFO, huỷ trả hạn mức', async ({ page }) => {
  await seed(page, { path: '/vita/tender/call-offs/new' })
  await page.locator('[data-field="tender"]').selectOption('TND-0002')
  await page.locator('[data-field="qty"]').fill('200')
  await page.locator('[data-field="delivery_date"]').fill(isoDate(10))
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('server-error')).toBeVisible()
  expect(await api(page, 'demo@vita', `${M.TND}create_call_off`, { tender: 'TND-0002', qty: '200', delivery_date: isoDate(10) })).toMatchObject({ ok: false, code: 'ERR_TENDER_QUOTA_EXCEEDED' })

  await page.locator('[data-field="qty"]').fill('150')
  await page.getByTestId('simulate-btn').click()
  await expect(page.getByTestId('simulate-result')).toContainText('Tối đa được gọi: 262.5')
  await page.getByTestId('save-btn').click()
  await expect(page.getByTestId('call-off-view')).toBeVisible()
  await expect(page.getByTestId('allocation-grid')).toBeVisible()
  await expect(page.getByTestId('confirm-allocation')).toBeEnabled()

  await page.getByTestId('confirm-allocation').click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Xác nhận giữ chỗ' }).click()
  await expect(page.getByTestId('confirm-allocation')).toBeDisabled()

  await page.goto('/vita/tender/call-offs/TCO-0002')
  await page.getByTestId('cancel-call-off').click()
  await page.getByRole('alertdialog').getByRole('button').last().click()
  await expect(page.getByTestId('cancel-call-off')).toHaveCount(0)
  expect(await api(page, 'demo@vita', `${M.TND}simulate_call_off`, { tender: 'TND-0002', qty: '150' })).toMatchObject({ ok: true })
})

test('đơn gọi hàng: kiểm tra ở client và RBAC (chỉ đọc không tạo được, không huỷ được)', async ({ page }) => {
  await seed(page, { path: '/vita/tender/call-offs/new' })
  await page.getByTestId('save-btn').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await asUser(page, 'viewer@vita', '/vita/tender/call-offs')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('create-btn')).toHaveCount(0)
  await page.getByTestId('list-row').locator('a').first().click()
  await expect(page.locator('[data-action]')).toHaveCount(0)
  await page.goto('/vita/tender/call-offs/new')
  await expect(code(page)).toHaveText('ERR_PERMISSION_DENIED')
  expect(await api(page, 'viewer@vita', `${M.TND}create_call_off`, { tender: 'TND-0001', qty: '1', delivery_date: isoDate(5) })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
})

test('FEFO: lô hết hạn sớm trước, lô thiếu CQ hoặc hết hạn bị loại kèm lý do, phần thiếu thành đề nghị mua', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await fefo(page, '400')
  await expect(page.getByTestId('fefo-reserved')).toHaveText('300')
  await expect(page.getByTestId('fefo-shortage')).toHaveText('100')
  await expect(page.getByTestId('fefo-mr')).toHaveText('100')
  await expect(page.getByTestId('fefo-alloc-row')).toHaveCount(1)
  await expect(page.getByTestId('fefo-alloc-row')).toContainText('LOT-GT-01')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-02' })).toContainText('Thiếu CQ đã xác minh')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-03' })).toContainText('Hết hạn trước ngày giao')
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-CO-01' })).toHaveCount(0)
})

test('FEFO: bỏ yêu cầu hồ sơ đầy đủ thì lô chờ CQ được dùng, đủ hàng thì không còn đề nghị mua', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await fefo(page, '400', { full: false })
  await expect(page.getByTestId('fefo-shortage')).toHaveText('0')
  await expect(page.getByTestId('fefo-mr')).toHaveText('0')
  await expect(page.getByTestId('fefo-alloc-row')).toHaveCount(2)
  await expect(page.getByTestId('fefo-alloc-row').first()).toContainText('LOT-GT-02')
  // mô phỏng không ghi dữ liệu
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-empty')).toBeVisible()
})

test('FEFO: yêu cầu hạn dùng tối thiểu loại lô cận date; giữ chỗ thật ghi giữ chỗ tồn', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.locator('[data-field="min_months"]').fill('6')
  await fefo(page, '100', { full: false })
  await expect(page.getByTestId('fefo-rejected-row').filter({ hasText: 'LOT-GT-02' })).toContainText('Hạn dùng còn ít hơn')
  await expect(page.getByTestId('fefo-alloc-row')).toContainText('LOT-GT-01')
  await page.getByTestId('fefo-reserve').click()
  await expect(page.getByTestId('fefo-result')).toContainText('Đã giữ chỗ')
  await page.goto('/vita/inventory')
  await expect(page.getByTestId('list-row')).toHaveCount(1)
  await expect(page.getByTestId('list-row')).toContainText('LOT-GT-01')
})

test('FEFO: kiểm tra đầu vào và RBAC (chỉ đọc mô phỏng được nhưng không giữ chỗ thật)', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.getByTestId('fefo-simulate').click()
  await expect(page.getByRole('alert').first()).toBeVisible()
  await page.locator('[data-field="min_ratio"]').fill('150')
  await page.getByTestId('fefo-simulate').click()
  await expect(page.getByRole('alert').filter({ hasText: '0 đến 100' })).toBeVisible()

  await asUser(page, 'viewer@vita', '/vita/tender/fefo')
  await expect(page.getByTestId('fefo-simulate')).toBeVisible()
  await expect(page.getByTestId('fefo-reserve')).toHaveCount(0)
})

const board = (page: Page) => page.getByTestId('kanban')

test('gom MOQ: bảng kanban dùng BaseKanbanBoard, thẻ có thanh tiến độ 4 đoạn và đếm ngược', async ({ page }) => {
  await seed(page, { path: '/vita/tender/moq-pooling' })
  await expect(board(page)).toBeVisible()
  await expect(page.getByTestId('kanban-card')).toHaveCount(2)
  await expect(page.getByTestId('kanban-card').first().getByTestId('seg-bar')).toBeVisible()
  await expect(page.getByTestId('pool-countdown').first()).toBeVisible()
  await page.getByTestId('kanban-card').filter({ hasText: 'Mua chung' }).click()
  await expect(page.getByTestId('pool-detail')).toBeVisible()
  await expect(page.getByTestId('copurchase-ledger')).toBeVisible()
  await expect(page.getByTestId('lock-and-po')).toBeDisabled()
  await expect(page.getByTestId('lock-reason')).toBeVisible()
})

test('gom MOQ: khoá rổ chỉ khi đủ điều kiện, sinh PO tổng, khoá xong không khoá lại được', async ({ page }) => {
  await seed(page, { path: '/vita/tender/moq-pooling' })
  await api(page, 'demo@vita', `${M.TOWER}save_pool_lines`, {
    pool: 'POOL-0002',
    lines: JSON.stringify([{ participant: 'Đối tác X', participant_type: 'EXTERNAL_PARTNER', commitment_status: 'CONFIRMED', item: 'GANG-TAY', qty: '1000', fob_value: '500000000', weight_kg: '10', volume_cbm: '1' }]),
  })
  await page.goto('/vita/tender/moq-pooling/POOL-0002')
  await expect(page.getByTestId('lock-and-po')).toBeEnabled()
  await page.getByTestId('lock-and-po').click()
  await page.getByRole('alertdialog').getByRole('button').last().click()
  await expect(page.getByTestId('lock-and-po')).toBeDisabled()
  expect(await api(page, 'demo@vita', `${M.HUB}lock_and_create_po`, { pool: 'POOL-0001' })).toMatchObject({ ok: false, code: 'ERR_POOL_STATE' })
})

test('gom MOQ: thiếu quyền lock_unlock bị từ chối ở server và nút khoá bị vô hiệu', async ({ page }) => {
  await seed(page, { path: '/vita/tender/moq-pooling' })
  expect(await api(page, 'manager@vita', `${M.HUB}lock_and_create_po`, { pool: 'POOL-0001' })).toMatchObject({ ok: false, code: 'ERR_PERMISSION_DENIED' })
  await asUser(page, 'manager@vita', '/vita/tender/moq-pooling/POOL-0002')
  await expect(page.getByTestId('pool-detail')).toBeVisible()
  await expect(page.getByTestId('lock-and-po')).toBeDisabled()
})

test('tháp điều khiển và bổ sung hàng: KPI, hàng đợi, hai tab; AI tắt thì không có panel Copilot', async ({ page }) => {
  await seed(page, { path: '/vita/tender/dashboard' })
  await expect(page.getByTestId('tender-dashboard')).toBeVisible()
  for (const id of ['kpi-contract', 'kpi-calloffs', 'kpi-pools', 'kpi-lots']) await expect(page.getByTestId(id)).toBeVisible()
  await expect(page.getByTestId('action-queue')).toBeVisible()
  await expect(page.getByTestId('copilot-toggle')).toHaveCount(0)
  await expect(page.getByTestId('copilot-panel')).toHaveCount(0)
  await page.getByTestId('action-queue').locator('[data-action="CONFIRM_ALLOCATION"]').first().click()
  await expect(page.getByTestId('action-queue').locator('[data-action="CONFIRM_ALLOCATION"]')).toHaveCount(0)
  await page.goto('/vita/tender/replenishment')
  await expect(page.getByTestId('replenishment')).toBeVisible()
  await expect(page.getByTestId('demand-empty')).toBeVisible()
  await page.getByRole('tab', { name: 'Cấu hình Min/Max và Lead time' }).click()
  await expect(page.getByRole('tab', { name: 'Cấu hình Min/Max và Lead time' })).toHaveAttribute('aria-selected', 'true')
})

test('thầu: tắt module chặn mọi route và API; kéo theo khi kho tắt', async ({ page }) => {
  await seed(page, { modules: { mod_inventory: true, mod_tender_moq: false }, path: '/vita/' })
  await expect(page.locator('[data-nav="tender"]')).toHaveCount(0)
  for (const path of ['/vita/tender/dashboard', '/vita/tender/contracts', '/vita/tender/call-offs', '/vita/tender/fefo', '/vita/tender/replenishment', '/vita/tender/moq-pooling', '/vita/tender/moq-pooling/POOL-0001']) {
    await page.goto(path)
    await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
  }
  expect(await api(page, 'demo@vita', `${M.TND}simulate_call_off`, { tender: 'TND-0001', qty: '1' })).toMatchObject({ ok: false, code: 'ERR_MODULE_DISABLED' })
  await seed(page, { modules: { mod_inventory: false, mod_tender_moq: true }, path: '/vita/tender/dashboard' })
  await expect(code(page)).toHaveText('ERR_MODULE_DISABLED')
})

test('thầu responsive: 390 không tràn ngang trên các màn chính', async ({ page }) => {
  await seed(page, { path: '/vita/tender/fefo' })
  await page.setViewportSize({ width: 390, height: 844 })
  await fefo(page, '400')
  await expect(page.getByTestId('fefo-result')).toBeVisible()
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  for (const [path, id] of [
    ['/vita/tender/dashboard', 'tender-dashboard'],
    ['/vita/tender/contracts', 'contracts-list'],
    ['/vita/tender/call-offs/TCO-0001', 'call-off-view'],
    ['/vita/tender/replenishment', 'replenishment'],
    ['/vita/tender/moq-pooling', 'moq-board'],
    ['/vita/tender/moq-pooling/POOL-0002', 'pool-detail'],
  ] as const) {
    await page.goto(path)
    await expect(page.getByTestId(id)).toBeVisible()
    expect(await overflow(page), path).toBeLessThanOrEqual(0)
  }
})
