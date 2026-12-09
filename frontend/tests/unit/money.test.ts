import fc from 'fast-check'
import { describe, expect, it } from 'vitest'
import {
  centsToString,
  formatVnd,
  lineCents,
  needsApproval,
  parseDec,
  quotationTotals,
  stringToCents,
  sumLineCents,
  sumLines,
  validateLine,
} from '../../src/core/money'

const dec = (min: number, max: number) => fc.integer({ min, max })

describe('money: số nguyên lớn, không float', () => {
  it('parseDec chặt chẽ', () => {
    expect(parseDec('12.50')).toEqual({ n: 1250n, s: 2 })
    expect(parseDec('-3')).toEqual({ n: -3n, s: 0 })
    expect(parseDec('1e3')).toBeNull()
    expect(parseDec('1,5')).toBeNull()
    expect(parseDec('')).toBeNull()
  })

  it('làm tròn HALF_UP từng dòng, như quantize của backend', () => {
    expect(lineCents({ qty: '1', unit_price: '0.005' })).toBe(1n)
    expect(lineCents({ qty: '3', unit_price: '0.335' })).toBe(101n) // 1.005 -> 1.01
    expect(lineCents({ qty: '2.5', unit_price: '1000', discount: '10' })).toBe(225000n)
  })

  it('không trôi số thực: 0.1 + 0.2 == 0.3 tuyệt đối', () => {
    expect(sumLines([{ qty: '1', unit_price: '0.1' }, { qty: '1', unit_price: '0.2' }])).toBe('0.30')
    expect(sumLines(Array.from({ length: 10 }, () => ({ qty: '1', unit_price: '0.1' })))).toBe('1.00')
  })

  it('dòng sai hợp lệ bị báo lỗi và tính 0', () => {
    expect(validateLine({ qty: '0', unit_price: '10' })).not.toBeNull()
    expect(validateLine({ qty: '1', unit_price: '-1' })).not.toBeNull()
    expect(validateLine({ qty: '1', unit_price: '1', discount: '100.01' })).not.toBeNull()
    expect(validateLine({ qty: '1', unit_price: '1', discount: '100' })).toBeNull()
    expect(lineCents({ qty: 'abc', unit_price: '1' })).toBe(0n)
  })

  it('formatVnd: phân cách nghìn, bỏ phần lẻ khi bằng 0', () => {
    expect(formatVnd('5000000.00')).toBe('5.000.000 ₫')
    expect(formatVnd('1234567.5')).toBe('1.234.567,50 ₫')
    expect(formatVnd('0')).toBe('0 ₫')
    expect(formatVnd('x')).toBe('—')
    expect(formatVnd(null)).toBe('—')
  })

  it('ngưỡng duyệt: >= ngưỡng phải duyệt; ngưỡng hỏng -> an toàn là phải duyệt', () => {
    expect(needsApproval('4999999.99', '5000000')).toBe(false)
    expect(needsApproval('5000000.00', '5000000')).toBe(true)
    expect(needsApproval('1', 'abc')).toBe(true)
  })

  it('báo giá: tách thuế khớp backend (chưa thuế / gồm thuế)', () => {
    expect(quotationTotals([{ qty: '2', unit_price: '100000', tax_rate: '10' }], false)).toEqual({ net: '200000.00', tax: '20000.00', total: '220000.00' })
    expect(quotationTotals([{ qty: '1', unit_price: '110000', tax_rate: '10' }], true)).toEqual({ net: '100000.00', tax: '10000.00', total: '110000.00' })
    expect(quotationTotals([{ qty: '1', unit_price: '100', tax_rate: '8' }], true).total).toBe('100.00')
  })

  it('property: tổng các dòng == tổng tính theo xu, độc lập thứ tự', () => {
    const line = fc.record({ qty: dec(1, 1000).map(String), unit_price: dec(0, 50_000_000).map(String), discount: dec(0, 100).map(String) })
    fc.assert(
      fc.property(fc.array(line, { maxLength: 30 }), (lines) => {
        const total = sumLineCents(lines)
        const manual = lines.reduce((a, l) => a + lineCents(l), 0n)
        const reversed = sumLineCents([...lines].reverse())
        return total === manual && total === reversed && sumLines(lines) === centsToString(total)
      }),
      { numRuns: 300 },
    )
  })

  it('property: không trôi số thực với đơn giá thập phân (so với số học xu chính xác)', () => {
    const cents = fc.integer({ min: 0, max: 99_999_999 })
    fc.assert(
      fc.property(fc.array(cents, { minLength: 1, maxLength: 40 }), (arr) => {
        const lines = arr.map((c) => ({ qty: '1', unit_price: centsToString(BigInt(c)) }))
        const exact = arr.reduce((a, c) => a + BigInt(c), 0n)
        return sumLineCents(lines) === exact && stringToCents(sumLines(lines)) === exact
      }),
      { numRuns: 300 },
    )
  })

  it('property: tổng báo giá = net + tax, không âm', () => {
    const line = fc.record({ qty: dec(1, 500).map(String), unit_price: dec(0, 9_999_999).map(String), tax_rate: fc.constantFrom('0', '5', '8', '10') })
    fc.assert(
      fc.property(fc.array(line, { maxLength: 15 }), fc.boolean(), (lines, inclusive) => {
        const t = quotationTotals(lines, inclusive)
        const net = stringToCents(t.net) ?? -1n
        const tax = stringToCents(t.tax) ?? -1n
        return net >= 0n && tax >= 0n && stringToCents(t.total) === net + tax
      }),
      { numRuns: 300 },
    )
  })

  it('property: centsToString/stringToCents khứ hồi', () => {
    fc.assert(fc.property(fc.bigInt({ min: -1_000_000_000_000_000n, max: 1_000_000_000_000_000n }), (c) => stringToCents(centsToString(c)) === c), { numRuns: 300 })
  })
})
