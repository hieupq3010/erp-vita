import { expect, type Page } from '@playwright/test'

const ALL_MODULES = { mod_approvals: true, mod_purchase: true, mod_sales: true, mod_contracts: true, mod_inventory: true }

const P = 'vita_erp.modules.purchase.api.endpoints.'
const S = 'vita_erp.modules.sales.api.sales_api.'
const A = 'vita_erp.modules.approvals.api.endpoints.'
export const M = { P, S, A, C: 'vita_erp.modules.contracts.api.endpoints.' }

type CallResult = { ok: true; value: Record<string, unknown> } | { ok: false; code: string; message: string }

/** Khởi tạo DB giả sạch: người dùng + module bật, rồi mở trang `path`. */
export async function seed(page: Page, opts: { user?: string; modules?: Record<string, boolean>; path?: string } = {}): Promise<void> {
  await page.goto('/')
  await page.evaluate(
    ([modules, user]) => {
      localStorage.clear()
      localStorage.setItem('vita_mock_modules', JSON.stringify(modules))
      localStorage.setItem('vita_mock_user', String(user))
    },
    [opts.modules ?? ALL_MODULES, opts.user ?? 'demo@vita'] as const,
  )
  await page.goto(opts.path ?? '/')
}

/** Đổi người dùng giả lập rồi mở `path` (DB giữ nguyên). */
export async function asUser(page: Page, user: string, path: string): Promise<void> {
  await page.evaluate((u) => localStorage.setItem('vita_mock_user', u), user)
  await page.goto(path)
}

/** Gọi thẳng phương thức mock như một request API (dùng để dựng dữ liệu nhanh, không phải UI). */
export async function api(page: Page, user: string, method: string, args: Record<string, unknown>): Promise<CallResult> {
  await page.evaluate((u) => localStorage.setItem('vita_mock_user', u), user)
  return page.evaluate(([m, a]) => (window as unknown as { __vitaMock: { call: (m: string, a: unknown) => CallResult } }).__vitaMock.call(m as string, a), [method, args] as const)
}

export async function apiOk(page: Page, user: string, method: string, args: Record<string, unknown>): Promise<Record<string, unknown>> {
  const r = await api(page, user, method, args)
  if (!r.ok) throw new Error(`${method}: ${r.code} ${r.message}`)
  return r.value
}

export async function mockHook(page: Page, fn: 'advanceDays' | 'runScheduler', arg?: number): Promise<void> {
  await page.evaluate(([f, a]) => (window as unknown as { __vitaMock: Record<string, (n?: number) => unknown> }).__vitaMock[f as string]?.(a as number | undefined), [fn, arg] as const)
}

/** Ngày UTC (khớp đồng hồ của mock) cộng `days`, dạng yyyy-mm-dd. */
export function isoDate(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10)
}

const status = (page: Page) => page.getByTestId('doc-detail').getByTestId('status-badge').first()

export async function expectStatus(page: Page, text: string): Promise<void> {
  await expect(status(page)).toHaveText(text)
}

export const bigLines = (qty: string, price: string, extra: Record<string, string> = {}) => JSON.stringify([{ item: 'GANG-TAY', qty, unit_price: price, ...extra }])
