import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import { allocateSharedCost, largestRemainder } from '../../src/modules/tender/allocation'
import { mapRejected, monthsFromText, ratioFromPercent } from '../../src/modules/tender/fefo'
import { lockLines, poolTotals, progressPercent, type PoolLine } from '../../src/modules/tender/pool'
import { tripErrors } from '../../src/modules/hrm/trip'

const line = (qty: string, amount = ''): PoolLine => ({ name: 'x', participant_type: 'INTERNAL', commitment_status: 'PENDING', qty, amount })

describe('largestRemainder (mirror vita_core.money)', () => {
  it('ví dụ: 100 chia 3 phần bằng nhau, dư về dòng đầu', () => {
    expect(largestRemainder(100n, [1n, 1n, 1n])).toEqual([34n, 33n, 33n])
  })

  it('hoà phần dư thì dòng chỉ số nhỏ trước; phần dư lớn hơn thắng', () => {
    expect(largestRemainder(10n, [1n, 1n, 1n, 1n])).toEqual([3n, 3n, 2n, 2n])
    expect(largestRemainder(10n, [3n, 1n, 1n])).toEqual([6n, 2n, 2n])
  })

  it('đầu vào sai trả null', () => {
    expect(largestRemainder(10n, [])).toBeNull()
    expect(largestRemainder(10n, [0n, 0n])).toBeNull()
    expect(largestRemainder(10n, [-1n, 2n])).toBeNull()
  })

  it('tổng âm giữ dấu', () => {
    expect(largestRemainder(-100n, [1n, 1n, 1n])).toEqual([-34n, -33n, -33n])
  })

  it('property: bảo toàn tổng tuyệt đối, lệch tối đa 1 đồng so với tỷ lệ, bên có cam kết 0 nhận 0', () => {
    fc.assert(
      fc.property(fc.bigInt({ min: -1_000_000_000_000n, max: 1_000_000_000_000n }), fc.array(fc.bigInt({ min: 0n, max: 10_000n }), { minLength: 1, maxLength: 12 }), (total, w) => {
        const out = largestRemainder(total, w)
        const wsum = w.reduce((a, b) => a + b, 0n)
        if (wsum === 0n) return out === null
        if (out === null) return false
        const sum = out.reduce((a, b) => a + b, 0n)
        const abs = total < 0n ? -total : total
        return sum === total && out.every((x, i) => (w[i] === 0n ? x === 0n : (x < 0n ? -x : x) >= (abs * (w[i] ?? 0n)) / wsum && (x < 0n ? -x : x) <= (abs * (w[i] ?? 0n)) / wsum + 1n))
      }),
    )
  })
})

describe('allocateSharedCost', () => {
  it('chia theo số lượng và báo lỗi tiếng Việt', () => {
    const r = allocateSharedCost('1000', [{ name: 'A', qty: '1' }, { name: 'B', qty: '2' }])
    expect(r).toEqual([{ name: 'A', qty: '1', share: '333' }, { name: 'B', qty: '2', share: '667' }])
    expect(allocateSharedCost('10,5', [{ name: 'A', qty: '1' }])).toMatch(/số nguyên/)
    expect(allocateSharedCost('10', [{ name: 'A', qty: '1.5' }])).toMatch(/A/)
    expect(allocateSharedCost('10', [{ name: 'A', qty: '0' }])).toMatch(/lớn hơn 0/)
  })
})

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

describe('pool', () => {
  it('tổng cam kết bằng BigInt, từ chối số không hợp lệ', () => {
    const t = poolTotals([line('100', '5000000'), line('250', '')])
    expect(t).toEqual({ qty: 350n, amount: 5_000_000n, error: null })
    expect(poolTotals([line('1.5')]).error).toMatch(/Dòng 1/)
    expect(poolTotals([line('1', '-3')]).error).toMatch(/giá trị/)
  })

  it('tiến độ chặn ở 100 và target 0 coi như đạt', () => {
    expect(progressPercent(250n, 1000n)).toBe(25)
    expect(progressPercent(5000n, 1000n)).toBe(100)
    expect(progressPercent(1n, 0n)).toBe(100)
    expect(progressPercent(999n, 1000n)).toBe(99)
  })

  it('dòng gửi lock_pool chỉ có khoá backend đọc', () => {
    expect(lockLines([line('1')])).toEqual([{ participant_type: 'INTERNAL', commitment_status: 'PENDING' }])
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
