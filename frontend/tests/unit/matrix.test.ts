import { describe, expect, it } from 'vitest'
import { codeOf, legend, mapLimit } from '../../src/modules/hrm_comp/matrix'

describe('matrix công', () => {
  it('map trạng thái ngày sang ký hiệu và nhãn', () => {
    expect(codeOf('FULL').sym).toBe('X')
    expect(codeOf('ABSENT').tone).toBe('bad')
    expect(codeOf('LEAVE').label).toBe('Nghỉ phép')
    expect(codeOf('KHONG_BIET').tone).toBe('none')
  })
  it('chú giải không trùng', () => {
    const l = legend()
    expect(new Set(l.map((c) => `${c.sym}|${c.label}`)).size).toBe(l.length)
  })
  it('mapLimit giữ thứ tự và giới hạn song song', async () => {
    let running = 0
    let peak = 0
    const r = await mapLimit([1, 2, 3, 4, 5, 6], 2, async (n) => {
      running++
      peak = Math.max(peak, running)
      await new Promise((ok) => setTimeout(ok, 5))
      running--
      return n * 2
    })
    expect(r).toEqual([2, 4, 6, 8, 10, 12])
    expect(peak).toBeLessThanOrEqual(2)
  })
})
