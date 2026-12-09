import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { allocationStatus, balanceHolds, canApprove, endingFrom, importSummary, needsVarianceApproval, shiftVariance, validateEntry } from '../../modules/treasury/logic'
import { treasuryRoutes } from '../../modules/treasury/routes'

const vnd = fc.integer({ min: 0, max: 1_000_000_000 }).map((n) => String(n))

describe('treasury logic', () => {
  it('ending = opening + in - out', () => {
    expect(endingFrom('1000', '500', '200')).toBe('1300.00')
    expect(balanceHolds('1000', '500', '200', '1300')).toBe(true)
    expect(balanceHolds('1000', '500', '200', '1301')).toBe(false)
    expect(balanceHolds('abc', '1', '1', '1')).toBe(false)
  })

  it('balance property: endingFrom always satisfies balanceHolds', () => {
    fc.assert(
      fc.property(vnd, vnd, vnd, (o, i, t) => {
        const e = endingFrom(o, i, t)
        expect(e).not.toBeNull()
        expect(balanceHolds(o, i, t, e ?? '')).toBe(true)
      }),
    )
  })

  it('allocation status keeps 1 VND tolerance', () => {
    expect(allocationStatus('100', '0')).toBe('UNRECONCILED')
    expect(allocationStatus('100', '40')).toBe('PARTIAL')
    expect(allocationStatus('100', '99')).toBe('RECONCILED')
    expect(allocationStatus('0', '0')).toBeNull()
  })

  it('shift variance and approval threshold', () => {
    expect(shiftVariance('4000', '2500')).toBe('-1500.00')
    expect(needsVarianceApproval('-1500', '1000')).toBe(true)
    expect(needsVarianceApproval('-1000', '1000')).toBe(false)
    expect(needsVarianceApproval('x', '1000')).toBe(true)
    expect(shiftVariance('1', '-1')).toBeNull()
  })

  it('validates entries and blocks overdraft client-side', () => {
    expect(validateEntry('IN', '0', null)).not.toBeNull()
    expect(validateEntry('OUT', '101', '100')).not.toBeNull()
    expect(validateEntry('OUT', '100', '100')).toBeNull()
  })

  it('no self approval and summary text', () => {
    expect(canApprove('a', 'a')).toBe(false)
    expect(canApprove('a', 'b')).toBe(true)
    expect(importSummary({ ok: 2, errors: 1, duplicates: 3, rows: [] })).toContain('3 dòng trùng')
  })

  it('routes carry module meta', () => {
    expect(treasuryRoutes.length).toBeGreaterThan(0)
    for (const r of treasuryRoutes) expect(r.meta?.['module']).toBe('mod_treasury')
  })
})
