import { describe, expect, it } from 'vitest'
import { cleanLines, maskAccount, tierError, toCsv } from '../../src/modules/retail/logic'

describe('retail gap L logic', () => {
  it('cleanLines bỏ dòng trống và từ chối số Túi sai', () => {
    expect(cleanLines([{ item: 'A', qty_tui: '2,5' }, { item: '', qty_tui: '' }])).toEqual({ lines: [{ item: 'A', qty_tui: '2.5' }], error: null })
    for (const q of ['0', '0.0', '-1', 'abc', '']) expect(cleanLines([{ item: 'A', qty_tui: q }]).error).not.toBeNull()
    expect(cleanLines([{ item: '', qty_tui: '3' }]).error).not.toBeNull()
    expect(cleanLines([]).error).not.toBeNull()
  })
  it('toCsv bao nháy kép và chặn công thức', () => {
    const csv = toCsv([{ a: '=1+1', b: 'x"y' }], ['a', 'b'])
    expect(csv).toBe('"a","b"\r\n"\'=1+1","x""y"')
  })
  it('maskAccount chỉ lộ 4 số cuối', () => {
    expect(maskAccount('0071000123456')).toBe('•••••••••3456')
    expect(maskAccount('')).toBe('—')
    expect(maskAccount('12')).toBe('12')
  })
  it('tierError yêu cầu ngưỡng tăng ngặt, tên không trống', () => {
    expect(tierError([{ name: 'Bạc', min_bags: '50' }, { name: 'Vàng', min_bags: '120' }])).toBeNull()
    expect(tierError([{ name: 'Bạc', min_bags: '50' }, { name: 'Vàng', min_bags: '50' }])).not.toBeNull()
    expect(tierError([{ name: '', min_bags: '5' }])).not.toBeNull()
    expect(tierError([{ name: 'A', min_bags: '-1' }])).not.toBeNull()
  })
})
