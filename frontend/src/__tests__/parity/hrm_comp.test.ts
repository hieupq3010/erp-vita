import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  canEditPeriod,
  canEditVersion,
  daysInPeriod,
  entitledCong,
  isPeriod,
  isWeekend,
  needsAck,
  netConsistent,
  nextActions,
  parseRunRows,
  percentRead,
  periodOf,
  shiftPeriod,
  splitEven,
  sumMoney,
  totalCounted,
  validateSupplement,
} from '../../modules/hrm_comp/logic'
import { hrm_compRoutes } from '../../modules/hrm_comp/routes'
import type { DayCell } from '../../modules/hrm_comp/types'

const cell = (counted: string): DayCell => ({ day: '2026-12-01', status: 'FULL', counted, cong_phep: '0', gio_lam: '8', phut_muon: 0, phut_som: 0, can_giai_trinh: false, outside: false })

describe('hrm_comp period helpers', () => {
  it('shifts periods across years', () => {
    expect(shiftPeriod('2026-12', 1)).toBe('2027-01')
    expect(shiftPeriod('2026-01', -1)).toBe('2025-12')
    expect(shiftPeriod('bad', 1)).toBeNull()
    expect(periodOf(new Date(2026, 11, 9))).toBe('2026-12')
    expect(isPeriod('2026-13')).toBe(false)
  })

  it('days and weekends', () => {
    expect(daysInPeriod('2026-02')).toBe(28)
    expect(daysInPeriod('2028-02')).toBe(29)
    expect(isWeekend('2026-12', 5)).toBe(true) // thứ Bảy
    expect(isWeekend('2026-12', 7)).toBe(false) // thứ Hai
  })

  it('period lock gates writes and unlock needs permission', () => {
    expect(canEditPeriod('OPEN')).toBe(true)
    expect(canEditPeriod('CLOSED')).toBe(false)
    expect(canEditPeriod('LOCKED')).toBe(false)
    expect(nextActions('OPEN', true)).toEqual(['close'])
    expect(nextActions('CLOSED', false)).toEqual(['lock'])
    expect(nextActions('LOCKED', false)).toEqual([])
    expect(nextActions('LOCKED', true)).toEqual(['unlock'])
  })

  it('shiftPeriod round trip', () => {
    fc.assert(
      fc.property(fc.integer({ min: 2000, max: 2100 }), fc.integer({ min: 1, max: 12 }), fc.integer({ min: -30, max: 30 }), (y, m, d) => {
        const p = `${y}-${String(m).padStart(2, '0')}`
        const there = shiftPeriod(p, d)
        expect(there).not.toBeNull()
        expect(shiftPeriod(there as string, -d)).toBe(p)
      }),
    )
  })
})

describe('hrm_comp timesheet math', () => {
  it('totalCounted sums without float error', () => {
    expect(totalCounted([cell('1.00'), cell('0.50'), cell('0.10'), cell('0.20')])).toBe('1.80')
  })

  it('entitled leave is within [0, standard]', () => {
    expect(entitledCong('20.00', '5.00', '23.00')).toBe('23.00')
    expect(entitledCong('10.00', '1.00', '23.00')).toBe('11.00')
    expect(entitledCong('x', '1', '23')).toBeNull()
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 31 }), fc.integer({ min: 0, max: 31 }), fc.integer({ min: 1, max: 31 }), (t, p, s) => {
        const v = Number(entitledCong(String(t), String(p), String(s)))
        expect(v).toBeGreaterThanOrEqual(0)
        expect(v).toBeLessThanOrEqual(s)
      }),
    )
  })

  it('supplement needs reason (except admin) and not future', () => {
    const now = '2026-12-09T10:00:00Z'
    expect(validateSupplement(' ', '2026-12-08T08:30:00Z', now, false)).toMatch(/lý do/)
    expect(validateSupplement('', '2026-12-08T08:30:00Z', now, true)).toBeNull()
    expect(validateSupplement('quên chấm', '2026-12-10T08:30:00Z', now, false)).toMatch(/tương lai/)
    expect(validateSupplement('x', 'nope', now, false)).toMatch(/không hợp lệ/)
  })
})

describe('hrm_comp compensation math', () => {
  it('net = gross - pit', () => {
    expect(netConsistent({ gross: '10000000', net: '9000000' }, '1000000')).toBe(true)
    expect(netConsistent({ gross: '10000000', net: '9000001' }, '1000000')).toBe(false)
  })

  it('sumMoney exact and rejects bad input', () => {
    expect(sumMoney(['0.10', '0.20', '0.30'])).toBe('0.60')
    expect(sumMoney(['1', 'abc'])).toBeNull()
  })

  it('splitEven conserves the total (Largest Remainder)', () => {
    expect(splitEven('100', 3)).toEqual(['34', '33', '33'])
    expect(splitEven('100.50', 3)).toBeNull()
    expect(splitEven('100', 0)).toBeNull()
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 1_000_000_000 }), fc.integer({ min: 1, max: 12 }), (total, n) => {
        const parts = splitEven(String(total), n) as string[]
        expect(parts).toHaveLength(n)
        expect(parts.reduce((a, b) => a + BigInt(b), 0n)).toBe(BigInt(total))
      }),
    )
  })

  it('parseRunRows validates input and rejects duplicate employee', () => {
    expect('rows' in parseRunRows('[{"employee":"A","base_salary":"1000"}]')).toBe(true)
    expect(parseRunRows('{')).toEqual({ error: 'JSON không hợp lệ.' })
    expect(parseRunRows('{}')).toHaveProperty('error')
    expect(parseRunRows('[{"employee":"A","base_salary":"1"},{"employee":"A","base_salary":"2"}]')).toHaveProperty('error')
    expect(parseRunRows('[{"employee":"A","base_salary":"-1"}]')).toHaveProperty('error')
    expect(parseRunRows('[{"employee":"","base_salary":"1"}]')).toHaveProperty('error')
  })
})

describe('hrm_comp policy', () => {
  it('percentRead bounds', () => {
    expect(percentRead(0, 0)).toBe(100)
    expect(percentRead(3, 1)).toBe(33)
    expect(percentRead(3, 9)).toBe(100)
  })

  it('only drafts are editable and ack is offered for pending versions', () => {
    expect(canEditVersion('DRAFT')).toBe(true)
    expect(canEditVersion('PUBLISHED')).toBe(false)
    expect(canEditVersion('RETIRED')).toBe(false)
    expect(needsAck([{ policy_code: 'P', version: 2 }], 'P', 2)).toBe(true)
    expect(needsAck([{ policy_code: 'P', version: 2 }], 'P', 1)).toBe(false)
  })
})

describe('hrm_comp routes', () => {
  it('declare module, requires and title on every route', () => {
    expect(hrm_compRoutes).toHaveLength(3)
    for (const r of hrm_compRoutes) {
      expect(r.meta?.['module']).toBe('mod_hrm_comp')
      expect(r.meta?.['requires']).toBe('read')
      expect(typeof r.meta?.['title']).toBe('string')
    }
  })
})
