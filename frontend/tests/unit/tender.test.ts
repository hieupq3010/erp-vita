import { describe, expect, it } from 'vitest'
import { mapRejected, monthsFromText, ratioFromPercent } from '../../src/modules/tender/fefo'
import { tripErrors } from '../../src/modules/hrm/trip'

describe('FEFO result mapping', () => {
  it('đổi khoá "lô|kho" và mã lý do sang tiếng Việt, mã lạ giữ nguyên', () => {
    const r = mapRejected({ 'LOT-B|Kho chính': ['MISSING_CO', 'ZZZ'], 'LOT-A|Kho chính': ['EXPIRED_AT_DELIVERY'] })
    expect(r.map((x) => x.batch)).toEqual(['LOT-A', 'LOT-B'])
    expect(r[1]?.reasons).toEqual(['Thiếu CO đã xác minh', 'ZZZ'])
    expect(r[0]?.warehouse).toBe('Kho chính')
  })

  it('tỷ lệ phần trăm -> chuỗi Decimal 0..1, không float', () => {
    expect(ratioFromPercent('')).toBe('0')
    expect(ratioFromPercent('25')).toBe('0.25')
    expect(ratioFromPercent('100')).toBe('1')
    expect(ratioFromPercent('5.5')).toBe('0.055')
    expect(ratioFromPercent('7')).toBe('0.07')
    expect(ratioFromPercent('100.1')).toBeNull()
    expect(ratioFromPercent('-1')).toBeNull()
    expect(ratioFromPercent('abc')).toBeNull()
  })

  it('số tháng tối thiểu', () => {
    expect(monthsFromText('')).toBe('0')
    expect(monthsFromText('6')).toBe('6')
    expect(monthsFromText('1.5')).toBe('1.5')
    expect(monthsFromText('-2')).toBeNull()
  })
})

describe('trip', () => {
  it('khoảng công tác tính cả hai đầu, tối đa 62 ngày', () => {
    expect(tripErrors('2026-12-01', '2026-12-01')).toEqual({})
    expect(tripErrors('2026-12-01', '2026-11-30')['to']).toMatch(/trước/)
    expect(tripErrors('2026-01-01', '2026-03-03')).toEqual({})
    expect(tripErrors('2026-01-01', '2026-03-04')['to']).toMatch(/62/)
    expect(Object.keys(tripErrors('', ''))).toEqual(['from', 'to'])
  })
})
