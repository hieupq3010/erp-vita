import { describe, expect, it } from 'vitest'
import { groupByWeek, shiftPeriod } from '../../src/modules/hrm_comp/logic'

const days = (from: string, n: number): { day: string }[] =>
  Array.from({ length: n }, (_, i) => ({ day: new Date(Date.parse(`${from}T00:00:00Z`) + i * 86400000).toISOString().slice(0, 10) }))

describe('groupByWeek (lưới tháng cá nhân)', () => {
  it('tách tuần ở thứ Hai; tuần đầu có thể lẻ', () => {
    // 2025-03-01 là thứ Bảy
    const weeks = groupByWeek(days('2025-03-01', 31))
    expect(weeks.map((w) => w.length)).toEqual([2, 7, 7, 7, 7, 1])
    expect(weeks[1]?.[0]?.day).toBe('2025-03-03')
    expect(weeks.flat()).toHaveLength(31)
  })
  it('rỗng thì không có tuần', () => {
    expect(groupByWeek([])).toEqual([])
  })
  it('chuyển tháng qua ranh giới năm', () => {
    expect(shiftPeriod('2025-12', 1)).toBe('2026-01')
    expect(shiftPeriod('2025-01', -1)).toBe('2024-12')
  })
})
