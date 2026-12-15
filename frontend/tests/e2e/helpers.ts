import { expect, type Page } from '@playwright/test'

const ALL_MODULES = {
  mod_approvals: true,
  mod_purchase: true,
  mod_sales: true,
  mod_contracts: true,
  mod_inventory: true,
  mod_accounting: true,
  mod_retail: true,
  mod_hrm: true,
  mod_tender_moq: true,
}

const P = 'vita_erp.modules.purchase.api.endpoints.'
const S = 'vita_erp.modules.sales.api.sales_api.'
const A = 'vita_erp.modules.approvals.api.endpoints.'
export const M = {
  P,
  S,
  A,
  C: 'vita_erp.modules.contracts.api.endpoints.',
  INV: 'vita_erp.modules.inventory.api.reservation.',
  ACC: 'vita_erp.modules.accounting.api.invoice.',
  RET: 'vita_erp.modules.retail.api.retail_api.',
  HRM: 'vita_erp.modules.hrm.api.hrm.',
  TND: 'vita_erp.modules.tender_moq.api.tender_moq.',
  TOWER: 'vita_erp.modules.tender_moq.api.tower.',
  HUB: 'vita_erp.modules.tender_moq.api.hub.',
}

type CallResult = { ok: true; value: Record<string, unknown> } | { ok: false; code: string; message: string }

/** Khởi tạo DB giả sạch: người dùng + module bật, rồi mở trang `path`. */
export async function seed(page: Page, opts: { user?: string; modules?: Record<string, boolean>; path?: string } = {}): Promise<void> {
  await page.goto('/vita/')
  await page.evaluate(
    ([modules, user]) => {
      localStorage.clear()
      localStorage.setItem('vita_mock_modules', JSON.stringify(modules))
      localStorage.setItem('vita_mock_user', String(user))
    },
    [opts.modules ?? ALL_MODULES, opts.user ?? 'demo@vita'] as const,
  )
  await page.goto(opts.path ?? '/vita/')
}

/** Đổi người dùng giả lập rồi mở `path` (DB giữ nguyên). */
export async function asUser(page: Page, user: string, path: string): Promise<void> {
  await page.evaluate((u) => localStorage.setItem('vita_mock_user', u), user)
  await page.goto(path)
}

/** Gọi thẳng phương thức mock như một request API (dùng để dựng dữ liệu nhanh, không phải UI). */
export async function api(page: Page, user: string, method: string, args: Record<string, unknown>): Promise<CallResult> {
  // mock server là chunk import động: chờ điều kiện sẵn sàng thay vì ngủ cố định
  await page.waitForFunction(() => '__vitaMock' in window)
  await page.evaluate((u) => localStorage.setItem('vita_mock_user', u), user)
  return page.evaluate(([m, a]) => (window as unknown as { __vitaMock: { call: (m: string, a: unknown) => CallResult } }).__vitaMock.call(m as string, a), [method, args] as const)
}

export async function apiOk(page: Page, user: string, method: string, args: Record<string, unknown>): Promise<Record<string, unknown>> {
  const r = await api(page, user, method, args)
  if (!r.ok) throw new Error(`${method}: ${r.code} ${r.message}`)
  return r.value
}

export async function mockHook(page: Page, fn: 'advanceDays' | 'runScheduler', arg?: number): Promise<void> {
  await page.waitForFunction(() => '__vitaMock' in window)
  await page.evaluate(([f, a]) => (window as unknown as { __vitaMock: Record<string, (n?: number) => unknown> }).__vitaMock[f as string]?.(a as number | undefined), [fn, arg] as const)
}

/** Ngày UTC (khớp đồng hồ của mock) cộng `days`, dạng yyyy-mm-dd. */
export function isoDate(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10)
}

/** Ngày làm việc (T2-T6) gần nhất kể từ hôm nay + `days`; tránh cuối tuần làm đơn nghỉ không có ngày công. */
export function isoWorkday(days: number): string {
  const d = new Date(Date.now() + days * 86_400_000)
  while (d.getUTCDay() === 0 || d.getUTCDay() === 6) d.setUTCDate(d.getUTCDate() + 1)
  return d.toISOString().slice(0, 10)
}

const status = (page: Page) => page.getByTestId('doc-detail').getByTestId('status-badge').first()

export async function expectStatus(page: Page, text: string): Promise<void> {
  await expect(status(page)).toHaveText(text)
}

export const bigLines = (qty: string, price: string, extra: Record<string, string> = {}) => JSON.stringify([{ item: 'GANG-TAY', qty, unit_price: price, ...extra }])
