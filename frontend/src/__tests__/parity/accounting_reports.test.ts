import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { columnSum, safeCell, toCsv, validateRange } from '../../modules/accounting_reports/logic'
import { accounting_reportsRoutes } from '../../modules/accounting_reports/routes'
import type { ReportResult } from '../../modules/accounting_reports/types'

describe('accounting_reports logic', () => {
  it('escapes formula injection but keeps numbers', () => {
    expect(safeCell('=SUM(A1)')).toBe("'=SUM(A1)")
    expect(safeCell('-5')).toBe('-5')
    expect(safeCell('Bình thường')).toBe('Bình thường')
  })

  it('csv puts totals first and quotes fields', () => {
    const r: ReportResult = { title: 't', columns: ['Tên', 'Số'], rows: [['a,b', '1.50'], ['"q"', '-3']], totals: ['Tổng', '-1.50'], note: '' }
    expect(toCsv(r).split('\n')).toEqual(['Tên,Số', 'Tổng,-1.50', '"a,b",1.50', '"""q""",-3'])
  })

  it('column sum is exact for decimals', () => {
    expect(columnSum([['0.10'], ['0.20'], ['0.30']], 0)).toBe('0.60')
    expect(columnSum([['x']], 0)).toBeNull()
    fc.assert(
      fc.property(fc.array(fc.integer({ min: 0, max: 10 ** 9 }), { maxLength: 30 }), (xs) => {
        const sum = xs.reduce((a, b) => a + b, 0)
        expect(columnSum(xs.map((x) => [String(x)]), 0)).toBe(`${sum}.00`)
      }),
    )
  })

  it('validates date range', () => {
    expect(validateRange('2026-01-01', '2026-01-31')).toBeNull()
    expect(validateRange('2026-02-01', '2026-01-31')).not.toBeNull()
    expect(validateRange('', '2026-01-31')).not.toBeNull()
  })

  it('routes carry module meta', () => {
    for (const r of accounting_reportsRoutes) expect(r.meta?.['module']).toBe('mod_accounting_reports')
  })
})
